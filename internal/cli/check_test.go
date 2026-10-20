package cli

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/inhere/idev-standards/internal/route"
)

// ---- C6: check and setup --------------------------------------------------------

// shimAnswers fakes `skill-shims`: verify answers verifyCode (empty = verified),
// install and preview succeed unless installCode is set.
func (o *orch) shimAnswers(verifyCode, installCode string) {
	o.answer["skill-shims"] = func(args []string) (string, int) {
		op, adapter := args[1], argAfter(args, "--adapter")
		fail := func(code string) (string, int) { return mustJSON(map[string]any{"code": code, "message": "x"}), 2 }
		switch op {
		case "verify":
			if verifyCode != "" {
				return fail(verifyCode)
			}
			return mustJSON(map[string]any{"status": "VERIFIED", "target": "/shim/" + adapter}), 0
		case "install":
			if installCode != "" {
				return fail(installCode)
			}
			return mustJSON(map[string]any{"status": "APPLIED", "target": "/shim/" + adapter}), 0
		}
		return mustJSON(map[string]any{"status": "PREVIEW", "target": "/shim/" + adapter}), 0
	}
}

// healthy prepares an installed 1.1.0 core with stable, a registered
// reachable pack and a bound workspace pinning both; it returns the workspace.
func (o *orch) healthy(t *testing.T) string {
	t.Helper()
	_, url, commits := gitSource(t, "demo", "1.0.0")
	o.addPackSource("demo", url)
	o.install("1.1.0", "pin")
	os.WriteFile(filepath.Join(o.root, "stable"), []byte("1.1.0\n"), 0o644)
	o.installPackDir("demo", "1.0.0")
	o.shimAnswers("", "")
	o.app.Getwd = func() (string, error) { return t.TempDir(), nil }
	return o.bind("1.1.0", pinExtra(installRevision, "demo", "1.0.0", commits["1.0.0"]))
}

func (o *orch) report(t *testing.T) (string, map[string]checkItem) {
	t.Helper()
	var r struct {
		Status string      `json:"status"`
		Items  []checkItem `json:"items"`
	}
	if err := json.Unmarshal(o.stdout.Bytes(), &r); err != nil {
		t.Fatalf("stdout is not one check report: %q", o.stdout.String())
	}
	items := map[string]checkItem{}
	for _, item := range r.Items {
		items[item.Name] = item
	}
	return r.Status, items
}

func TestCheckOnAHealthyMachine(t *testing.T) {
	o := newOrch(t)
	ws := o.healthy(t)
	if code := o.main("check", "--workspace", ws); code != 0 {
		t.Fatalf("exit %d %s", code, o.stdout.String())
	}
	status, items := o.report(t)
	if status != checkOK {
		t.Fatalf("status %s: %v", status, items)
	}
	for _, name := range []string{"idevstd", "git", "python", "global_dir", "releases_root", "stable", "pack:demo", "workspace_core", "workspace_pack", "shim:universal", "shim:claude", "codex_cache"} {
		if items[name].Status != checkOK {
			t.Errorf("%s: %+v", name, items[name])
		}
	}
	if !strings.Contains(o.stderr.String(), "[OK  ] git") || !strings.Contains(o.stderr.String(), "check: OK") {
		t.Fatalf("human table: %q", o.stderr.String())
	}
	if len(o.promotions) != 0 {
		t.Fatalf("check writes no releases: %v", o.promotions)
	}
}

