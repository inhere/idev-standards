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
	app     *App
	stdout  *bytes.Buffer
	stderr  *bytes.Buffer
	runs    []call
	execs   []call
	root    string
	ws      string
	home    string
	release string
	sel     string
	exit    int
}

func newHarness(t *testing.T) *harness {
	t.Helper()
	h := &harness{stdout: &bytes.Buffer{}, stderr: &bytes.Buffer{}, root: t.TempDir(), ws: t.TempDir(), home: t.TempDir(), release: "0.19.0", exit: 0}
	pluginRoot := route.PluginRoot(filepath.Join(h.root, h.release))
	os.MkdirAll(filepath.Join(pluginRoot, "scripts"), 0o755)
	os.MkdirAll(filepath.Join(h.root, "0.18.0"), 0o755)
	os.MkdirAll(filepath.Join(h.root, "not-a-release"), 0o755)
	os.WriteFile(filepath.Join(h.ws, route.ManifestName), []byte(`{"standards_release":"0.19.0"}`), 0o644)
	h.sel = `{"status":"SELECTED","plugin_root":` + jsonString(pluginRoot) + `,"resolver_path":` + jsonString(route.ResolverPath(pluginRoot)) + `,"standards_release":"0.19.0"}`
	h.app = &App{
		Getenv: func(k string) string { return map[string]string{route.ReleasesRootEnv: h.root}[k] },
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
			return route.CommandResult{Stdout: []byte(h.sel)}, nil
		},
		Exec: func(name string, args []string, extraEnv []string) int {
			h.execs = append(h.execs, call{name, args, extraEnv})
			return h.exit
		},
		UserHome: func() (string, error) { return h.home, nil },
		Version:  "9.9.9", Commit: "abc",
	}
	return h
}

// jsonString quotes a path for hand-built JSON; Windows paths contain
// backslashes that must be escaped.
func jsonString(s string) string {
	b, _ := json.Marshal(s)
	return string(b)
}

func (h *harness) pluginRoot() string { return route.PluginRoot(filepath.Join(h.root, h.release)) }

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

func TestLoaderCommandsDispatchToSelectedResolver(t *testing.T) {
	for cmd := range loaderCommands {
		h := newHarness(t)
		h.exit = 7
		code := h.app.Main([]string{cmd, "--task", "explain", "--workspace", h.ws})
		if code != 7 {
			t.Fatalf("%s: exit code must pass through, got %d", cmd, code)
		}
		if len(h.runs) != 1 || !strings.Contains(joined(h.runs[0]), route.LocatorPath(h.pluginRoot())+" select --workspace "+h.ws+" --entry universal --releases-root "+h.root) {
			t.Fatalf("%s: locator select not run as expected: %v", cmd, h.runs)
		}
		want := "python3 " + route.ResolverPath(h.pluginRoot()) + " " + cmd + " --task explain --workspace " + h.ws
		if len(h.execs) != 1 || joined(h.execs[0]) != want {
			t.Fatalf("%s: exec %v want %q", cmd, h.execs, want)
		}
	}
}

func TestWorkspaceFlagFormsAndPinWalkUp(t *testing.T) {
	h := newHarness(t)
	sub := filepath.Join(h.ws, "src", "pkg")
	os.MkdirAll(sub, 0o755)
	if code := h.app.Main([]string{"probe", "--workspace=" + sub}); code != 0 {
		t.Fatalf("exit %d stdout %s", code, h.stdout.String())
	}
	if !strings.Contains(joined(h.runs[0]), "--workspace "+sub) {
		t.Fatalf("workspace must be forwarded to the Locator: %v", h.runs)
	}
}

