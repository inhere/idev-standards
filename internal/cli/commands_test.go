package cli

import (
	"bytes"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/inhere/idev-standards/internal/embedded"
	"github.com/inhere/idev-standards/internal/route"
)

type call struct {
	name string
	args []string
	env  []string
}

type harness struct {
	app         *App
	stdout      *bytes.Buffer
	stderr      *bytes.Buffer
	runs        []call
	execs       []call
	runtimeRoot string
	packsRoot   string
	ws          string
	home        string
	exit        int
}

func newHarness(t *testing.T) *harness {
	t.Helper()
	home := t.TempDir()
	globalDir := filepath.Join(home, route.HomeDirName)
	runtimeRoot := filepath.Join(globalDir, route.DefaultRuntimeDir)
	packsRoot := filepath.Join(globalDir, route.DefaultPacksDir)
	h := &harness{
		stdout:      &bytes.Buffer{},
		stderr:      &bytes.Buffer{},
		runtimeRoot: runtimeRoot,
		packsRoot:   packsRoot,
		ws:          t.TempDir(),
		home:        home,
		exit:        0,
	}
	pluginRoot := route.PluginRoot(runtimeRoot)
	os.MkdirAll(filepath.Dir(route.ResolverPath(pluginRoot)), 0o755)
	os.WriteFile(route.ResolverPath(pluginRoot), []byte("# standards.py\n"), 0o644)
	os.MkdirAll(filepath.Join(pluginRoot, "scripts"), 0o755)
	os.MkdirAll(packsRoot, 0o755)
	os.WriteFile(filepath.Join(h.ws, route.ManifestName), []byte(`{"profiles":["go-tools"]}`), 0o644)

	h.app = &App{
		Getenv: func(k string) string {
			return map[string]string{
				route.RuntimeRootEnv: h.runtimeRoot,
				route.PacksRootEnv:   h.packsRoot,
			}[k]
		},
		LookPath: func(n string) (string, error) {
			if n == "python3" {
				return "/bin/python3", nil
			}
			return "", errors.New("nf")
		},
		Getwd:  func() (string, error) { return h.ws, nil },
		GOOS:   "linux",
		Stdout: h.stdout,
		Stderr: h.stderr,
		Run: func(name string, args []string, extraEnv []string) (route.CommandResult, error) {
			h.runs = append(h.runs, call{name, args, extraEnv})
			return route.CommandResult{}, nil
		},
		Exec: func(name string, args []string, extraEnv []string) int {
			h.execs = append(h.execs, call{name, args, extraEnv})
			return h.exit
		},
		UserHome: func() (string, error) { return h.home, nil },
		Version:  "2.0.0",
		Commit:   "abc",
	}
	return h
}

func (h *harness) pluginRoot() string { return route.PluginRoot(h.runtimeRoot) }

func (h *harness) errorCode(t *testing.T) string {
	t.Helper()
	var e struct {
		Error string `json:"error"`
	}
	if err := json.Unmarshal(h.stdout.Bytes(), &e); err != nil {
		t.Fatalf("stdout is not an error JSON line: %q", h.stdout.String())
	}
	return e.Error
}

func joined(c call) string { return c.name + " " + strings.Join(c.args, " ") }

func TestLoaderCommandsDispatchDirectlyWithoutLocator(t *testing.T) {
	for cmd := range loaderCommands {
		h := newHarness(t)
		h.exit = 7
		code := h.app.Main([]string{cmd, "--task", "explain", "--workspace", h.ws})
		if code != 7 {
			t.Fatalf("%s: exit code must pass through, got %d", cmd, code)
		}
		if len(h.runs) != 0 {
			t.Fatalf("%s: direct dispatch must not start Locator or any helper subprocess: %v", cmd, h.runs)
		}
		want := "python3 " + route.ResolverPath(h.pluginRoot()) + " " + cmd + " --task explain --workspace " + h.ws
		if len(h.execs) != 1 || joined(h.execs[0]) != want {
			t.Fatalf("%s: exec %v want %q", cmd, h.execs, want)
		}
	}
}