func TestCheckFailuresExitNonZeroWithAFixCommand(t *testing.T) {
	o := newOrch(t)
	ws := o.healthy(t)
	o.pythonVersion = "3.9.7"
	lookPath := o.app.LookPath
	o.app.LookPath = func(n string) (string, error) {
		if n == "git" {
			return "", errors.New("not found")
		}
		return lookPath(n)
	}
	os.RemoveAll(filepath.Join(o.root, "1.1.0"))
	os.RemoveAll(filepath.Join(o.root, "packs"))
	if code := o.main("check", "--workspace", ws); code != route.ExitError {
		t.Fatalf("exit %d", code)
	}
	status, items := o.report(t)
	if status != checkFail {
		t.Fatalf("status %s", status)
	}
	for name, fixContains := range map[string]string{
		"git": "install git", "python": "Python 3.11", "workspace_core": "idevstd sync", "workspace_pack": "idevstd sync",
	} {
		if it := items[name]; it.Status != checkFail || !strings.Contains(it.Fix, fixContains) {
			t.Errorf("%s: %+v", name, it)
		}
	}
	if it := items["stable"]; it.Status != checkWarn || it.Fix != "idevstd sync" {
		t.Errorf("stable points at an uninstalled core: %+v", it)
	}
	if it := items["pack:demo"]; it.Status != checkWarn {
		t.Errorf("without git the pack access is not tested: %+v", it)
	}
}

func TestCheckWarningsDoNotFail(t *testing.T) {
	o := newOrch(t)
	ws := o.healthy(t)
	o.addPackSource("gone", "file://"+filepath.ToSlash(filepath.Join(t.TempDir(), "missing-repo")))
	o.shimAnswers("SKILL_SHIM_OWNERSHIP_INVALID", "")
	os.Remove(filepath.Join(o.root, "stable"))
	legacy := filepath.Join(o.home, ".config", "idev-std", "config.json")
	os.MkdirAll(filepath.Dir(legacy), 0o755)
	os.WriteFile(legacy, []byte(`{"python":"python3"}`), 0o644)
	lookPath := o.app.LookPath
	o.app.LookPath = func(n string) (string, error) {
		if n == "codex" {
			return "/bin/codex", nil
		}
		return lookPath(n)
	}
	o.codexList = "Marketplace `m`\ninhere-dev-standards@m  installed, enabled  1.0.0  /somewhere\n"
	if code := o.main("check", "--workspace", ws); code != 0 {
		t.Fatalf("warnings keep exit 0, got %d %s", code, o.stdout.String())
	}
	status, items := o.report(t)
	if status != checkWarn {
		t.Fatalf("status %s", status)
	}
	checks := map[string]string{
		"pack:gone": "ls-remote", "shim:universal": "idevstd setup", "stable": "idevstd setup",
		"codex_cache": "official Codex plugin flow", "legacy_config": "delete ",
	}
	for name, fixContains := range checks {
		if it := items[name]; it.Status != checkWarn || !strings.Contains(it.Fix, fixContains) {
			t.Errorf("%s: %+v", name, it)
		}
	}
	if items["pack:demo"].Status != checkOK {
		t.Errorf("a reachable pack stays OK: %+v", items["pack:demo"])
	}
	if o.codexCalls != 1 {
		t.Fatalf("codex is only read: %d", o.codexCalls)
	}
}

func TestCheckPackAccessTimesOutAsAWarning(t *testing.T) {
	o := newOrch(t)
	ws := o.healthy(t)
	o.app.CheckTimeout = 30 * time.Millisecond
	run := o.app.Run
	o.app.Run = func(name string, args []string, env []string) (route.CommandResult, error) {
		if name == "git" && len(args) > 0 && args[0] == "ls-remote" {
			time.Sleep(300 * time.Millisecond)
		}
		return run(name, args, env)
	}
	if code := o.main("check", "--workspace", ws); code != 0 {
		t.Fatalf("exit %d", code)
	}
	if _, items := o.report(t); items["pack:demo"].Status != checkWarn || !strings.Contains(items["pack:demo"].Detail, "did not answer") {
		t.Fatalf("%+v", items["pack:demo"])
	}
}

