// Package cli maps idevstd subcommands directly onto the single installed
// runtime's scripts. Go-local commands manage the single runtime, rule packs,
// Agent skills, workspace initialization, diagnostics, hooks, and config.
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

// Loader subcommands passed verbatim to the runtime's standards.py.
var loaderCommands = map[string]bool{
	"probe": true, "resolve": true, "load": true,
	"validate": true, "render": true, "audit": true, "doctor": true,
}

// Only read-side standards loading commands are skippable via IDEV_STD_SKIP or
// config `skip_env_vars`; validation/lint/doctor/management commands still run.
var skippableLoaderCommands = map[string]bool{
	"probe": true, "resolve": true, "load": true,
}

// Tracked Plugin scripts reachable through `script <name>`; the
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
	Run      route.CommandRunner                                     // captured run (git, doctor, init, pack-use, validate)
	Exec     func(name string, args []string, extraEnv []string) int // pass-through run (target scripts)
	UserHome func() (string, error)
	Version  string
	Commit   string
	// Embedded returns the runtime bundle compiled into the binary; nil
	// means no embedded runtime.
	Embedded func() ([]byte, embedded.Meta, bool)
	// Stdin and IsTerminal let init/pack/hooks ask for confirmation; without
	// a terminal they stop after the preview unless --yes is given.
	Stdin      io.Reader
	IsTerminal func() bool
	LockWait   time.Duration // fetch lock wait; zero means the default
	// CheckTimeout bounds each pack access check of `check`; zero means the default.
	CheckTimeout time.Duration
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
	runtimeRoot   string
	standardsRoot string
	rest          []string // arguments passed through to the target
}

