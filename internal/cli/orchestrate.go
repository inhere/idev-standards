package cli

import (
	"bufio"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strings"

	"github.com/inhere/idev-standards/internal/fetch"
	"github.com/inhere/idev-standards/internal/route"
)

// passthroughExit ends a command whose failing sub-process output has already
// been written; Main returns the code without adding anything.
type passthroughExit int

func (p passthroughExit) Error() string { return fmt.Sprintf("exit %d", int(p)) }

// tools bundles what every orchestrated command needs for the single runtime
// and rule pack root layout.
type tools struct {
	python      []string
	runtimeRoot string
	packsRoot   string
	pluginRoot  string
	config      map[string]string
	configPath  string
	extraEnv    []string
	client      *fetch.Client
}

// newClient builds the Git client rooted at the global idevstd directory.
func (a *App) newClient() (*fetch.Client, error) {
	home, err := route.Home(a.Getenv, a.userHome())
	if err != nil {
		return nil, err
	}
	return &fetch.Client{Run: a.Run, Getenv: a.Getenv, Home: home, LockWait: a.LockWait}, nil
}

func (a *App) newTools(flagRoot string) (*tools, error) {
	configPath, config, err := a.loadConfig()
	if err != nil {
		return nil, err
	}
	runtimeRoot, _, err := a.runtimeRoot(flagRoot, config)
	if err != nil {
		return nil, err
	}
	globalDir := a.globalDir()
	packsRoot, _, err := route.PacksRoot(a.Getenv, globalDir)
	if err != nil {
		return nil, err
	}
	python, err := route.FindPython(a.Getenv, a.LookPath, a.GOOS, config)
	if err != nil {
		return nil, err
	}
	if _, err := a.LookPath("git"); err != nil {
		return nil, stagingError("git not found on PATH: %v", err)
	}
	client, err := a.newClient()
	if err != nil {
		return nil, err
	}
	t := &tools{
		python:      python,
		runtimeRoot: runtimeRoot,
		packsRoot:   packsRoot,
		pluginRoot:  route.PluginRoot(runtimeRoot),
		config:      config,
		configPath:  configPath,
		client:      client,
	}
	if globalDir != "" && a.Getenv(route.HomeEnv) != globalDir {
		t.extraEnv = append(t.extraEnv, route.HomeEnv+"="+globalDir)
	}
	if a.Getenv(route.RuntimeRootEnv) != runtimeRoot {
		t.extraEnv = append(t.extraEnv, route.RuntimeRootEnv+"="+runtimeRoot)
	}
	if a.Getenv(route.PacksRootEnv) != packsRoot {
		t.extraEnv = append(t.extraEnv, route.PacksRootEnv+"="+packsRoot)
	}
	return t, nil
}

// requireResolver fails closed when the single runtime is missing.
func (t *tools) requireResolver() error {
	resolver := route.ResolverPath(t.pluginRoot)
	if info, err := os.Stat(resolver); err != nil || info.IsDir() {
		return &route.Error{
			Code:    route.CodeRuntimeMissing,
			Message: fmt.Sprintf("runtime resolver not found at %s", resolver),
			Next:    "idevstd setup",
		}
	}
	return nil
}

// absWorkspace resolves --workspace (default: the working directory).
func (a *App) absWorkspace(flag string) (string, error) {
	ws := flag
	if ws == "" {
		wd, err := a.Getwd()
		if err != nil {
			return "", &route.Error{Code: route.CodeManifestNotFound, Message: "cannot determine working directory: " + err.Error()}
		}
		ws = wd
	}
	abs, err := filepath.Abs(ws)
	if err != nil {
		return "", &route.Error{Code: route.CodeManifestNotFound, Message: fmt.Sprintf("cannot resolve workspace %q: %v", ws, err)}
	}
	return abs, nil
}

// flagSet is the parsed command line of one orchestrated command.
type flagSet struct {
	values map[string][]string
	bools  map[string]bool
	pos    []string
}

func (f *flagSet) value(name string) string {
	if v := f.values[name]; len(v) > 0 {
		return v[len(v)-1]
	}
	return ""
}

// parseFlagArgs accepts `--name value`, `--name=value` and the listed boolean
// flags; "-y" is --yes. Unknown flags are a usage error (ok=false).
func parseFlagArgs(args []string, valueFlags, boolFlags []string) (*flagSet, bool) {
	f := &flagSet{values: map[string][]string{}, bools: map[string]bool{}}
	isIn := func(list []string, s string) bool {
		for _, x := range list {
			if x == s {
				return true
			}
		}
		return false
	}
	for i := 0; i < len(args); i++ {
		arg := args[i]
		if arg == "-y" {
			arg = "--yes"
		}
		if !strings.HasPrefix(arg, "--") {
			f.pos = append(f.pos, arg)
			continue
		}
		name, inline, hasInline := strings.Cut(arg, "=")
		switch {
		case isIn(boolFlags, name) && !hasInline:
			f.bools[name] = true
		case isIn(valueFlags, name) && hasInline:
			f.values[name] = append(f.values[name], inline)
		case isIn(valueFlags, name) && i+1 < len(args):
			f.values[name] = append(f.values[name], args[i+1])
			i++
		default:
			return nil, false
		}
	}
	return f, true
}