func TestCheckNeverProbesTheReleasesRootAndOutsideAWorkspaceIsQuiet(t *testing.T) {
	o := newOrch(t)
	probes := 0
	o.app.ProbeAtomic = failingProbe(&probes)
	o.app.Getwd = func() (string, error) { return t.TempDir(), nil }
	os.RemoveAll(filepath.Join(o.home, ".idevstd"))
	o.main("check")
	if probes != 0 {
		t.Fatalf("check probed %d times", probes)
	}
	_, items := o.report(t)
	if items["workspace"].Status != checkOK {
		t.Fatalf("%+v", items["workspace"])
	}
	if it := items["global_dir"]; it.Status != checkWarn || it.Fix != "idevstd setup" {
		t.Fatalf("a missing global directory is setup's job: %+v", it)
	}
	if code := o.main("check", "extra"); code != 2 {
		t.Fatalf("usage %d", code)
	}
}

func TestSetupOnAnEmptyHome(t *testing.T) {
	o := newOrch(t)
	_, url, _ := gitSource(t, "demo", "1.0.0")
	o.locators["1.1.0"] = []string{"pin"}
	o.shimAnswers("", "")
	o.app.Getwd = func() (string, error) { return t.TempDir(), nil }
	// The shim verification of the closing check follows the installs.
	if code := o.main("setup", "--pack", url); code != 0 {
		t.Fatalf("setup: %d %s %s", code, o.stdout.String(), o.stderr.String())
	}
	var doc map[string]any
	if err := json.Unmarshal(o.stdout.Bytes(), &doc); err != nil {
		t.Fatalf("one JSON document expected: %q", o.stdout.String())
	}
	if doc["check"].(map[string]any)["status"] != checkOK {
		t.Fatalf("the closing check: %v", doc["check"])
	}
	if len(o.promotions) != 2 || argAfter(o.promotions[0].args, "--release") != "1.1.0" {
		t.Fatalf("embedded core installed offline: %v", o.promotions)
	}
	if raw, _ := os.ReadFile(filepath.Join(o.root, "stable")); strings.TrimSpace(string(raw)) != "1.1.0" {
		t.Fatalf("stable %q", raw)
	}
	cfg, _ := route.LoadConfig(filepath.Join(o.home, ".idevstd", "config.json"))
	if cfg[route.PackSourceKey("demo")] != url {
		t.Fatalf("pack source registered: %v", cfg)
	}
	for _, dir := range []string{"cache", "locks"} {
		if info, err := os.Stat(filepath.Join(o.home, ".idevstd", dir)); err != nil || !info.IsDir() {
			t.Fatalf("%s: %v", dir, err)
		}
	}
	var installs []string
	for _, r := range o.resolvers {
		if r.args[0] == "skill-shims" && r.args[1] != "verify" {
			installs = append(installs, r.args[1]+":"+argAfter(r.args, "--adapter"))
			if argAfter(r.args, "--scope") != "user" || argAfter(r.args, "--standards-root") != route.PluginRoot(filepath.Join(o.root, "1.1.0")) {
				t.Fatalf("shim scope/root: %v", r.args)
			}
		}
	}
	if strings.Join(installs, " ") != "preview:universal install:universal preview:claude install:claude" {
		t.Fatalf("shim sequence %v", installs)
	}
	if !contains(o.resolvers[1].args, "--apply") {
		t.Fatalf("install applies: %v", o.resolvers[1].args)
	}
}

func TestSetupNoShimsAndShimFailuresAreNotFatal(t *testing.T) {
	o := newOrch(t)
	o.locators["1.1.0"] = []string{"pin"}
	o.shimAnswers("", "")
	o.app.Getwd = func() (string, error) { return t.TempDir(), nil }
	if code := o.main("setup", "--no-shims"); code != 0 {
		t.Fatalf("setup: %d %s", code, o.stdout.String())
	}
	for _, r := range o.resolvers {
		if r.args[0] == "skill-shims" && r.args[1] != "verify" {
			t.Fatalf("--no-shims installs nothing: %v", r.args)
		}
	}
	if o.json(t)["shims"] != "SKIPPED" {
		t.Fatalf("%v", o.json(t))
	}
	o.resolvers = nil
	o.shimAnswers("SKILL_SHIM_CONFLICT", "SKILL_SHIM_CONFLICT")
	if code := o.main("setup"); code != 0 {
		t.Fatalf("a shim conflict is a warning: %d %s", code, o.stdout.String())
	}
	shims, _ := o.json(t)["shims"].(map[string]any)
	if !strings.HasPrefix(shims["universal"].(string), "FAILED: SKILL_SHIM_CONFLICT") {
		t.Fatalf("%v", shims)
	}
	if !strings.Contains(o.stderr.String(), "shim universal not installed") {
		t.Fatalf("%q", o.stderr.String())
	}
}