func TestReleaseOverridePolicy(t *testing.T) {
	for _, cmd := range []string{"load", "resolve", "probe", "trusted", "script"} {
		h := newHarness(t)
		args := []string{cmd, "--release", "0.18.0"}
		if cmd == "script" {
			args = append(args, "continuation_check")
		}
		if code := h.app.Main(args); code != route.ExitError || h.errorCode(t) != string(route.CodeReleaseOverrideRejected) {
			t.Fatalf("%s: --release must be rejected, got %d %s", cmd, code, h.stdout.String())
		}
		if len(h.runs)+len(h.execs) != 0 {
			t.Fatalf("%s: nothing may run after a rejected override", cmd)
		}
	}
	h := newHarness(t)
	h.sel = strings.ReplaceAll(h.sel, "0.19.0", "0.18.0")
	if code := h.app.Main([]string{"doctor", "--release", "0.18.0", "--consumer"}); code != 0 {
		t.Fatalf("doctor with --release: %d %s", code, h.stdout.String())
	}
	if !strings.Contains(h.stderr.String(), "release_override=true") {
		t.Fatal("override must be disclosed on stderr")
	}
	if !strings.Contains(joined(h.runs[0]), "--release 0.18.0") || !strings.Contains(joined(h.execs[0]), filepath.Join(h.root, "0.18.0")) {
		t.Fatalf("override must route to 0.18.0: %v %v", h.runs, h.execs)
	}
}

func TestWhichRunsNothing(t *testing.T) {
	h := newHarness(t)
	h.app.Run = func(string, []string, []string) (route.CommandResult, error) {
		t.Fatal("which must not run the Locator")
		return route.CommandResult{}, nil
	}
	h.app.Exec = func(string, []string, []string) int { t.Fatal("which must not exec"); return 0 }
	if code := h.app.Main([]string{"which"}); code != 0 {
		t.Fatalf("which exit %d", code)
	}
	var report map[string]any
	json.Unmarshal(h.stdout.Bytes(), &report)
	if report["workspace_pin"] != "0.19.0" || report["release_dir"] != filepath.Join(h.root, "0.19.0") || report["locator"] != route.LocatorPath(h.pluginRoot()) {
		t.Fatalf("which report %v", report)
	}
	if v, ok := report["embedded_release"]; !ok || v != "" {
		t.Fatalf("which must report an empty embedded_release without a bundle: %v", report)
	}
}

func TestReleasesListsStrictSemverOnly(t *testing.T) {
	h := newHarness(t)
	if code := h.app.Main([]string{"releases"}); code != 0 {
		t.Fatal("releases must succeed")
	}
	var out struct {
		Releases []string `json:"releases"`
		Pin      string   `json:"workspace_pin"`
	}
	json.Unmarshal(h.stdout.Bytes(), &out)
	if strings.Join(out.Releases, ",") != "0.18.0,0.19.0" || out.Pin != "0.19.0" {
		t.Fatalf("releases %+v", out)
	}
}

func TestScriptWhitelist(t *testing.T) {
	h := newHarness(t)
	if code := h.app.Main([]string{"script", "rm_rf", "--x"}); code != route.ExitError || h.errorCode(t) != string(route.CodeLocatorDispatchFailed) {
		t.Fatalf("non-whitelisted script must fail: %d %s", code, h.stdout.String())
	}
	h = newHarness(t)
	if code := h.app.Main([]string{"script", "continuation_check", "--state", "s.json"}); code != 0 {
		t.Fatalf("whitelisted script exit %d %s", code, h.stdout.String())
	}
	want := "python3 " + route.PluginScriptPath(h.pluginRoot(), "continuation_check") + " --state s.json"
	if joined(h.execs[0]) != want {
		t.Fatalf("exec %q want %q", joined(h.execs[0]), want)
	}
}

func TestScriptHelpIsForwardedToScript(t *testing.T) {
	for _, flag := range []string{"--help", "-h"} {
		h := newHarness(t)
		if code := h.app.Main([]string{"script", "validate_document", flag}); code != 0 {
			t.Fatalf("%s must reach the script: %d %s", flag, code, h.stdout.String())
		}
		want := "python3 " + route.PluginScriptPath(h.pluginRoot(), "validate_document") + " " + flag
		if joined(h.execs[0]) != want {
			t.Fatalf("exec %q want %q", joined(h.execs[0]), want)
		}
	}
}

func TestReleaseFlowIsWhitelisted(t *testing.T) {
	h := newHarness(t)
	if code := h.app.Main([]string{"script", "release_flow", "status", "--version", "0.20.0"}); code != 0 {
		t.Fatalf("release_flow must be whitelisted: %d %s", code, h.stdout.String())
	}
	want := "python3 " + route.PluginScriptPath(h.pluginRoot(), "release_flow") + " status --version 0.20.0"
	if joined(h.execs[0]) != want {
		t.Fatalf("exec %q want %q", joined(h.execs[0]), want)
	}
}