// shellQuote quotes an argument for the `next` command only when needed.
func shellQuote(arg string) string {
	if arg != "" && !strings.ContainsAny(arg, " \t\"'$&|;<>()*?[]{}!\\") {
		return arg
	}
	return "'" + strings.ReplaceAll(arg, "'", `'\''`) + "'"
}

// withYes is the same command line plus --yes (the `next` of a preview).
func withYes(cmd string, rest []string) string {
	parts := []string{"idevstd", cmd}
	for _, arg := range rest {
		parts = append(parts, shellQuote(arg))
	}
	return strings.Join(append(parts, "--yes"), " ")
}

// runResolver runs the single runtime's standards.py, captured.
func (a *App) runResolver(t *tools, args []string) (route.CommandResult, error) {
	resolver := route.ResolverPath(t.pluginRoot)
	full := append(append([]string{}, t.python[1:]...), resolver)
	full = append(full, args...)
	if a.Getenv(TraceEnv) == "1" {
		fmt.Fprintf(a.Stderr, "idevstd exec: %s %s\n", t.python[0], strings.Join(full, " "))
	}
	res, err := a.Run(t.python[0], full, t.extraEnv)
	if err != nil {
		return res, &route.Error{Code: route.Code("DISPATCH_FAILED"), Message: "cannot start " + resolver + ": " + err.Error()}
	}
	return res, nil
}

// step describes one preview -> summary -> confirm -> apply command run by the
// runtime's standards.py (init or pack-use).
type step struct {
	title        string
	previewArgs  []string
	revisionKey  string                      // optional JSON key of the revision to pass as --expected-revision on apply
	summary      func(map[string]any) string // human summary for stderr
	conflictNext map[string]string           // resolver error code -> next command
	sameCommand  string                      // this command plus --yes
	yes          bool
}

// previewAndApply runs the preview, prints a human summary on stderr, then
// applies when confirmed (--yes or an interactive "y"). Without a terminal and
// without --yes it stops after the preview with exit 0 and a `next` field.
// stdout always carries exactly one JSON document: the Resolver's result.
func (a *App) previewAndApply(t *tools, st step) (int, error) {
	res, err := a.runResolver(t, st.previewArgs)
	if err != nil {
		return 0, err
	}
	preview, fail := a.resolverResult(res, st.conflictNext)
	if fail != nil {
		return 0, fail
	}
	fmt.Fprintln(a.Stderr, st.summary(preview))
	revision := ""
	if st.revisionKey != "" {
		revision, _ = preview[st.revisionKey].(string)
		if revision == "" {
			return 0, &route.Error{
				Code:    route.Code("DISPATCH_FAILED"),
				Message: fmt.Sprintf("%s preview did not report %s", st.title, st.revisionKey),
			}
		}
	}
	if changed, _ := preview["changed_paths"].([]any); len(changed) == 0 {
		return 0, writeJSON(a.Stdout, preview)
	}
	if !st.yes {
		if !a.interactive() {
			preview["next"] = st.sameCommand
			return 0, writeJSON(a.Stdout, preview)
		}
		if !a.confirm("Apply these changes? [y/N] ") {
			preview["next"] = st.sameCommand
			return 0, writeJSON(a.Stdout, preview)
		}
	}
	applyArgs := append(append([]string{}, st.previewArgs...), "--apply")
	if revision != "" {
		applyArgs = append(applyArgs, "--expected-revision", revision)
	}
	res, err = a.runResolver(t, applyArgs)
	if err != nil {
		return 0, err
	}
	applied, fail := a.resolverResult(res, st.conflictNext)
	if fail != nil {
		return 0, fail
	}
	return 0, writeJSON(a.Stdout, applied)
}

// resolverResult parses a Resolver's stdout JSON. A failing Resolver is
// reported as a Go error when its code has a recovery command, otherwise its
// output and exit code pass through untouched.
func (a *App) resolverResult(res route.CommandResult, conflictNext map[string]string) (map[string]any, error) {
	var doc map[string]any
	parsed := json.Unmarshal(res.Stdout, &doc) == nil
	if res.Exit == 0 && parsed {
		return doc, nil
	}
	if parsed {
		code, _ := doc["code"].(string)
		if next, ok := conflictNext[code]; ok {
			message, _ := doc["message"].(string)
			return nil, &route.Error{Code: route.Code(code), Message: message, Next: next}
		}
	}
	a.Stdout.Write(res.Stdout)
	a.Stderr.Write(res.Stderr)
	exit := res.Exit
	if exit == 0 {
		exit = route.ExitError
	}
	return nil, passthroughExit(exit)
}

// interactive reports whether a person can answer a confirmation prompt.
func (a *App) interactive() bool { return a.Stdin != nil && a.IsTerminal != nil && a.IsTerminal() }

func (a *App) confirm(prompt string) bool {
	fmt.Fprint(a.Stderr, prompt)
	line, _ := bufio.NewReader(a.Stdin).ReadString('\n')
	answer := strings.ToLower(strings.TrimSpace(line))
	return answer == "y" || answer == "yes"
}

// shortRevision abbreviates a 40-hex revision for the summaries.
func shortRevision(rev string) string {
	if len(rev) > 12 {
		return rev[:12]
	}
	return rev
}
