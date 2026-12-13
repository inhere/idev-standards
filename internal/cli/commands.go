// Package cli maps idevstd subcommands onto the selected release's scripts.
// The subcommand names mirror the canonical Loader one-to-one (GW-D03); the
// Go-local commands are locate, releases, which, version, config, install,
// init, pack, upgrade, sync, setup, check, hooks and workspaces (these orchestrate fetching and the release's own
// scripts; they never decide identity).
package cli

import (
	"encoding/json"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"time"

	"github.com/inhere/idev-standards/internal/embedded"
	"github.com/inhere/idev-standards/internal/route"
)

// Loader subcommands passed verbatim to the release's standards.py.
var loaderCommands = map[string]bool{
	"skill-shims": true, "probe": true, "resolve": true, "load": true,
	"validate": true, "render": true, "audit": true, "doctor": true, "pickup-status": true,
}

// Subcommands that may carry --release (diagnostics; GW-D10).
var releaseOverrideAllowed = map[string]bool{
	"locate": true, "which": true, "doctor": true, "pickup-status": true, "validate": true,
}

// Tracked Plugin scripts reachable through `script <name>` (GW-D05); the
// name -> Plugin-root-relative path mapping lives in route.ScriptPaths.
var scriptWhitelist = route.ScriptPaths

// TraceEnv makes the binary print the final command line to stderr.
const TraceEnv = "IDEV_STD_TRACE"

// App wires the binary to the process environment; tests substitute fakes.
type App struct {
	Getenv   func(string) string
	LookPath func(string) (string, error)
	Getwd    func() (string, error)
	GOOS     string
	Stdout   io.Writer
	Stderr   io.Writer
	Run      route.CommandRunner                                     // captured run (Locator select)
	Exec     func(name string, args []string, extraEnv []string) int // pass-through run (target scripts)
	UserHome func() (string, error)
	Version  string
	Commit   string
	// Embedded returns the runtime bundle compiled into the binary; nil
	// means no embedded runtime.
	Embedded func() ([]byte, embedded.Meta, bool)
	// Stdin and IsTerminal let init/pack/upgrade ask for confirmation; without
	// a terminal they stop after the preview unless --yes is given.
	Stdin      io.Reader
	IsTerminal func() bool
	LockWait   time.Duration // fetch lock wait; zero means the default
	// ProbeAtomic overrides the atomic-create probe of the releases root that
	// write commands run first; nil means the real probe.
	ProbeAtomic func(root string) error
	// CheckTimeout bounds each pack access check of `check`; zero means the default.
	CheckTimeout time.Duration

	invocation []string // the command line being run, for host-execution hints
}

// embeddedRuntime reports the embedded bundle, treating a nil hook as none.
func (a *App) embeddedRuntime() ([]byte, embedded.Meta, bool) {
	if a.Embedded == nil {
		return nil, embedded.Meta{}, false
	}
	return a.Embedded()
}

// embeddedLabel renders "<release>@<revision[:8]>" or "none".
func (a *App) embeddedLabel() string {
	_, meta, ok := a.embeddedRuntime()
	if !ok {
		return "none"
	}
	rev := meta.Revision
	if len(rev) > 8 {
		rev = rev[:8]
	}
	return meta.Release + "@" + rev
}

// options are the routing flags recognised anywhere on the command line.
type options struct {
	workspace     string
	release       string
	standardsRoot string
	releasesRoot  string
	sawRelease    bool
	rest          []string // arguments passed through to the target unchanged
}

// Main runs the binary and returns the process exit code.
func (a *App) Main(args []string) int {
	if len(args) == 0 || args[0] == "help" || args[0] == "--help" || args[0] == "-h" {
		a.usage()
		return 2
	}
	cmd := args[0]
	opts := parseOptions(args[1:])
	a.invocation = args
	code, err := a.dispatch(cmd, opts)
	if err != nil {
		if pe, ok := err.(passthroughExit); ok {
			return int(pe)
		}
		if re, ok := err.(*route.Error); ok {
			fmt.Fprintln(a.Stdout, re.JSON())
			return route.ExitError
		}
		fmt.Fprintln(a.Stderr, err.Error())
		return route.ExitError
	}
	return code
}