func TestRuntimeRootFlagIsStrippedBeforeForwarding(t *testing.T) {
	h := newHarness(t)
	other := t.TempDir()
	otherPlugin := route.PluginRoot(other)
	os.MkdirAll(filepath.Dir(route.ResolverPath(otherPlugin)), 0o755)
	os.WriteFile(route.ResolverPath(otherPlugin), []byte("#"), 0o644)

	if code := h.app.Main([]string{"load", "--runtime-root", other, "--task", "explain"}); code != 0 {
		t.Fatalf("exit %d stdout %s", code, h.stdout.String())
	}
	want := "python3 " + route.ResolverPath(otherPlugin) + " load --task explain"
	if len(h.execs) != 1 || joined(h.execs[0]) != want {
		t.Fatalf("exec %q want %q", joined(h.execs[0]), want)
	}
	envJoined := strings.Join(h.execs[0].env, ";")
	if !strings.Contains(envJoined, route.RuntimeRootEnv+"="+other) {
		t.Fatalf("expected %s=%s in env %v", route.RuntimeRootEnv, other, h.execs[0].env)
	}

	h = newHarness(t)
	if code := h.app.Main([]string{"probe", "--runtime-root=" + other, "--workspace=" + h.ws}); code != 0 {
		t.Fatalf("exit %d stdout %s", code, h.stdout.String())
	}
	want = "python3 " + route.ResolverPath(otherPlugin) + " probe --workspace=" + h.ws
	if len(h.execs) != 1 || joined(h.execs[0]) != want {
		t.Fatalf("exec %q want %q", joined(h.execs[0]), want)
	}
}

func TestRemovedSubcommandsShowUsage(t *testing.T) {
	for _, cmd := range []string{"releases", "locate", "sync", "upgrade", "workspaces", "trusted", "skill-shims", "pickup-status"} {
		h := newHarness(t)
		if code := h.app.Main([]string{cmd}); code != 2 || !strings.Contains(h.stderr.String(), "usage:") {
			t.Fatalf("%s should be removed (exit 2 usage), got %d %q", cmd, code, h.stderr.String())
		}
	}
}

func TestWhichReportsSingleRuntimePlanWithoutRunningAnything(t *testing.T) {
	h := newHarness(t)
	h.app.Run = func(string, []string, []string) (route.CommandResult, error) {
		t.Fatal("which must not run any subprocess")
		return route.CommandResult{}, nil
	}
	h.app.Exec = func(string, []string, []string) int {
		t.Fatal("which must not exec")
		return 0
	}
	if code := h.app.Main([]string{"which"}); code != 0 {
		t.Fatalf("which exit %d %s", code, h.stdout.String())
	}
	var report map[string]any
	if err := json.Unmarshal(h.stdout.Bytes(), &report); err != nil {
		t.Fatalf("invalid json: %v", err)
	}
	if report["runtime_root"] != h.runtimeRoot ||
		report["runtime_root_source"] != "env" ||
		report["packs_root"] != h.packsRoot ||
		report["packs_root_source"] != "env" ||
		report["plugin_root"] != h.pluginRoot() ||
		report["resolver"] != route.ResolverPath(h.pluginRoot()) ||
		report["manifest"] != filepath.Join(h.ws, route.ManifestName) {
		t.Fatalf("unexpected which report: %v", report)
	}
	if v, ok := report["embedded_release"]; !ok || v != "" {
		t.Fatalf("expected empty embedded_release, got %v", report)
	}
}