func TestScriptArgsAfterNameAreVerbatim(t *testing.T) {
	h := newHarness(t)
	code := h.app.Main([]string{"script", "--workspace", h.ws, "runtime_release_promotion", "apply", "--release", "0.20.0", "--releases-root", "/r"})
	if code != 0 {
		t.Fatalf("script-owned --release must not be rejected: %d %s", code, h.stdout.String())
	}
	want := "python3 " + route.PluginScriptPath(h.pluginRoot(), "runtime_release_promotion") + " apply --release 0.20.0 --releases-root /r"
	if joined(h.execs[0]) != want {
		t.Fatalf("exec %q want %q", joined(h.execs[0]), want)
	}
	if !strings.Contains(joined(h.runs[0]), "--workspace "+h.ws) {
		t.Fatalf("routing --workspace before the name must reach the Locator: %v", h.runs)
	}
}

func TestTrustedDispatchesThroughLocator(t *testing.T) {
	h := newHarness(t)
	if code := h.app.Main([]string{"trusted", "--workspace", h.ws, "--", "--task", "explain"}); code != 0 {
		t.Fatal("trusted exit")
	}
	want := "python3 " + route.LocatorPath(h.pluginRoot()) + " exec-trusted --workspace " + h.ws + " --entry trusted --releases-root " + h.root + " --task explain"
	if len(h.runs) != 0 || joined(h.execs[0]) != want {
		t.Fatalf("trusted exec %q want %q (runs=%v)", joined(h.execs[0]), want, h.runs)
	}
}

func TestExactStandardsRootSkipsPin(t *testing.T) {
	h := newHarness(t)
	exact := t.TempDir()
	h.sel = `{"status":"SELECTED","plugin_root":` + jsonString(exact) + `,"resolver_path":` + jsonString(route.ResolverPath(exact)) + `}`
	h.app.Getenv = func(string) string { return "" } // no releases root at all
	if code := h.app.Main([]string{"probe", "--standards-root", exact}); code != 0 {
		t.Fatalf("exact root probe: %d %s", code, h.stdout.String())
	}
	if !strings.Contains(joined(h.runs[0]), route.LocatorPath(exact)+" select") || !strings.Contains(joined(h.runs[0]), "--standards-root "+exact) {
		t.Fatalf("exact root must use that root's Locator: %v", h.runs)
	}
}

func TestLocatorRefusalPassesThrough(t *testing.T) {
	h := newHarness(t)
	h.app.Run = func(string, []string, []string) (route.CommandResult, error) {
		return route.CommandResult{Stdout: []byte(`{"status":"ERROR","code":"WORKSPACE_MANIFEST_INVALID"}`), Stderr: []byte("locator says no\n"), Exit: 2}, nil
	}
	if code := h.app.Main([]string{"load", "--task", "explain"}); code != 2 {
		t.Fatalf("locator exit must pass through, got %d", code)
	}
	if !strings.Contains(h.stdout.String(), "WORKSPACE_MANIFEST_INVALID") || !strings.Contains(h.stderr.String(), "locator says no") || len(h.execs) != 0 {
		t.Fatalf("refusal output must be verbatim and nothing executed: %q %q %v", h.stdout.String(), h.stderr.String(), h.execs)
	}
}

func TestRoutingErrorsAreJsonExit3(t *testing.T) {
	h := newHarness(t)
	h.app.Getenv = func(string) string { return "" }
	h.app.UserHome = func() (string, error) { return "", errors.New("no home") }
	if code := h.app.Main([]string{"probe"}); code != route.ExitError || h.errorCode(t) != string(route.CodeReleasesRootMissing) {
		t.Fatalf("missing root: %d %s", code, h.stdout.String())
	}
	h = newHarness(t)
	h.app.Getenv = func(string) string { return "" }
	// With no flag, env or config the root defaults to ~/.idevstd/releases.
	if code := h.app.Main([]string{"probe"}); code != route.ExitError || h.errorCode(t) != string(route.CodeReleaseDirMissing) ||
		!strings.Contains(h.stdout.String(), filepath.Join(h.home, route.HomeDirName, route.DefaultReleasesDir)) {
		t.Fatalf("default root: %d %s", code, h.stdout.String())
	}
	h = newHarness(t)
	h.app.Getwd = func() (string, error) { return t.TempDir(), nil }
	// No workspace pin now falls back to default_release; with no stable
	// pointer in the releases root that fails closed on the new code.
	if code := h.app.Main([]string{"probe"}); code != route.ExitError || h.errorCode(t) != string(route.CodeDefaultReleaseUnresolved) {
		t.Fatalf("missing manifest without a stable pointer: %d %s", code, h.stdout.String())
	}
	h = newHarness(t)
	os.WriteFile(filepath.Join(h.ws, route.ManifestName), []byte(`{"standards_release":"0.17.0"}`), 0o644)
	if code := h.app.Main([]string{"probe"}); code != route.ExitError || h.errorCode(t) != string(route.CodeReleaseDirMissing) {
		t.Fatalf("missing release dir: %d %s", code, h.stdout.String())
	}
	h = newHarness(t)
	h.app.LookPath = func(string) (string, error) { return "", errors.New("nf") }
	if code := h.app.Main([]string{"probe"}); code != route.ExitError || h.errorCode(t) != string(route.CodePythonNotFound) {
		t.Fatalf("missing python: %d %s", code, h.stdout.String())
	}
}