// parseOptions extracts the routing flags but keeps every argument in rest so
// the target script sees exactly what the caller typed.
func parseOptions(args []string) options {
	o := options{rest: args}
	take := func(i int, name string) (string, bool) {
		arg := args[i]
		if arg == name && i+1 < len(args) {
			return args[i+1], true
		}
		if strings.HasPrefix(arg, name+"=") {
			return strings.TrimPrefix(arg, name+"="), true
		}
		return "", false
	}
	for i := range args {
		if v, ok := take(i, "--workspace"); ok {
			o.workspace = v
		}
		if v, ok := take(i, "--release"); ok {
			o.release, o.sawRelease = v, true
		}
		if v, ok := take(i, "--standards-root"); ok {
			o.standardsRoot = v
		}
		if v, ok := take(i, "--releases-root"); ok {
			o.releasesRoot = v
		}
	}
	return o
}

func (a *App) dispatch(cmd string, o options) (int, error) {
	switch {
	case cmd == "version":
		fmt.Fprintf(a.Stdout, "idevstd %s (%s) embedded=%s\n", a.Version, a.Commit, a.embeddedLabel())
		return 0, nil
	case cmd == "config":
		return a.config(o)
	case cmd == "install":
		return a.install(o)
	case cmd == "init":
		return a.initCommand(o)
	case cmd == "pack":
		return a.pack(o)
	case cmd == "upgrade":
		return a.upgrade(o)
	case cmd == "sync":
		return a.sync(o)
	case cmd == "check":
		return a.check(o)
	case cmd == "setup":
		return a.setup(o)
	case cmd == "workspaces":
		return a.workspaces(o)
	case cmd == "hooks":
		return a.hooks(o)
	case cmd == "releases":
		return a.releases(o)
	case cmd == "which":
		return a.which(o)
	case cmd == "locate":
		return a.locate(o)
	case cmd == "trusted":
		return a.trusted(o)
	case cmd == "script":
		return a.script(o)
	case cmd == "lint":
		return a.lint(o)
	case loaderCommands[cmd]:
		return a.loader(cmd, o)
	default:
		a.usage()
		return 2, nil
	}
}

// plan resolves everything the four routing steps need without running any
// subprocess. It is shared by every subcommand and by `which`.
type plan struct {
	root            string
	manifest        string
	pin             string
	release         string // effective release (pin or override)
	releaseDir      string
	pluginRoot      string
	python          []string
	overridden      bool
	workspace       string
	exactRoot       bool
	rootSource      string            // flag | env | config
	releaseSource   string            // set when the release came from default_release
	fallbackRelease string            // release used when the workspace has no pin
	config          map[string]string // global config (may be empty)
	configPath      string
	extraEnv        []string // environment handed to every child process
}

