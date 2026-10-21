package cli

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

// ---- E5 A2: automatic registration ------------------------------------------

func (o *orch) registryFile() string { return filepath.Join(o.home, ".idevstd", "workspaces.json") }

// registered lists the paths in the registry file; no file means none.
func (o *orch) registered() []string {
	o.t.Helper()
	raw, err := os.ReadFile(o.registryFile())
	if os.IsNotExist(err) {
		return nil
	}
	if err != nil {
		o.t.Fatal(err)
	}
	var tab struct {
		Workspaces []struct {
			Path string `json:"path"`
		} `json:"workspaces"`
	}
	if err := json.Unmarshal(raw, &tab); err != nil {
		o.t.Fatalf("%v: %s", err, raw)
	}
	var paths []string
	for _, w := range tab.Workspaces {
		paths = append(paths, w.Path)
	}
	return paths
}

func (o *orch) wantRegistered(ws string) {
	o.t.Helper()
	got := o.registered()
	if len(got) != 1 || got[0] != filepath.ToSlash(ws) && got[0] != ws {
		o.t.Fatalf("registered %v, want [%s]", got, ws)
	}
}

func TestEveryWriteCommandRegistersTheWorkspaceOnApply(t *testing.T) {
	t.Run("init", func(t *testing.T) {
		o := newOrch(t)
		o.install("1.1.0", "pin", "init-rule-pack")
		ws := t.TempDir()
		if code := o.main("init", "--profile", "ai-workspace", "--workspace", ws, "--yes"); code != 0 {
			t.Fatalf("%d %s %s", code, o.stdout.String(), o.stderr.String())
		}
		o.wantRegistered(ws)
	})
	t.Run("pack use", func(t *testing.T) {
		o := newOrch(t)
		o.install("1.1.0", "pin", "pack-diff")
		o.installPackDir("demo", "1.0.0")
		ws := o.bind("1.1.0", "")
		if code := o.main("pack", "use", "demo:backend", "--workspace", ws, "--yes"); code != 0 {
			t.Fatalf("%d %s %s", code, o.stdout.String(), o.stderr.String())
		}
		o.wantRegistered(ws)
	})
	t.Run("pack update", func(t *testing.T) {
		o := newOrch(t)
		_, url, commits := gitSource(t, "demo", "1.0.0", "1.1.0")
		o.addPackSource("demo", url)
		o.install("1.1.0", "pin", "pack-diff")
		o.installPackDir("demo", "1.0.0")
		ws := o.bind("1.1.0", `,"rule_pack":{"name":"demo","release":"1.0.0","revision":"`+commits["1.0.0"]+`"}`)
		if code := o.main("pack", "update", "--workspace", ws, "--yes"); code != 0 {
			t.Fatalf("%d %s %s", code, o.stdout.String(), o.stderr.String())
		}
		o.wantRegistered(ws)
	})
	t.Run("upgrade", func(t *testing.T) {
		o := newOrch(t)
		o.install("1.1.0", "pin")
		ws := o.bind("1.0.0", "")
		if code := o.main("upgrade", "--workspace", ws, "--yes"); code != 0 {
			t.Fatalf("%d %s %s", code, o.stdout.String(), o.stderr.String())
		}
		o.wantRegistered(ws)
	})
	t.Run("sync", func(t *testing.T) {
		o := newOrch(t)
		o.install("1.1.0")
		ws := o.bind("1.1.0", pinExtra(installRevision, "", "", ""))
		if code := o.main("sync", "--workspace", ws); code != 0 {
			t.Fatalf("%d %s %s", code, o.stdout.String(), o.stderr.String())
		}
		o.wantRegistered(ws)
	})
}

func TestPreviewAndFailureDoNotRegister(t *testing.T) {
	o := newOrch(t)
	o.install("1.1.0", "pin", "init-rule-pack")
	ws := t.TempDir()
	// no --yes and no terminal: preview only
	if code := o.main("init", "--profile", "ai-workspace", "--workspace", ws); code != 0 {
		t.Fatalf("%d %s", code, o.stdout.String())
	}
	if got := o.registered(); got != nil {
		t.Fatalf("preview registered %v", got)
	}
	// the apply step fails
	o.answer["init"] = func(args []string) (string, int) {
		if contains(args, "--apply") {
			return `{"code":"INIT_FAILED","message":"boom"}`, 1
		}
		return mustJSON(map[string]any{"command": "init", "status": "PREVIEW", "workspace_root": ws,
			"standards_revision": previewRevision, "profiles": []string{"ai-workspace"},
			"changed_paths": []string{"standards.json"}}), 0
	}
	if code := o.main("init", "--profile", "ai-workspace", "--workspace", ws, "--yes"); code == 0 {
		t.Fatalf("the failing apply must fail: %s", o.stdout.String())
	}
	if got := o.registered(); got != nil {
		t.Fatalf("a failed apply registered %v", got)
	}
	// sync of an unbound directory fails before anything is written
	if code := o.main("sync", "--workspace", t.TempDir()); code == 0 {
		t.Fatal("sync of an unbound directory must fail")
	}
	if got := o.registered(); got != nil {
		t.Fatalf("a failed sync registered %v", got)
	}
}

