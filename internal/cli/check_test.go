package cli

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/inhere/idev-standards/internal/route"
)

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

func (o *orch) makeHealthyRuntime() {
	o.t.Helper()
	writeSkillFixtureRuntime(o.t, o.pluginRoot(), "2.0.0")
}

func TestCheckOnAHealthySingleRuntime(t *testing.T) {
	o := newOrch(t)
	o.makeHealthyRuntime()
	if code := o.main("skills", "sync"); code != 0 {
		t.Fatalf("skills sync: %d %s", code, o.stdout.String())
	}
	_, url, _ := gitSource(t, "demo", "1.0.0")
	o.addPackSource("demo", url)
	if code := o.main("check"); code != 0 {
		t.Fatalf("exit %d %s", code, o.stdout.String())
	}
	status, items := o.report(t)
	if status != checkOK {
		t.Fatalf("status %s: %v", status, items)
	}
	for _, name := range []string{"idevstd", "git", "config", "python", "global_dir", "runtime", "pack:demo", "workspace"} {
		if items[name].Status != checkOK {
			t.Errorf("%s: %+v", name, items[name])
		}
	}
}

func TestCheckReportsMissingRuntimeAndLegacyConfigWarnings(t *testing.T) {
	o := newOrch(t)
	os.Remove(route.ResolverPath(o.pluginRoot()))
	cfg := filepath.Join(o.home, route.HomeDirName, route.ConfigFileName)
	os.MkdirAll(filepath.Dir(cfg), 0o755)
	os.WriteFile(cfg, []byte(`{"releases_root":"/old","default_release":"stable"}`), 0o644)
	baseGetenv := o.app.Getenv
	o.app.Getenv = func(k string) string {
		if k == route.ReleasesRootEnv {
			return "/old/releases"
		}
		return baseGetenv(k)
	}
	if code := o.main("check"); code != route.ExitError {
		t.Fatalf("missing runtime must fail with exit 3, got %d %s", code, o.stdout.String())
	}
	_, items := o.report(t)
	if items["runtime"].Status != checkFail || items["runtime"].Fix != "idevstd setup" {
		t.Fatalf("runtime: %+v", items["runtime"])
	}
	if items["legacy_config_keys"].Status != checkWarn || !strings.Contains(items["legacy_config_keys"].Detail, "default_release") {
		t.Fatalf("legacy_config_keys: %+v", items["legacy_config_keys"])
	}
	if !strings.Contains(items["legacy_config_keys"].Fix, "idevstd config unset") {
		t.Fatalf("legacy_config_keys fix: %+v", items["legacy_config_keys"])
	}
	if items["legacy_env"].Status != checkWarn || !strings.Contains(items["legacy_env"].Detail, route.ReleasesRootEnv) {
		t.Fatalf("legacy_env: %+v", items["legacy_env"])
	}
}

func TestCheckFailsOnMissingGitOrOldPython(t *testing.T) {
	o := newOrch(t)
	o.makeHealthyRuntime()
	o.pythonVersion = "3.9.7"
	lookPath := o.app.LookPath
	o.app.LookPath = func(n string) (string, error) {
		if n == "git" {
			return "", errors.New("not found")
		}
		return lookPath(n)
	}
	if code := o.main("check"); code != route.ExitError {
		t.Fatalf("exit %d", code)
	}
	_, items := o.report(t)
	if items["git"].Status != checkFail || items["python"].Status != checkFail {
		t.Fatalf("expected git/python fail: %+v", items)
	}
}

func TestCheckWorkspaceRulePackInstalledAndMissing(t *testing.T) {
	o := newOrch(t)
	o.makeHealthyRuntime()
	ws := t.TempDir()
	manifest := filepath.Join(ws, route.ManifestName)
	os.WriteFile(manifest, []byte(`{"profiles":["ai-workspace"],"rule_pack":"demo"}`), 0o644)

	if code := o.main("check", "--workspace", ws); code != route.ExitError {
		t.Fatalf("missing pack must fail with exit 3, got %d %s", code, o.stdout.String())
	}
	_, items := o.report(t)
	if items["workspace"].Status != checkFail || items["workspace"].Fix != "idevstd pack update demo" {
		t.Fatalf("workspace missing pack: %+v", items["workspace"])
	}

	o.installPackDir("demo", "1.0.0")
	if code := o.main("check", "--workspace", ws); code != 0 {
		t.Fatalf("installed pack should pass, got %d %s", code, o.stdout.String())
	}
	_, items = o.report(t)
	if items["workspace"].Status != checkOK {
		t.Fatalf("workspace with pack: %+v", items["workspace"])
	}

	// Legacy object form {name, release, revision} resolves the same pack name.
	os.WriteFile(manifest, []byte(`{"profiles":["ai-workspace"],"rule_pack":{"name":"demo","release":"1.0.0","revision":"abc"}}`), 0o644)
	if code := o.main("check", "--workspace", ws); code != 0 {
		t.Fatalf("legacy object rule_pack should pass, got %d %s", code, o.stdout.String())
	}
	_, items = o.report(t)
	if items["workspace"].Status != checkOK {
		t.Fatalf("workspace with legacy rule_pack: %+v", items["workspace"])
	}
}

