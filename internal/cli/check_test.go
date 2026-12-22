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

func TestCheckOnAHealthySingleRuntime(t *testing.T) {
	o := newOrch(t)
	_, url, _ := gitSource(t, "demo", "1.0.0")
	o.addPackSource("demo", url)
	if code := o.main("check"); code != 0 {
		t.Fatalf("exit %d %s", code, o.stdout.String())
	}
	status, items := o.report(t)
	if status != checkOK {
		t.Fatalf("status %s: %v", status, items)
	}
	for _, name := range []string{"idevstd", "git", "python", "global_dir", "runtime", "pack:demo"} {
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
	if code := o.main("check"); code != 0 {
		t.Fatalf("warnings keep exit 0, got %d %s", code, o.stdout.String())
	}
	_, items := o.report(t)
	if items["runtime"].Status != checkWarn || items["runtime"].Fix != "idevstd setup" {
		t.Fatalf("runtime: %+v", items["runtime"])
	}
	if items["legacy_config_keys"].Status != checkWarn || !strings.Contains(items["legacy_config_keys"].Detail, "default_release") {
		t.Fatalf("legacy_config_keys: %+v", items["legacy_config_keys"])
	}
}

func TestCheckFailsOnMissingGitOrOldPython(t *testing.T) {
	o := newOrch(t)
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
}