func TestACorruptRegistryOnlyWarns(t *testing.T) {
	o := newOrch(t)
	o.install("1.1.0")
	ws := o.bind("1.1.0", pinExtra(installRevision, "", "", ""))
	os.MkdirAll(filepath.Dir(o.registryFile()), 0o755)
	os.WriteFile(o.registryFile(), []byte("{broken"), 0o644)
	if code := o.main("sync", "--workspace", ws); code != 0 {
		t.Fatalf("a corrupt registry must not fail sync: %d %s", code, o.stdout.String())
	}
	if o.json(t)["status"] != "UP_TO_DATE" {
		t.Fatalf("stdout still carries the result: %s", o.stdout.String())
	}
	if !strings.Contains(o.stderr.String(), "warning: could not register the workspace") ||
		!strings.Contains(o.stderr.String(), "IDEV_STD_WORKSPACES_INVALID") {
		t.Fatalf("stderr %q", o.stderr.String())
	}
	if raw, _ := os.ReadFile(o.registryFile()); string(raw) != "{broken" {
		t.Fatalf("the corrupt file is left alone: %q", raw)
	}
}

func TestReadOnlyCommandsNeverCreateTheRegistry(t *testing.T) {
	o := newOrch(t)
	o.install("1.1.0")
	ws := o.bind("1.1.0", pinExtra(installRevision, "", "", ""))
	for _, cmd := range []string{"load", "resolve", "check", "which"} {
		o.main(cmd, "--workspace", ws)
		if _, err := os.Stat(o.registryFile()); !os.IsNotExist(err) {
			t.Fatalf("%s created workspaces.json (%v)", cmd, err)
		}
	}
}

func TestYesWithNothingToChangeStillRegisters(t *testing.T) {
	nothing := func(args []string) (string, int) {
		return mustJSON(map[string]any{"command": "pin", "status": "PREVIEW", "workspace_root": argAfter(args, "--workspace"),
			"expected_revision": pinRevision, "changed_paths": []string{},
			"before": map[string]any{"standards_release": "1.1.0"}, "after": map[string]any{"standards_release": "1.1.0"}}), 0
	}
	t.Run("upgrade", func(t *testing.T) {
		o := newOrch(t)
		o.install("1.1.0", "pin")
		o.answer["pin"] = nothing
		ws := o.bind("1.1.0", "")
		if code := o.main("upgrade", "--workspace", ws); code != 0 || o.registered() != nil {
			t.Fatalf("a preview-only run must not register: %d %v", code, o.registered())
		}
		if code := o.main("upgrade", "--workspace", ws, "--yes"); code != 0 {
			t.Fatalf("%d %s", code, o.stdout.String())
		}
		o.wantRegistered(ws)
	})
	t.Run("pack update", func(t *testing.T) {
		o := newOrch(t)
		_, url, commits := gitSource(t, "demo", "1.0.0")
		o.addPackSource("demo", url)
		o.install("1.1.0", "pin", "pack-diff")
		o.installPackDir("demo", "1.0.0")
		ws := o.bind("1.1.0", `,"rule_pack":{"name":"demo","release":"1.0.0","revision":"`+commits["1.0.0"]+`"}`)
		if code := o.main("pack", "update", "--workspace", ws); code != 0 || o.registered() != nil {
			t.Fatalf("%d %v", code, o.registered())
		}
		if code := o.main("pack", "update", "--workspace", ws, "--yes"); code != 0 || o.json(t)["status"] != "UP_TO_DATE" {
			t.Fatalf("%d %s", code, o.stdout.String())
		}
		o.wantRegistered(ws)
	})
	t.Run("init", func(t *testing.T) {
		o := newOrch(t)
		o.install("1.1.0", "pin", "init-rule-pack")
		o.answer["init"] = func(args []string) (string, int) {
			return mustJSON(map[string]any{"command": "init", "status": "PREVIEW", "workspace_root": argAfter(args, "--workspace"),
				"standards_revision": previewRevision, "profiles": []string{"ai-workspace"}, "changed_paths": []string{}}), 0
		}
		ws := t.TempDir()
		if code := o.main("init", "--profile", "ai-workspace", "--workspace", ws, "--yes"); code != 0 {
			t.Fatalf("%d %s", code, o.stdout.String())
		}
		o.wantRegistered(ws)
	})
}