func TestScriptWhitelistAndVerbatimForwarding(t *testing.T) {
	h := newHarness(t)
	if code := h.app.Main([]string{"script", "rm_rf", "--x"}); code != route.ExitError || h.errorCode(t) != "SCRIPT_NOT_ALLOWED" {
		t.Fatalf("non-whitelisted script must fail: %d %s", code, h.stdout.String())
	}
	for _, name := range []string{"continuation_check", "validate_document", "validate_preflight", "validate_handoff", "release_flow"} {
		h = newHarness(t)
		if code := h.app.Main([]string{"script", name, "--help", "--runtime-root", "/keep"}); code != 0 {
			t.Fatalf("%s exit %d %s", name, code, h.stdout.String())
		}
		want := "python3 " + route.PluginScriptPath(h.pluginRoot(), name) + " --help --runtime-root /keep"
		if len(h.execs) != 1 || joined(h.execs[0]) != want {
			t.Fatalf("%s: exec %q want %q", name, joined(h.execs[0]), want)
		}
	}
}

func TestExactStandardsRootSkipsRuntimeRoot(t *testing.T) {
	h := newHarness(t)
	exact := t.TempDir()
	os.MkdirAll(filepath.Dir(route.ResolverPath(exact)), 0o755)
	os.WriteFile(route.ResolverPath(exact), []byte("#"), 0o644)
	h.app.Getenv = func(string) string { return "" }
	if code := h.app.Main([]string{"probe", "--standards-root", exact}); code != 0 {
		t.Fatalf("exact root probe: %d %s", code, h.stdout.String())
	}
	want := "python3 " + route.ResolverPath(exact) + " probe --standards-root " + exact
	if len(h.execs) != 1 || joined(h.execs[0]) != want {
		t.Fatalf("exec %q want %q", joined(h.execs[0]), want)
	}
}

func TestRoutingErrorsAreJsonExit3(t *testing.T) {
	// Missing runtime resolver -> IDEV_STD_RUNTIME_MISSING (next: idevstd setup)
	h := newHarness(t)
	os.Remove(route.ResolverPath(h.pluginRoot()))
	if code := h.app.Main([]string{"probe"}); code != route.ExitError || h.errorCode(t) != string(route.CodeRuntimeMissing) {
		t.Fatalf("missing runtime: %d %s", code, h.stdout.String())
	}
	if !strings.Contains(h.stdout.String(), `"next":"idevstd setup"`) {
		t.Fatalf("missing next hint: %s", h.stdout.String())
	}

	// Unknown home and no runtime env -> IDEV_STD_RUNTIME_MISSING (with explicit config so loadConfig succeeds)
	h = newHarness(t)
	h.app.Getenv = func(k string) string {
		if k == route.ConfigEnv {
			return filepath.Join(h.home, "missing-config.json")
		}
		return ""
	}
	h.app.UserHome = func() (string, error) { return "", errors.New("no home") }
	if code := h.app.Main([]string{"probe"}); code != route.ExitError || h.errorCode(t) != string(route.CodeRuntimeMissing) {
		t.Fatalf("missing home: %d %s", code, h.stdout.String())
	}

	// Missing python -> PYTHON_NOT_FOUND
	h = newHarness(t)
	h.app.LookPath = func(string) (string, error) { return "", errors.New("nf") }
	if code := h.app.Main([]string{"probe"}); code != route.ExitError || h.errorCode(t) != string(route.CodePythonNotFound) {
		t.Fatalf("missing python: %d %s", code, h.stdout.String())
	}
}

func TestLintForwardsArgsAndStripsRuntimeRoot(t *testing.T) {
	h := newHarness(t)
	h.exit = 1
	script := route.PluginScriptPath(h.pluginRoot(), "rule_lint")
	os.WriteFile(script, []byte("#"), 0o644)
	if code := h.app.Main([]string{"lint", "--runtime-root", h.runtimeRoot, "--workspace", h.ws, "--staged", "--json"}); code != 1 {
		t.Fatalf("lint exit must pass through, got %d %s", code, h.stdout.String())
	}
	want := "python3 " + script + " --workspace " + h.ws + " --staged --json"
	if len(h.execs) != 1 || joined(h.execs[0]) != want {
		t.Fatalf("exec %q want %q", joined(h.execs[0]), want)
	}
}