func TestCheckReportsSkillTargets(t *testing.T) {
	o := newOrch(t)
	o.makeHealthyRuntime()
	if code := o.main("skills", "sync"); code != 0 {
		t.Fatalf("skills sync: %d %s", code, o.stdout.String())
	}
	if code := o.main("check"); code != 0 {
		t.Fatalf("check: %d %s", code, o.stdout.String())
	}
	_, items := o.report(t)
	if item, ok := items["skill:agents"]; !ok || item.Status != checkOK {
		t.Fatalf("expected OK skill:agents, got %+v", items["skill:agents"])
	}
	// Drift a managed file: check warns with the sync fix command.
	drift := filepath.Join(o.home, ".agents", "skills", "inhere-load-standards", "SKILL.md")
	if err := os.WriteFile(drift, []byte("drifted"), 0o644); err != nil {
		t.Fatal(err)
	}
	if code := o.main("check"); code != 0 {
		t.Fatalf("drift should warn, not fail: %d %s", code, o.stdout.String())
	}
	_, items = o.report(t)
	if items["skill:agents"].Status != checkWarn || items["skill:agents"].Fix != "idevstd skills sync" {
		t.Fatalf("drift item: %+v", items["skill:agents"])
	}
}

func TestSetupOnAnEmptyHome(t *testing.T) {
	o := newOrch(t)
	_, url, _ := gitSource(t, "demo", "1.0.0")
	os.RemoveAll(o.runtimeRoot)
	if code := o.main("setup", "--pack", url, "--no-skills"); code != 0 {
		t.Fatalf("setup: %d %s %s", code, o.stdout.String(), o.stderr.String())
	}
	if _, err := os.Stat(route.ResolverPath(o.pluginRoot())); err != nil {
		t.Fatalf("runtime not installed: %v", err)
	}
	cfg, _ := route.LoadConfig(filepath.Join(o.home, route.HomeDirName, route.ConfigFileName))
	if cfg[route.PackSourceKey("demo")] != url {
		t.Fatalf("pack source not registered: %v", cfg)
	}
	if _, err := os.Stat(filepath.Join(o.packsRoot, "demo", "rule-pack.json")); err != nil {
		t.Fatalf("pack not installed: %v", err)
	}
	doc := o.json(t)
	if doc["skills"] != "SKIPPED" {
		t.Fatalf("expected skipped skills, got %v", doc["skills"])
	}
	if _, ok := doc["check"]; !ok {
		t.Fatalf("setup must report check: %v", doc)
	}
}

func TestSetupSyncsSkillsAndRunsCheck(t *testing.T) {
	o := newOrch(t)
	o.answer["clone"] = nil
	// Seed embedded stage with a full skill runtime through the fake clone.
	baseRun := o.app.Run
	o.app.Run = func(name string, args []string, env []string) (route.CommandResult, error) {
		if name == "git" && len(args) > 0 && args[0] == "clone" && strings.Contains(strings.Join(args, " "), "runtime.bundle") {
			repo := args[len(args)-1]
			writeSkillFixtureRuntime(t, route.PluginRoot(repo), "2.0.0")
			os.MkdirAll(filepath.Dir(route.ResolverPath(route.PluginRoot(repo))), 0o755)
			os.WriteFile(route.ResolverPath(route.PluginRoot(repo)), []byte("#"), 0o644)
			return route.CommandResult{}, nil
		}
		return baseRun(name, args, env)
	}
	os.RemoveAll(o.runtimeRoot)
	if code := o.main("setup", "--agent", "agents"); code != 0 {
		t.Fatalf("setup: %d %s %s", code, o.stdout.String(), o.stderr.String())
	}
	doc := o.json(t)
	if _, ok := doc["skills"].(map[string]any); !ok {
		t.Fatalf("setup should report skills sync: %v", doc["skills"])
	}
	skillFile := filepath.Join(o.home, ".agents", "skills", "inhere-load-standards", "SKILL.md")
	if _, err := os.Stat(skillFile); err != nil {
		t.Fatalf("skill not synced: %v", err)
	}
	if _, err := os.Stat(filepath.Join(o.home, ".agents", "skills", "inhere-load-standards", "scripts")); !os.IsNotExist(err) {
		t.Fatalf("scripts/ must not be copied to Agent skills")
	}
}