func (a *App) plan(cmd string, o options) (*plan, error) {
	if o.sawRelease && !releaseOverrideAllowed[cmd] {
		return nil, &route.Error{Code: route.CodeReleaseOverrideRejected,
			Message: fmt.Sprintf("--release is only accepted by diagnostic subcommands; %s must use the workspace pin", cmd)}
	}
	p := &plan{workspace: o.workspace}
	if p.workspace == "" {
		wd, err := a.Getwd()
		if err != nil {
			return nil, &route.Error{Code: route.CodeManifestNotFound, Message: "cannot determine working directory: " + err.Error()}
		}
		p.workspace = wd
	}
	configPath, config, err := a.loadConfig()
	if err != nil {
		return nil, err
	}
	p.config, p.configPath = config, configPath
	python, err := route.FindPython(a.Getenv, a.LookPath, a.GOOS, config)
	if err != nil {
		return nil, err
	}
	p.python = python
	if o.standardsRoot != "" {
		// Exact-root compatibility: the caller names one Plugin root and the
		// binary only routes to that root's own Locator (no pin lookup).
		p.exactRoot = true
		p.pluginRoot = filepath.Clean(o.standardsRoot)
		return p, nil
	}
	root, source, err := a.releasesRoot(o.releasesRoot, config)
	if err != nil {
		return nil, err
	}
	p.root, p.rootSource = root, source
	if a.Getenv(route.ReleasesRootEnv) != root {
		// The Python Locator/Loader read the collection root from the
		// environment; export the resolved value so a config-file setting
		// (or an explicit flag) works without touching the user's env.
		p.extraEnv = append(p.extraEnv, route.ReleasesRootEnv+"="+root)
	}
	if manifest, mErr := route.FindManifest(p.workspace); mErr == nil {
		p.manifest = manifest
		if pin, pErr := route.ReadPin(manifest); pErr == nil {
			p.pin = pin
		} else if !o.sawRelease {
			return nil, pErr
		}
	} else if !o.sawRelease {
		// No workspace pin: fall back to the configured default release so a
		// directory with no standards.json can still reach a runtime. The
		// Loader still decides what it delivers for an unbound workspace.
		release, source, dErr := route.DefaultRelease(root, a.Getenv, config)
		if dErr != nil {
			return nil, dErr
		}
		p.fallbackRelease, p.releaseSource = release, source
	}
	p.release = p.pin
	if p.release == "" {
		p.release = p.fallbackRelease
	}
	if o.sawRelease {
		p.release, p.overridden = o.release, true
	}
	dir, err := route.ReleaseDir(root, p.release)
	if err != nil {
		return nil, err
	}
	p.releaseDir = dir
	p.pluginRoot = route.PluginRoot(dir)
	return p, nil
}

// selectArgs builds the Locator `select` arguments so that the Locator and the
// binary agree on root, release and workspace.
func (p *plan) selectArgs(entry string) []string {
	args := []string{"--workspace", p.workspace, "--entry", entry}
	if p.exactRoot {
		return append(args, "--standards-root", p.pluginRoot)
	}
	args = append(args, "--releases-root", p.root)
	// The Locator needs an explicit release whenever it cannot read one from a
	// workspace pin: a diagnostic override, or an unbound directory resolved
	// through default_release.
	if p.overridden || p.pin == "" {
		args = append(args, "--release", p.release)
	}
	return args
}

func (a *App) noteOverride(p *plan) {
	if p.overridden {
		fmt.Fprintln(a.Stderr, "release_override=true")
	}
}

func (a *App) execTarget(p *plan, script string, args []string) int {
	python := p.python
	full := append(append([]string{}, python[1:]...), script)
	full = append(full, args...)
	if a.Getenv(TraceEnv) == "1" {
		fmt.Fprintf(a.Stderr, "idevstd exec: %s %s (env %s)\n", python[0], strings.Join(full, " "), strings.Join(p.extraEnv, " "))
	}
	return a.Exec(python[0], full, p.extraEnv)
}

func (a *App) selected(cmd string, o options, entry string) (*plan, *route.Selection, int, error) {
	p, err := a.plan(cmd, o)
	if err != nil {
		return nil, nil, 0, err
	}
	a.noteOverride(p)
	out, err := route.Locate(a.Run, p.python, p.pluginRoot, p.selectArgs(entry), p.extraEnv)
	if err != nil {
		return nil, nil, 0, err
	}
	if out.Passthru {
		a.Stdout.Write(out.Result.Stdout)
		a.Stderr.Write(out.Result.Stderr)
		exit := out.Result.Exit
		if exit == 0 {
			exit = route.ExitError
		}
		return p, nil, exit, nil
	}
	return p, out.Selection, 0, nil
}

func (a *App) loader(cmd string, o options) (int, error) {
	p, sel, exit, err := a.selected(cmd, o, "universal")
	if err != nil || sel == nil {
		return exit, err
	}
	return a.execTarget(p, sel.ResolverPath, append([]string{cmd}, o.rest...)), nil
}