// Main runs the binary and returns the process exit code.
func (a *App) Main(args []string) int {
	if len(args) == 0 || args[0] == "help" || args[0] == "--help" || args[0] == "-h" {
		a.usage()
		return 2
	}
	cmd := args[0]
	opts := parseOptions(args[1:])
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

// parseOptions extracts the routing flags while keeping every argument in rest
// so target scripts see what the caller typed (Go-only --runtime-root is
// stripped before forwarding to Python scripts).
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
		if v, ok := take(i, "--runtime-root"); ok {
			o.runtimeRoot = v
		}
		if v, ok := take(i, "--standards-root"); ok {
			o.standardsRoot = v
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
	case cmd == "skills":
		return a.skills(o)
	case cmd == "update":
		return a.update(o)
	case cmd == "check":
		return a.check(o)
	case cmd == "setup":
		return a.setup(o)
	case cmd == "hooks":
		return a.hooks(o)
	case cmd == "which":
		return a.which(o)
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

// plan resolves the single runtime, packs root, Python interpreter, and child
// environment without starting any subprocess. Shared by direct dispatch and `which`.
type plan struct {
	runtimeRoot       string
	runtimeRootSource string // flag | env | config | default | "" (when --standards-root)
	packsRoot         string
	packsRootSource   string // env | default | ""
	pluginRoot        string
	python            []string
	workspace         string
	manifest          string
	exactRoot         bool
	config            map[string]string
	configPath        string
	extraEnv          []string
}

func (a *App) plan(cmd string, o options) (*plan, error) {
	_ = cmd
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

	globalDir := a.globalDir()
	if globalDir != "" && a.Getenv(route.HomeEnv) != globalDir {
		p.extraEnv = append(p.extraEnv, route.HomeEnv+"="+globalDir)
	}
	if packsRoot, packsSource, pErr := route.PacksRoot(a.Getenv, globalDir); pErr == nil {
		p.packsRoot, p.packsRootSource = packsRoot, packsSource
		if a.Getenv(route.PacksRootEnv) != packsRoot {
			p.extraEnv = append(p.extraEnv, route.PacksRootEnv+"="+packsRoot)
		}
	}

	if o.standardsRoot != "" {
		p.exactRoot = true
		p.pluginRoot = filepath.Clean(o.standardsRoot)
	} else {
		runtimeRoot, source, rErr := route.RuntimeRoot(o.runtimeRoot, a.Getenv, config, globalDir)
		if rErr != nil {
			return nil, rErr
		}
		p.runtimeRoot, p.runtimeRootSource = runtimeRoot, source
		p.pluginRoot = route.PluginRoot(runtimeRoot)
		if a.Getenv(route.RuntimeRootEnv) != runtimeRoot {
			p.extraEnv = append(p.extraEnv, route.RuntimeRootEnv+"="+runtimeRoot)
		}
	}

	if manifest, mErr := route.FindManifest(p.workspace); mErr == nil {
		p.manifest = manifest
	}

	resolver := route.ResolverPath(p.pluginRoot)
	if info, sErr := os.Stat(resolver); sErr != nil || info.IsDir() {
		return nil, &route.Error{
			Code:    route.CodeRuntimeMissing,
			Message: fmt.Sprintf("runtime resolver not found at %s", resolver),
			Next:    "idevstd setup",
		}
	}
	return p, nil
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

func (a *App) loader(cmd string, o options) (int, error) {
	if skippableLoaderCommands[cmd] {
		skip, reason, err := a.shouldSkipLoader()
		if err != nil {
			return 0, err
		}
		if skip {
			return 0, writeJSON(a.Stdout, map[string]any{
				"command": cmd,
				"status":  "SKIPPED",
				"reason":  reason,
				"message": "Standards loading skipped; follow the delegated task instructions directly.",
			})
		}
	}
	p, err := a.plan(cmd, o)
	if err != nil {
		return 0, err
	}
	return a.execTarget(p, route.ResolverPath(p.pluginRoot), append([]string{cmd}, stripRuntimeFlags(o.rest)...)), nil
}

func (a *App) shouldSkipLoader() (bool, string, error) {
	if decided, skip, reason := route.EvaluateSkipEnv(a.Getenv); decided {
		return skip, reason, nil
	}
	_, config, err := a.loadConfig()
	if err != nil {
		return false, "", err
	}
	skip, reason := route.EvaluateSkip(a.Getenv, config)
	return skip, reason, nil
}

// script runs one whitelisted tracked Plugin script. Routing flags are only
// recognised BEFORE the script name; everything after the name is forwarded
// verbatim to the script.
func (a *App) script(o options) (int, error) {
	prefix, name, forward := splitScriptArgs(o.rest)
	if _, ok := scriptWhitelist[name]; !ok {
		return 0, &route.Error{
			Code:    route.Code("SCRIPT_NOT_ALLOWED"),
			Message: fmt.Sprintf("script %q is not in the tracked whitelist: %s", name, strings.Join(sortedKeys(scriptWhitelist), ", ")),
		}
	}
	p, err := a.plan("script", parseOptions(prefix))
	if err != nil {
		return 0, err
	}
	return a.execTarget(p, route.PluginScriptPath(p.pluginRoot, name), forward), nil
}

// lint forwards directly to the runtime's rule_lint.py with arguments untouched
// (only Go's --runtime-root flag is stripped); the script's exit code (0 clean,
// 1 error findings, 2 config/tool error) is passed through.
func (a *App) lint(o options) (int, error) {
	p, err := a.plan("lint", o)
	if err != nil {
		return 0, err
	}
	script := route.PluginScriptPath(p.pluginRoot, "rule_lint")
	if st, sErr := os.Stat(script); sErr != nil || st.IsDir() {
		return 0, &route.Error{
			Code:    "LINT_RUNTIME_UNSUPPORTED",
			Message: fmt.Sprintf("runtime at %s does not include rule_lint.py", p.pluginRoot),
			Next:    "idevstd update",
		}
	}
	return a.execTarget(p, script, stripRuntimeFlags(o.rest)), nil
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
	return arg == "--workspace" || arg == "--runtime-root" || arg == "--standards-root"
}

func isRoutingFlagAssignment(arg string) bool {
	for _, f := range []string{"--workspace=", "--runtime-root=", "--standards-root="} {
		if strings.HasPrefix(arg, f) {
			return true
		}
	}
	return false
}

// stripRuntimeFlags removes Go-only --runtime-root flags before passing args
// to Python scripts (standards.py / rule_lint.py), keeping --standards-root
// and --workspace intact.
func stripRuntimeFlags(args []string) []string {
	var out []string
	for i := 0; i < len(args); i++ {
		arg := args[i]
		if arg == "--runtime-root" {
			if i+1 < len(args) {
				i++
			}
			continue
		}
		if strings.HasPrefix(arg, "--runtime-root=") {
			continue
		}
		out = append(out, arg)
	}
	return out
}

func (a *App) which(o options) (int, error) {
	p, err := a.plan("which", o)
	if err != nil {
		return 0, err
	}
	report := map[string]any{
		"runtime_root":        p.runtimeRoot,
		"runtime_root_source": p.runtimeRootSource,
		"packs_root":          p.packsRoot,
		"packs_root_source":   p.packsRootSource,
		"config_path":         p.configPath,
		"workspace":           p.workspace,
		"manifest":            p.manifest,
		"plugin_root":         p.pluginRoot,
		"python":              p.python,
		"resolver":            route.ResolverPath(p.pluginRoot),
		"embedded_release":    embeddedRelease(a),
	}
	if vars := route.SkipEnvVars(p.config); len(vars) > 0 {
		report["skip_env_vars"] = vars
	}
	if skip, reason := route.EvaluateSkip(a.Getenv, p.config); skip {
		report["skip_active"] = true
		report["skip_reason"] = reason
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

// userHome returns the hook for the user's home directory.
func (a *App) userHome() func() (string, error) {
	if a.UserHome == nil {
		return os.UserHomeDir
	}
	return a.UserHome
}

// globalDir returns the global idevstd directory, or "" when it cannot be
// determined (the runtime root then has no built-in default).
func (a *App) globalDir() string {
	dir, err := route.Home(a.Getenv, a.userHome())
	if err != nil {
		return ""
	}
	return dir
}

// runtimeRoot resolves the single runtime root with the global-directory default.
func (a *App) runtimeRoot(flag string, config map[string]string) (string, string, error) {
	return route.RuntimeRoot(flag, a.Getenv, config, a.globalDir())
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
		return 0, writeJSON(a.Stdout, map[string]any{
			"config_path": path,
			"read_from":   loc.ReadFrom,
			"values":      values,
			"precedence": "flag > environment (" + route.RuntimeRootEnv + ", " + route.PacksRootEnv + ", " + route.PythonEnv + ") > config > " +
				filepath.Join("$"+route.HomeEnv, route.DefaultRuntimeDir),
		})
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
		if key == "runtime_root" && value != "" {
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

func (a *App) usage() {
	fmt.Fprint(a.Stderr, `usage: idevstd <subcommand> [args...]

Loader subcommands (passed directly to the runtime's standards.py):
  probe  resolve  load  validate  render  audit  doctor
Other subcommands:
  script <name> [args...]        run a tracked Plugin script (whitelisted)
  lint [args...]                 run the runtime's rule_lint.py (exit 0 clean, 1 errors, 2 tool error)
  which                          print the routing plan without executing
  version                        print the idevstd version and the embedded runtime (or embedded=none)
  install [--from <repo-dir>] [--runtime-root <dir>]
                                 install or replace the single runtime from the embedded bundle or a local repo
  setup [--pack <git url>] [--agent <list>] [--no-skills]
                                 initialize ~/.idevstd, install the embedded runtime, optional pack, and Agent skills
  update [--core-only | --packs-only | --skills-only]
                                 update the runtime, registered rule packs, and synced Agent skills
  skills <install|sync|verify|uninstall> [--agent <list>] [--target <dir>] [--runtime-root <dir>] [--force]
                                 manage the 4 self-contained skills in Agent skills directories
  init --profile <p>... [--workspace <dir>] [--agent <a>] [--rule-pack <name>] [--runtime-root <dir>] [--yes]
                                 bind a workspace with a versionless standards.json (preview then apply)
  pack add <git url> [--replace] register a rule pack source (name read from rule-pack.json)
  pack install <name>            fetch the latest SemVer tag and install it to packs/<name>
  pack update [name]             update one or all registered rule packs to their latest SemVer tag
  pack list                      list registered pack sources and installed versions/revisions
  pack use <name>:<profile>... [--workspace <dir>] [--rule-pack <name>] [--yes]
                                 switch the bound workspace's rule pack and pack profiles
  check [--workspace <dir>]      report OK/WARN/FAIL per item with the fixing command (exit 3 on FAIL)
  hooks install|check|uninstall --agent claude|codex|suga [--workspace <dir>] [--project] [--yes]
                                 manage continuation Stop hooks
  hooks install|check|uninstall --git [--allow-local-commands] [--workspace <dir>]
                                 manage git pre-commit and commit-msg hooks running idevstd lint
  config set KEY=VALUE | get KEY | unset KEY | list | path
                                 global config at ~/.idevstd/config.json (keys: runtime_root, python,
                                 core.source, packs.<name>.source, skills.targets, skip_env_vars)

Routing flags may appear anywhere: --workspace <dir>  --runtime-root <dir>  --standards-root <plugin-root>
Runtime root: --runtime-root > IDEV_STD_RUNTIME_ROOT > config runtime_root > ~/.idevstd/runtime
Packs root: IDEV_STD_PACKS_ROOT > ~/.idevstd/packs
Environment: IDEV_STD_HOME (default ~/.idevstd), IDEV_STD_RUNTIME_ROOT, IDEV_STD_PACKS_ROOT, IDEV_STD_PYTHON, IDEV_STD_CONFIG, IDEV_STD_SKIP, IDEV_STD_TRACE=1
`)
}