func TestLintMissingScriptIsUnsupported(t *testing.T) {
	h := newHarness(t)
	if code := h.app.Main([]string{"lint", "--staged"}); code != route.ExitError || h.errorCode(t) != "LINT_RUNTIME_UNSUPPORTED" {
		t.Fatalf("want LINT_RUNTIME_UNSUPPORTED, got %d %s", code, h.stdout.String())
	}
	if len(h.execs) != 0 {
		t.Fatalf("must not exec when rule_lint.py is absent: %v", h.execs)
	}
}

func TestVersionAndUsage(t *testing.T) {
	h := newHarness(t)
	if code := h.app.Main([]string{"version"}); code != 0 || h.stdout.String() != "idevstd 2.0.0 (abc) embedded=none\n" {
		t.Fatalf("version: %d %q", code, h.stdout.String())
	}
	h = newHarness(t)
	h.app.Embedded = func() ([]byte, embedded.Meta, bool) {
		return []byte("b"), embedded.Meta{Release: "2.0.0", Revision: "7f5866dc570818c8", BundleSHA256: "x"}, true
	}
	if code := h.app.Main([]string{"version"}); code != 0 || h.stdout.String() != "idevstd 2.0.0 (abc) embedded=2.0.0@7f5866dc\n" {
		t.Fatalf("embedded version: %d %q", code, h.stdout.String())
	}
	h = newHarness(t)
	if code := h.app.Main([]string{"bogus"}); code != 2 || !strings.Contains(h.stderr.String(), "usage:") {
		t.Fatalf("unknown subcommand: %d %q", code, h.stderr.String())
	}
	h = newHarness(t)
	if code := h.app.Main(nil); code != 2 {
		t.Fatal("no args must print usage")
	}
}

func TestTraceWritesCommandLine(t *testing.T) {
	h := newHarness(t)
	base := h.app.Getenv
	h.app.Getenv = func(k string) string {
		if k == TraceEnv {
			return "1"
		}
		return base(k)
	}
	h.app.Main([]string{"probe"})
	if !strings.Contains(h.stderr.String(), "idevstd exec: python3 "+route.ResolverPath(h.pluginRoot())+" probe") {
		t.Fatalf("trace missing: %q", h.stderr.String())
	}
}

func TestConfigRuntimeRootAndValidation(t *testing.T) {
	h := newHarness(t)
	custom := t.TempDir()
	os.MkdirAll(filepath.Dir(route.ResolverPath(route.PluginRoot(custom))), 0o755)
	os.WriteFile(route.ResolverPath(route.PluginRoot(custom)), []byte("#"), 0o644)
	h.app.Getenv = func(string) string { return "" }

	if code := h.app.Main([]string{"config", "set", "runtime_root=" + custom}); code != 0 {
		t.Fatalf("config set: %d %s", code, h.stdout.String())
	}
	h.stdout.Reset()
	if code := h.app.Main([]string{"config", "get", "runtime_root"}); code != 0 || strings.TrimSpace(h.stdout.String()) != filepath.Clean(custom) {
		t.Fatalf("config get: %d %q", code, h.stdout.String())
	}
	h.stdout.Reset()
	if code := h.app.Main([]string{"probe"}); code != 0 {
		t.Fatalf("probe via config runtime_root: %d %s", code, h.stdout.String())
	}
	envJoined := strings.Join(h.execs[0].env, ";")
	if !strings.Contains(envJoined, route.RuntimeRootEnv+"="+filepath.Clean(custom)) ||
		!strings.Contains(envJoined, route.PacksRootEnv+"=") ||
		!strings.Contains(envJoined, route.HomeEnv+"=") {
		t.Fatalf("expected runtime/packs/home env exports, got %v", h.execs[0].env)
	}
	h.stdout.Reset()
	h.app.Main([]string{"which"})
	var report map[string]any
	json.Unmarshal(h.stdout.Bytes(), &report)
	if report["runtime_root_source"] != "config" || report["runtime_root"] != filepath.Clean(custom) {
		t.Fatalf("which report: %v", report)
	}

	// Rejected config keys
	for _, bad := range []string{"runtime_root=relative/dir", "releases_root=" + custom, "default_release=1.0.0", "bogus=1"} {
		h.stdout.Reset()
		if code := h.app.Main([]string{"config", "set", bad}); code != route.ExitError {
			t.Fatalf("%s must be rejected: %d %s", bad, code, h.stdout.String())
		}
	}
}