// script runs one whitelisted tracked Plugin script. Routing flags are only
// recognised BEFORE the script name; everything after the name is forwarded
// verbatim, because scripts such as runtime_release_promotion own flags with
// the same spelling (--release, --releases-root).
func (a *App) script(o options) (int, error) {
	prefix, name, forward := splitScriptArgs(o.rest)
	o = parseOptions(prefix)
	if o.sawRelease {
		_, err := a.plan("script", o)
		return 0, err
	}
	if _, ok := scriptWhitelist[name]; !ok {
		return 0, &route.Error{Code: route.CodeLocatorDispatchFailed,
			Message: fmt.Sprintf("script %q is not in the tracked whitelist: %s", name, strings.Join(sortedKeys(scriptWhitelist), ", "))}
	}
	p, sel, exit, err := a.selected("script", o, "universal")
	if err != nil || sel == nil {
		return exit, err
	}
	return a.execTarget(p, route.PluginScriptPath(sel.PluginRoot, name), forward), nil
}

// lint forwards to the selected release's rule_lint.py with the caller's
// arguments untouched; the script's exit code (0 clean, 1 error findings,
// 2 config/tool error) is passed through. A runtime without the script is
// reported as LINT_RUNTIME_UNSUPPORTED so hooks can tell it from a lint run.
func (a *App) lint(o options) (int, error) {
	if o.sawRelease {
		_, err := a.plan("lint", o)
		return 0, err
	}
	p, sel, exit, err := a.selected("lint", o, "universal")
	if err != nil || sel == nil {
		return exit, err
	}
	script := route.PluginScriptPath(sel.PluginRoot, "rule_lint")
	if st, sErr := os.Stat(script); sErr != nil || st.IsDir() {
		return 0, &route.Error{Code: "LINT_RUNTIME_UNSUPPORTED",
			Message: fmt.Sprintf("工作区 pin 的 runtime %s 不含 lint；把 pin 升到 1.6.0 或更高", p.release)}
	}
	return a.execTarget(p, script, o.rest), nil
}

// splitScriptArgs separates `[routing flags] <name> [verbatim args]`.
func splitScriptArgs(args []string) (prefix []string, name string, forward []string) {
	for i := 0; i < len(args); i++ {
		arg := args[i]
		switch {
		case isRoutingFlag(arg) && i+1 < len(args):
			prefix = append(prefix, arg, args[i+1])
			i++
		case isRoutingFlagAssignment(arg):
			prefix = append(prefix, arg)
		default:
			return prefix, arg, args[i+1:]
		}
	}
	return prefix, "", nil
}

func isRoutingFlag(arg string) bool {
	return arg == "--workspace" || arg == "--release" || arg == "--standards-root" || arg == "--releases-root"
}

func isRoutingFlagAssignment(arg string) bool {
	for _, f := range []string{"--workspace=", "--release=", "--standards-root=", "--releases-root="} {
		if strings.HasPrefix(arg, f) {
			return true
		}
	}
	return false
}

// trusted dispatches through the release's Locator `exec-trusted`, keeping the
// Bootstrap Adapter as the only entry into the Trusted Launcher.
func (a *App) trusted(o options) (int, error) {
	p, err := a.plan("trusted", o)
	if err != nil {
		return 0, err
	}
	args := []string{"exec-trusted", "--workspace", p.workspace, "--entry", "trusted"}
	if p.exactRoot {
		args = append(args, "--standards-root", p.pluginRoot)
	} else {
		args = append(args, "--releases-root", p.root)
		if p.pin == "" {
			args = append(args, "--release", p.release)
		}
	}
	rest := stripRoutingFlags(o.rest)
	if len(rest) > 0 && rest[0] == "--" {
		rest = rest[1:]
	}
	return a.execTarget(p, route.LocatorPath(p.pluginRoot), append(args, rest...)), nil
}