func TestSetupFailures(t *testing.T) {
	o := newOrch(t)
	o.app.Embedded = nil
	if code := o.main("setup", "--no-shims"); code != route.ExitError {
		t.Fatalf("exit %d", code)
	}
	if c, _ := o.errorJSON(t); c != string(route.CodeInstallBundleUnavailable) {
		t.Fatalf("no embedded core and no installed core: %s", c)
	}
	probes := 0
	o.app.ProbeAtomic = failingProbe(&probes)
	if code := o.main("setup", "--pack", "file:///x"); code != route.ExitError {
		t.Fatalf("exit %d", code)
	}
	if c, next := o.errorJSON(t); c != string(route.CodeHostExecutionRequired) || !strings.HasPrefix(next, "idevstd setup --pack file:///x") {
		t.Fatalf("%s %s", c, next)
	}
	if code := o.main("setup", "stray"); code != 2 {
		t.Fatalf("usage %d", code)
	}
}

// User-scope shims do not depend on the working directory: a directory bound
// to another release must not steer the Locator or the skill-shims calls.
func TestSetupAndCheckShimsIgnoreTheWorkingDirectoryPin(t *testing.T) {
	o := newOrch(t)
	o.locators["1.1.0"] = []string{"pin"}
	o.shimAnswers("", "")
	o.install("1.0.0", "pin")
	cwd := o.bind("1.0.0", "")
	o.app.Getwd = func() (string, error) { return cwd, nil }
	global := filepath.Join(o.home, ".idevstd")
	assertGlobal := func(step string) {
		t.Helper()
		if len(o.locatorCalls) == 0 {
			t.Fatalf("%s: the Locator selected nothing", step)
		}
		for _, c := range o.locatorCalls {
			if ws := argAfter(c.args, "--workspace"); ws != global || argAfter(c.args, "--release") != "1.1.0" {
				t.Fatalf("%s: shim Locator workspace %q release %q, want %q 1.1.0: %v", step, ws, argAfter(c.args, "--release"), global, c.args)
			}
		}
		for _, r := range o.resolvers {
			if r.args[0] == "skill-shims" && (contains(r.args, cwd) || contains(r.args, "--workspace")) {
				t.Fatalf("%s: skill-shims must not carry the working directory: %v", step, r.args)
			}
		}
	}
	if code := o.main("setup"); code != 0 {
		t.Fatalf("setup: %d %s %s", code, o.stdout.String(), o.stderr.String())
	}
	assertGlobal("setup")
	o.locatorCalls, o.resolvers = nil, nil
	o.main("check")
	assertGlobal("check")
}

// The global directory may sit below a bound workspace (a temporary HOME inside
// a repository): the Locator is asked not to read any pin for the shims.
func TestShimLocatorSkipsTheWorkspacePin(t *testing.T) {
	o := newOrch(t)
	o.locators["1.1.0"] = []string{"pin"}
	o.shimAnswers("", "")
	o.app.Getwd = func() (string, error) { return t.TempDir(), nil }
	if code := o.main("setup"); code != 0 {
		t.Fatalf("setup: %d %s", code, o.stderr.String())
	}
	o.locatorCalls = nil
	o.main("check")
	if len(o.locatorCalls) == 0 {
		t.Fatal("no Locator call")
	}
	for _, c := range o.locatorCalls {
		if !contains(c.args, "--user-scope") || argAfter(c.args, "--command-mode") != "skill-shims" || contains(c.args, "--standards-root") {
			t.Fatalf("shim Locator must be a user-scope selection: %v", c.args)
		}
	}
}