func TestConfigSkillsTargetsAndUnset(t *testing.T) {
	h := newHarness(t)
	if code := h.app.Main([]string{"config", "set", "skills.targets=agents,claude,codex"}); code != 0 {
		t.Fatalf("config set skills.targets: %d %s", code, h.stdout.String())
	}
	h.stdout.Reset()
	if code := h.app.Main([]string{"config", "get", "skills.targets"}); code != 0 || strings.TrimSpace(h.stdout.String()) != "agents,claude,codex" {
		t.Fatalf("config get skills.targets: %d %q", code, h.stdout.String())
	}
	h.stdout.Reset()
	if code := h.app.Main([]string{"config", "unset", "skills.targets"}); code != 0 {
		t.Fatalf("unset: %d %s", code, h.stdout.String())
	}
	h.stdout.Reset()
	if code := h.app.Main([]string{"config", "get", "skills.targets"}); code != route.ExitError {
		t.Fatal("unset key must not be readable")
	}
	h.stdout.Reset()
	if code := h.app.Main([]string{"config", "path"}); code != 0 || !strings.HasSuffix(strings.TrimSpace(h.stdout.String()), filepath.Join(route.HomeDirName, route.ConfigFileName)) {
		t.Fatalf("config path: %d %q", code, h.stdout.String())
	}
}

func TestScriptPathMappingIncludesPreflightAndHandoff(t *testing.T) {
	root := filepath.Join("p", "root")
	cases := map[string]string{
		"validate_document":  filepath.Join(root, "skills", "inhere-doc-workflow", "scripts", "validate_document.py"),
		"validate_preflight": filepath.Join(root, "skills", "inhere-run-supmode", "scripts", "validate_preflight.py"),
		"validate_handoff":   filepath.Join(root, "skills", "inhere-create-handoff", "scripts", "validate_handoff.py"),
		"continuation_check": filepath.Join(root, "scripts", "continuation_check.py"),
	}
	for name, want := range cases {
		if got := route.PluginScriptPath(root, name); got != want {
			t.Fatalf("%s: %q want %q", name, got, want)
		}
	}
}