func (a *App) locate(o options) (int, error) {
	p, err := a.plan("locate", o)
	if err != nil {
		return 0, err
	}
	a.noteOverride(p)
	args := append(append([]string{}, p.python[1:]...), route.LocatorPath(p.pluginRoot), "select")
	args = append(args, p.selectArgs("universal")...)
	res, runErr := a.Run(p.python[0], args, p.extraEnv)
	if runErr != nil {
		return 0, &route.Error{Code: route.CodeLocatorDispatchFailed, Message: "cannot start Locator: " + runErr.Error()}
	}
	a.Stdout.Write(res.Stdout)
	a.Stderr.Write(res.Stderr)
	return res.Exit, nil
}

func (a *App) which(o options) (int, error) {
	p, err := a.plan("which", o)
	if err != nil {
		return 0, err
	}
	a.noteOverride(p)
	report := map[string]any{
		"releases_root":             p.root,
		"releases_root_source":      p.rootSource,
		"release_source":            p.releaseSource,
		"config_path":               p.configPath,
		"workspace":                 p.workspace,
		"manifest":                  p.manifest,
		"workspace_pin":             p.pin,
		"release":                   p.release,
		"release_override":          p.overridden,
		"release_dir":               p.releaseDir,
		"plugin_root":               p.pluginRoot,
		"python":                    p.python,
		"locator":                   route.LocatorPath(p.pluginRoot),
		"resolver_expected":         route.ResolverPath(p.pluginRoot),
		"trusted_launcher_expected": route.TrustedLauncherPath(p.pluginRoot),
		"identity_verified_by":      "runtime_locator.py select (not by idevstd)",
		"embedded_release":          embeddedRelease(a),
	}
	return 0, writeJSON(a.Stdout, report)
}

func embeddedRelease(a *App) string {
	_, meta, ok := a.embeddedRuntime()
	if !ok {
		return ""
	}
	return meta.Release
}

func (a *App) releases(o options) (int, error) {
	_, config, err := a.loadConfig()
	if err != nil {
		return 0, err
	}
	root, _, err := a.releasesRoot(o.releasesRoot, config)
	if err != nil {
		return 0, err
	}
	entries, readErr := os.ReadDir(root)
	if readErr != nil {
		return 0, &route.Error{Code: route.CodeReleasesRootMissing, Message: "cannot read releases root: " + readErr.Error()}
	}
	var releases []string
	for _, e := range entries {
		if e.IsDir() && route.IsStrictSemver(e.Name()) {
			releases = append(releases, e.Name())
		}
	}
	sort.Strings(releases)
	pin := ""
	ws := o.workspace
	if ws == "" {
		ws, _ = a.Getwd()
	}
	if manifest, mErr := route.FindManifest(ws); mErr == nil {
		pin, _ = route.ReadPin(manifest)
	}
	return 0, writeJSON(a.Stdout, map[string]any{
		"releases_root": root, "releases": releases, "workspace_pin": pin,
	})
}

// userHome returns the hook for the user's home directory.
func (a *App) userHome() func() (string, error) {
	if a.UserHome == nil {
		return os.UserHomeDir
	}
	return a.UserHome
}

// globalDir returns the global idevstd directory, or "" when it cannot be
// determined (the releases root then has no built-in default).
func (a *App) globalDir() string {
	dir, err := route.Home(a.Getenv, a.userHome())
	if err != nil {
		return ""
	}
	return dir
}

// releasesRoot resolves the releases root with the global-directory default.
func (a *App) releasesRoot(flag string, config map[string]string) (string, string, error) {
	return route.ReleasesRoot(flag, a.Getenv, config, a.globalDir())
}

// loadConfig resolves and reads the global config (see route.LocateConfig).
// The returned path is the file writes go to.
func (a *App) loadConfig() (string, map[string]string, error) {
	loc, err := route.LocateConfig(a.Getenv, a.userHome())
	if err != nil {
		return "", nil, err
	}
	values, err := route.LoadConfig(loc.ReadFrom)
	if err != nil {
		return loc.Path, nil, err
	}
	return loc.Path, values, nil
}