func TestVersionAndUsage(t *testing.T) {
	h := newHarness(t)
	if code := h.app.Main([]string{"version"}); code != 0 || h.stdout.String() != "idevstd 9.9.9 (abc) embedded=none\n" {
		t.Fatalf("version: %d %q", code, h.stdout.String())
	}
	h = newHarness(t)
	h.app.Embedded = func() ([]byte, embedded.Meta, bool) {
		return []byte("b"), embedded.Meta{Release: "0.27.0", Revision: "7f5866dc570818c8", BundleSHA256: "x"}, true
	}
	if code := h.app.Main([]string{"version"}); code != 0 || h.stdout.String() != "idevstd 9.9.9 (abc) embedded=0.27.0@7f5866dc\n" {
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

func TestConfigReleasesRootWithoutEnv(t *testing.T) {
	h := newHarness(t)
	root := h.root
	h.app.Getenv = func(string) string { return "" } // no IDEV_STD_RELEASES_ROOT at all
	if code := h.app.Main([]string{"config", "set", "releases_root=" + root}); code != 0 {
		t.Fatalf("config set: %d %s", code, h.stdout.String())
	}
	if _, err := os.Stat(filepath.Join(h.home, route.HomeDirName, route.ConfigFileName)); err != nil {
		t.Fatal("config file must be written under ~/.idevstd/")
	}
	h.stdout.Reset()
	if code := h.app.Main([]string{"config", "get", "releases_root"}); code != 0 || strings.TrimSpace(h.stdout.String()) != root {
		t.Fatalf("config get: %d %q", code, h.stdout.String())
	}
	h.stdout.Reset()
	if code := h.app.Main([]string{"probe"}); code != 0 {
		t.Fatalf("probe via config root: %d %s", code, h.stdout.String())
	}
	wantEnv := route.ReleasesRootEnv + "=" + root
	if len(h.runs[0].env) != 1 || h.runs[0].env[0] != wantEnv || len(h.execs[0].env) != 1 || h.execs[0].env[0] != wantEnv {
		t.Fatalf("resolved root must be exported to the Locator and Loader: %v %v", h.runs[0].env, h.execs[0].env)
	}
	h.stdout.Reset()
	h.app.Main([]string{"which"})
	var report map[string]any
	json.Unmarshal(h.stdout.Bytes(), &report)
	if report["releases_root_source"] != "config" || report["releases_root"] != root {
		t.Fatalf("which must report the config source: %v", report)
	}
}

func TestEnvWinsOverConfigAndNoEnvInjectionWhenEqual(t *testing.T) {
	h := newHarness(t)
	other := t.TempDir()
	route.SaveConfig(filepath.Join(h.home, ".config", "idev-std", "config.json"), map[string]string{"releases_root": other})
	if code := h.app.Main([]string{"probe"}); code != 0 {
		t.Fatalf("probe: %d %s", code, h.stdout.String())
	}
	if len(h.execs[0].env) != 0 {
		t.Fatalf("no env injection needed when the environment already holds the root: %v", h.execs[0].env)
	}
	if !strings.Contains(joined(h.runs[0]), "--releases-root "+h.root) {
		t.Fatalf("environment root must win over config: %v", h.runs[0])
	}
}

func TestConfigValidationAndUnset(t *testing.T) {
	h := newHarness(t)
	if code := h.app.Main([]string{"config", "set", "releases_root=relative/dir"}); code != route.ExitError {
		t.Fatalf("relative root must be rejected: %d %s", code, h.stdout.String())
	}
	h = newHarness(t)
	if code := h.app.Main([]string{"config", "set", "bogus=1"}); code != route.ExitError {
		t.Fatal("unknown key must be rejected")
	}
	h = newHarness(t)
	h.app.Main([]string{"config", "set", "python=/opt/py"})
	h.stdout.Reset()
	if code := h.app.Main([]string{"config", "unset", "python"}); code != 0 {
		t.Fatalf("unset: %d %s", code, h.stdout.String())
	}
	h.stdout.Reset()
	if code := h.app.Main([]string{"config", "get", "python"}); code != route.ExitError {
		t.Fatal("unset key must not be readable")
	}
	h.stdout.Reset()
	if code := h.app.Main([]string{"config", "path"}); code != 0 || !strings.HasSuffix(strings.TrimSpace(h.stdout.String()), filepath.Join(route.HomeDirName, route.ConfigFileName)) {
		t.Fatalf("config path: %d %q", code, h.stdout.String())
	}
	h.stdout.Reset()
	if code := h.app.Main([]string{"config"}); code != 2 {
		t.Fatal("config without an operation must print usage")
	}
}

func TestUnboundUsesDefaultRelease(t *testing.T) {
	h := newHarness(t)
	h.app.Getwd = func() (string, error) { return t.TempDir(), nil } // no standards.json anywhere
	os.WriteFile(filepath.Join(h.root, route.StablePointerFile), []byte("0.19.0\n"), 0o644)
	if code := h.app.Main([]string{"probe"}); code != 0 {
		t.Fatalf("stable pointer must resolve the release: %d %s", code, h.stdout.String())
	}
	if !strings.Contains(joined(h.runs[0]), "--release 0.19.0") {
		t.Fatalf("resolved release must reach the Locator: %v", h.runs[0])
	}

	h = newHarness(t)
	h.app.Getwd = func() (string, error) { return t.TempDir(), nil }
	os.WriteFile(filepath.Join(h.root, route.StablePointerFile), []byte("latest\n"), 0o644)
	if code := h.app.Main([]string{"probe"}); code != route.ExitError || h.errorCode(t) != string(route.CodeDefaultReleaseUnresolved) {
		t.Fatalf("a non-SemVer stable pointer must fail closed: %d %s", code, h.stdout.String())
	}

	h = newHarness(t)
	h.app.Getwd = func() (string, error) { return t.TempDir(), nil }
	os.WriteFile(filepath.Join(h.root, route.StablePointerFile), []byte("0.19.0\n"), 0o644)
	route.SaveConfig(filepath.Join(h.home, ".config", "idev-std", "config.json"),
		map[string]string{"default_release": "0.18.0"})
	// The stub Locator must answer for the release the binary actually routes to.
	os.MkdirAll(filepath.Join(route.PluginRoot(filepath.Join(h.root, "0.18.0")), "scripts"), 0o755)
	h.sel = strings.ReplaceAll(h.sel, "0.19.0", "0.18.0")
	if code := h.app.Main([]string{"probe"}); code != 0 {
		t.Fatalf("configured default_release: %d %s", code, h.stdout.String())
	}
	if !strings.Contains(joined(h.runs[0]), "--release 0.18.0") {
		t.Fatalf("an explicit default_release must win over the stable pointer: %v", h.runs[0])
	}

	h = newHarness(t)
	if code := h.app.Main([]string{"config", "set", "default_release=newest"}); code != route.ExitError {
		t.Fatal("default_release must reject a non-SemVer, non-stable value")
	}

	h = newHarness(t)
	if code := h.app.Main([]string{"which"}); code != 0 {
		t.Fatalf("a bound workspace must not consult default_release: %d %s", code, h.stdout.String())
	}
	var report map[string]any
	json.Unmarshal(h.stdout.Bytes(), &report)
	if report["workspace_pin"] != "0.19.0" || report["release_source"] != "" {
		t.Fatalf("bound workspace report: %v", report)
	}
}

func TestConfigWriteMigratesTheLegacyFile(t *testing.T) {
	h := newHarness(t)
	legacy := filepath.Join(h.home, ".config", "idev-std", "config.json")
	route.SaveConfig(legacy, map[string]string{"python": "/opt/py"})
	if code := h.app.Main([]string{"config", "set", route.PackSourceKey("company") + "=git@example.invalid:g/rules.git"}); code != 0 {
		t.Fatalf("config set: %d %s", code, h.stdout.String())
	}
	var out map[string]any
	json.Unmarshal(h.stdout.Bytes(), &out)
	if out["migrated_from"] != legacy {
		t.Fatalf("first write must report the migration: %v", out)
	}
	values, err := route.LoadConfig(filepath.Join(h.home, route.HomeDirName, route.ConfigFileName))
	if err != nil || values["python"] != "/opt/py" || values[route.PackSourceKey("company")] == "" {
		t.Fatalf("new file must carry the legacy values and the new key: %v %v", err, values)
	}
	if _, err := os.Stat(legacy); err != nil {
		t.Fatal("the legacy file must be left in place")
	}
}

func TestRoutingErrorsCarryOneRecoveryCommand(t *testing.T) {
	h := newHarness(t)
	os.WriteFile(filepath.Join(h.ws, route.ManifestName), []byte(`{"standards_release":"0.30.0"}`), 0o644)
	if code := h.app.Main([]string{"probe"}); code != route.ExitError {
		t.Fatalf("missing release: %d", code)
	}
	var out map[string]string
	if err := json.Unmarshal(h.stdout.Bytes(), &out); err != nil || out["error"] != string(route.CodeReleaseDirMissing) || out["next"] != "idevstd sync" {
		t.Fatalf("error JSON must stay one line with a next command: %v %q", err, h.stdout.String())
	}
	if strings.Count(strings.TrimSpace(h.stdout.String()), "\n") != 0 {
		t.Fatalf("error must be a single line: %q", h.stdout.String())
	}
}

func TestScriptPathMapping(t *testing.T) {
	root := filepath.Join("p", "root")
	cases := map[string]string{
		"validate_document":  filepath.Join(root, "skills", "inhere-doc-workflow", "scripts", "validate_document.py"),
		"continuation_check": filepath.Join(root, "scripts", "continuation_check.py"),
	}
	for name, want := range cases {
		if got := route.PluginScriptPath(root, name); got != want {
			t.Fatalf("%s: %q want %q", name, got, want)
		}
	}
	h := newHarness(t)
	if code := h.app.Main([]string{"script", "validate_document", "--kind", "design", "d.md"}); code != 0 {
		t.Fatalf("validate_document must be whitelisted: %d %s", code, h.stdout.String())
	}
	want := "python3 " + route.PluginScriptPath(h.pluginRoot(), "validate_document") + " --kind design d.md"
	if joined(h.execs[0]) != want || !strings.Contains(want, "inhere-doc-workflow") {
		t.Fatalf("exec %q want %q", joined(h.execs[0]), want)
	}
}

func TestLintForwardsArgsVerbatimAndPassesExit(t *testing.T) {
	h := newHarness(t)
	h.exit = 1
	script := route.PluginScriptPath(h.pluginRoot(), "rule_lint")
	os.WriteFile(script, []byte("#"), 0o644)
	args := []string{"--workspace", h.ws, "--staged", "--json", "--rule", "GR104"}
	if code := h.app.Main(append([]string{"lint"}, args...)); code != 1 {
		t.Fatalf("lint exit must pass through, got %d %s", code, h.stdout.String())
	}
	want := "python3 " + script + " " + strings.Join(args, " ")
	if len(h.execs) != 1 || joined(h.execs[0]) != want {
		t.Fatalf("exec %v want %q", h.execs, want)
	}
}

func TestLintRuntimeWithoutScriptIsUnsupported(t *testing.T) {
	h := newHarness(t)
	if code := h.app.Main([]string{"lint", "--staged"}); code != route.ExitError || h.errorCode(t) != "LINT_RUNTIME_UNSUPPORTED" {
		t.Fatalf("want LINT_RUNTIME_UNSUPPORTED, got %d %s", code, h.stdout.String())
	}
	if !strings.Contains(h.stdout.String(), "把 pin 升到 1.6.0 或更高") || len(h.execs) != 0 {
		t.Fatalf("message/exec wrong: %s %v", h.stdout.String(), h.execs)
	}
}