func TestConfigSkipEnvVarsAndLoaderSkip(t *testing.T) {
	h := newHarness(t)
	if code := h.app.Main([]string{"config", "set", "skip_env_vars=WORKER_JOB_ID,EXTRA_JOB_ID"}); code != 0 {
		t.Fatalf("config set skip_env_vars: %d %s", code, h.stdout.String())
	}
	h.stdout.Reset()
	if code := h.app.Main([]string{"config", "get", "skip_env_vars"}); code != 0 || strings.TrimSpace(h.stdout.String()) != "WORKER_JOB_ID,EXTRA_JOB_ID" {
		t.Fatalf("config get skip_env_vars: %d %q", code, h.stdout.String())
	}

	envMap := map[string]string{
		route.RuntimeRootEnv: h.runtimeRoot,
		route.PacksRootEnv:   h.packsRoot,
		"WORKER_JOB_ID":      "job-123",
	}
	h.app.Getenv = func(k string) string { return envMap[k] }

	// load, resolve, and probe short-circuit without spawning Python.
	for _, cmd := range []string{"load", "resolve", "probe"} {
		h.stdout.Reset()
		h.execs = nil
		if code := h.app.Main([]string{cmd, "--workspace", h.ws}); code != 0 {
			t.Fatalf("%s must exit 0 when skipped, got %d %s", cmd, code, h.stdout.String())
		}
		if len(h.execs) != 0 {
			t.Fatalf("%s must not exec Python when skipped: %v", cmd, h.execs)
		}
		var receipt map[string]any
		if err := json.Unmarshal(h.stdout.Bytes(), &receipt); err != nil {
			t.Fatalf("%s skipped output must be JSON: %v %q", cmd, err, h.stdout.String())
		}
		if receipt["command"] != cmd || receipt["status"] != "SKIPPED" || receipt["reason"] != "env:WORKER_JOB_ID" {
			t.Fatalf("%s unexpected skip receipt: %v", cmd, receipt)
		}
	}

	// which surfaces skip_env_vars and active skip status without skipping itself.
	h.stdout.Reset()
	if code := h.app.Main([]string{"which"}); code != 0 {
		t.Fatalf("which exit %d %s", code, h.stdout.String())
	}
	var whichReport map[string]any
	if err := json.Unmarshal(h.stdout.Bytes(), &whichReport); err != nil {
		t.Fatalf("which json: %v", err)
	}
	if whichReport["skip_active"] != true || whichReport["skip_reason"] != "env:WORKER_JOB_ID" {
		t.Fatalf("which must report active skip: %v", whichReport)
	}

	// Non-skippable loader/validation/lint commands must still execute normally.
	script := route.PluginScriptPath(h.pluginRoot(), "rule_lint")
	os.WriteFile(script, []byte("#"), 0o644)
	for _, args := range [][]string{
		{"validate", "--workspace", h.ws},
		{"render", "--workspace", h.ws},
		{"audit", "--workspace", h.ws},
		{"doctor", "--workspace", h.ws},
		{"lint", "--staged"},
		{"script", "validate_document", "--help"},
	} {
		h.stdout.Reset()
		h.execs = nil
		if code := h.app.Main(args); code != 0 {
			t.Fatalf("%v must not be skipped, exit %d %s", args, code, h.stdout.String())
		}
		if len(h.execs) != 1 {
			t.Fatalf("%v must exec target script even when skip_env_vars matches", args)
		}
	}

	// IDEV_STD_SKIP=0 overrides skip_env_vars and forces normal execution.
	envMap[route.SkipEnv] = "0"
	h.stdout.Reset()
	h.execs = nil
	if code := h.app.Main([]string{"load", "--task", "implement", "--workspace", h.ws}); code != 0 {
		t.Fatalf("IDEV_STD_SKIP=0 load exit %d %s", code, h.stdout.String())
	}
	if len(h.execs) != 1 {
		t.Fatalf("IDEV_STD_SKIP=0 must override skip_env_vars and exec resolver")
	}

	// IDEV_STD_SKIP=1 skips immediately even without a runtime or Python installed.
	delete(envMap, "WORKER_JOB_ID")
	envMap[route.SkipEnv] = "1"
	h.app.LookPath = func(string) (string, error) { return "", errors.New("nf") }
	os.Remove(route.ResolverPath(h.pluginRoot()))
	h.stdout.Reset()
	h.execs = nil
	if code := h.app.Main([]string{"load", "--workspace", h.ws}); code != 0 {
		t.Fatalf("IDEV_STD_SKIP=1 must exit 0 without runtime/python: %d %s", code, h.stdout.String())
	}
	if len(h.execs) != 0 || !strings.Contains(h.stdout.String(), `"reason":"IDEV_STD_SKIP=1"`) {
		t.Fatalf("unexpected IDEV_STD_SKIP=1 output: %s", h.stdout.String())
	}
}