// config implements `config set KEY=VALUE | get KEY | unset KEY | list | path`.
// Values mirror environment variables and always lose to them.
func (a *App) config(o options) (int, error) {
	loc, err := route.LocateConfig(a.Getenv, a.userHome())
	if err != nil {
		return 0, err
	}
	path := loc.Path
	values, err := route.LoadConfig(loc.ReadFrom)
	if err != nil {
		return 0, err
	}
	args := o.rest
	if len(args) == 0 {
		a.usage()
		return 2, nil
	}
	switch args[0] {
	case "path":
		fmt.Fprintln(a.Stdout, path)
		return 0, nil
	case "list":
		return 0, writeJSON(a.Stdout, map[string]any{"config_path": path, "read_from": loc.ReadFrom, "values": values,
			"precedence": "flag > environment (" + route.ReleasesRootEnv + ", " + route.PythonEnv + ") > config > " +
				filepath.Join("$"+route.HomeEnv, route.DefaultReleasesDir)})
	case "get":
		if len(args) != 2 {
			a.usage()
			return 2, nil
		}
		if v, ok := values[args[1]]; ok {
			fmt.Fprintln(a.Stdout, v)
			return 0, nil
		}
		return 0, &route.Error{Code: route.CodeConfigInvalid, Message: fmt.Sprintf("config key %q is not set in %s", args[1], path)}
	case "unset":
		if len(args) != 2 {
			a.usage()
			return 2, nil
		}
		delete(values, args[1])
		if err := route.SaveConfig(path, values); err != nil {
			return 0, err
		}
		out := map[string]any{"config_path": path, "unset": args[1]}
		if loc.ReadFrom != "" && loc.ReadFrom != path {
			out["migrated_from"] = loc.ReadFrom
		}
		return 0, writeJSON(a.Stdout, out)
	case "set":
		if len(args) != 2 || !strings.Contains(args[1], "=") {
			a.usage()
			return 2, nil
		}
		key, value, _ := strings.Cut(args[1], "=")
		if key == "releases_root" && value != "" {
			value = filepath.Clean(value)
		}
		if err := route.ValidateConfigValue(key, value); err != nil {
			return 0, err
		}
		values[key] = value
		if err := route.SaveConfig(path, values); err != nil {
			return 0, err
		}
		note := ""
		if envName := route.ConfigKeys[key]; envName != "" {
			if env := a.Getenv(envName); env != "" && env != value {
				note = fmt.Sprintf("environment %s=%s currently overrides this value", envName, env)
			}
		}
		out := map[string]any{"config_path": path, "set": map[string]string{key: value}, "note": note}
		if loc.ReadFrom != "" && loc.ReadFrom != path {
			out["migrated_from"] = loc.ReadFrom
		}
		return 0, writeJSON(a.Stdout, out)
	default:
		a.usage()
		return 2, nil
	}
}

func writeJSON(w io.Writer, v any) error {
	b, err := json.Marshal(v)
	if err != nil {
		return err
	}
	_, err = fmt.Fprintln(w, string(b))
	return err
}

func sortedKeys[V any](m map[string]V) []string {
	keys := make([]string, 0, len(m))
	for k := range m {
		keys = append(keys, k)
	}
	sort.Strings(keys)
	return keys
}

// stripRoutingFlags removes the flags the binary already consumed so the
// Trusted Launcher does not see them twice.
func stripRoutingFlags(args []string) []string {
	var out []string
	skip := false
	for _, arg := range args {
		if skip {
			skip = false
			continue
		}
		switch {
		case isRoutingFlag(arg):
			skip = true
		case isRoutingFlagAssignment(arg):
		default:
			out = append(out, arg)
		}
	}
	return out
}

func (a *App) usage() {
	fmt.Fprint(a.Stderr, `usage: idevstd <subcommand> [args...]

Loader subcommands (passed verbatim to the pinned release's standards.py):
  skill-shims  probe  resolve  load  validate  render  audit  doctor  pickup-status
Other subcommands:
  trusted [-- <launcher args>]   dispatch via the release Locator exec-trusted
  script <name> [args...]        run a tracked Plugin script (whitelisted)
  lint [args...]                 run the selected release's rule_lint.py (exit 0 clean, 1 errors, 2 tool error)
  locate                         print the Locator runtime-selection JSON
  releases                       list strict-SemVer releases under the root
  which                          print the routing plan without executing
  version                        print the idevstd version and the embedded runtime (or embedded=none)
  install [--releases-root <dir>] install the embedded runtime through its own promotion
  init --profile <p>... [--workspace <dir>] [--agent <a>] [--yes]
                                 bind a workspace: installs the embedded runtime and rule pack when missing,
                                 previews, then applies after confirmation (--yes, or an interactive y);
                                 without a terminal and without --yes it only prints the preview and a next command
  pack add <git url> [--replace] register a rule pack source (the pack name comes from its rule-pack.json)
  pack install <name>[@<ver>]    fetch the tag from the registered source and install it
  pack list                      registered pack sources and installed versions
  pack use <name>:<profile>...   change the pack profiles of a bound workspace [--yes]
  pack update [--to <ver>]       install the newest pack tag, show the rule differences, pin it [--yes]
  pack update --all [--yes] [--commit]
                                 the same for every registered workspace that pins a rule pack
  upgrade [--to <ver>]           move the workspace core pin to the newest installed core [--yes]
  upgrade --all [--to <ver>] [--yes] [--commit]
                                 the same for every registered workspace; a workspace whose pin files have
                                 uncommitted changes is skipped; --commit commits only the pin files
  sync                           install the core and rule pack the current workspace pin needs
  setup [--pack <git url>] [--no-shims]
                                 once per machine: create ~/.idevstd, install the embedded core, register a rule
                                 pack source, install the user-scope skill shims, then run check
  check [--workspace <dir>]      report OK/WARN/FAIL per item with the fixing command (exit 3 on FAIL)
  hooks install --agent claude|codex|suga [--workspace <dir>] [--project] [--yes]
                                 register the continuation Stop hook (idevstd script continuation_hook --agent <a>):
                                 claude merges <ws>/.claude/settings.json; codex is plugin-provided (--project writes
                                 <ws>/.codex/hooks.json); suga only prints the suga config set commands
  hooks check [--agent <a>] [--workspace <dir>]
                                 report installed/not installed per agent, supmode state paths and git tracking (exit 3 if a requested agent is missing)
  hooks install|check|uninstall --git [--allow-local-commands] [--workspace <dir>]
                                 write (or check/remove) the managed git pre-commit and commit-msg hooks that run idevstd lint
  hooks uninstall --agent claude|codex|suga [--workspace <dir>] [--project] [--yes]
                                 remove only our exact entry; suga prints suga config unset hooks.command
  workspaces [--json]           list the registered workspaces with OK/OUTDATED/NOT_INSTALLED/UNBOUND/MISSING and the fixing command
  workspaces add [dir]           register the bound workspace at or above dir (default: the working directory)
  workspaces remove <dir>        unregister a workspace; its files are not touched
  workspaces prune [--yes]       list (or with --yes remove) MISSING and UNBOUND entries;
                                 --rebuild backs up a corrupt registry and starts an empty one
  workspaces scan <dir>... [--depth N] [--yes]
                                 find bound workspaces below dir (default depth 3) and register them with --yes
  config set KEY=VALUE | get KEY | unset KEY | list | path
                                 global config at ~/.idevstd/config.json (keys: releases_root, python,
                                 default_release, core.source, packs.<name>.source); an explicit flag or
                                 environment variable always wins over the config

Routing flags may appear anywhere: --workspace <dir>  --release <semver> (diagnostics only)
  --standards-root <plugin-root>  --releases-root <dir>
Releases root: --releases-root > IDEV_STD_RELEASES_ROOT > config releases_root > ~/.idevstd/releases
Environment: IDEV_STD_HOME (default ~/.idevstd), IDEV_STD_RELEASES_ROOT, IDEV_STD_PYTHON, IDEV_STD_CONFIG, IDEV_STD_TRACE=1
`)
}
