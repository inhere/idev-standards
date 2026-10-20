package cli

import (
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/inhere/idev-standards/internal/route"
)

// ---- C2: init ---------------------------------------------------------------

func TestInitUsesTheHighestCapableReleaseAndAppliesWithPreviewValues(t *testing.T) {
	o := newOrch(t)
	o.install("1.0.0") // old Locator: no migration-target
	o.install("1.1.0", "pin", "init-rule-pack")
	os.WriteFile(filepath.Join(o.root, "stable"), []byte("1.0.0\n"), 0o644)
	ws := t.TempDir()
	if code := o.main("init", "--profile", "ai-workspace", "--workspace", ws, "--yes"); code != 0 {
		t.Fatalf("init: %d %s %s", code, o.stdout.String(), o.stderr.String())
	}
	if len(o.resolvers) != 2 {
		t.Fatalf("preview and apply: %v", o.resolvers)
	}
	preview, apply := o.resolvers[0].args, o.resolvers[1].args
	for _, want := range []string{"init", "--workspace " + ws, "--release 1.1.0", "--releases-root " + o.root, "--migration-target", "--consumer-mode", "--profile ai-workspace"} {
		if !strings.Contains(strings.Join(preview, " "), want) {
			t.Fatalf("preview %v lacks %q", preview, want)
		}
	}
	if contains(preview, "--apply") {
		t.Fatalf("the first call is a preview: %v", preview)
	}
	if !contains(apply, "--apply") || argAfter(apply, "--expected-revision") != previewRevision || !contains(apply, "--pin-current-revision") {
		t.Fatalf("apply %v", apply)
	}
	if o.json(t)["status"] != "APPLIED" {
		t.Fatalf("stdout %s", o.stdout.String())
	}
	for _, line := range []string{"workspace: " + ws, "runtime:   1.1.0", "files:     create standards.json"} {
		if !strings.Contains(o.stderr.String(), line) {
			t.Fatalf("summary lacks %q: %s", line, o.stderr.String())
		}
	}
	if len(o.promotions) != 0 {
		t.Fatalf("an installed capable release needs no install: %v", o.promotions)
	}
	if raw, _ := os.ReadFile(filepath.Join(o.root, "stable")); strings.TrimSpace(string(raw)) != "1.0.0" {
		t.Fatalf("an existing stable pointer must not change, got %q", raw)
	}
}

func TestInitInstallsTheEmbeddedRuntimeOfflineWhenNoReleaseCanInit(t *testing.T) {
	o := newOrch(t)
	o.install("1.0.0")
	os.WriteFile(filepath.Join(o.root, "stable"), []byte("1.0.0\n"), 0o644)
	o.locators["1.1.0"] = []string{"pin", "init-rule-pack"} // present once installed
	if code := o.main("init", "--profile", "ai-workspace", "--workspace", t.TempDir(), "--yes"); code != 0 {
		t.Fatalf("init: %d %s %s", code, o.stdout.String(), o.stderr.String())
	}
	if len(o.promotions) != 2 || argAfter(o.promotions[0].args, "--release") != "1.1.0" || contains(o.promotions[0].args, "--pack") {
		t.Fatalf("the embedded runtime is promoted: %v", o.promotions)
	}
	if _, err := os.Stat(filepath.Join(o.root, "1.1.0")); err != nil {
		t.Fatal("embedded release not installed")
	}
	if raw, _ := os.ReadFile(filepath.Join(o.root, "stable")); strings.TrimSpace(string(raw)) != "1.0.0" {
		t.Fatalf("stable must stay 1.0.0, got %q", raw)
	}
	if strings.Contains(o.stdout.String(), "ALREADY_INSTALLED") || len(o.resolvers) != 2 {
		t.Fatalf("the embedded install is silent; only init prints: %q", o.stdout.String())
	}
	if o.json(t)["status"] != "APPLIED" {
		t.Fatalf("stdout %s", o.stdout.String())
	}
	for _, g := range o.gitCalls {
		if contains(g.args, "fetch") || contains(g.args, "ls-remote") {
			t.Fatalf("the embedded install is offline: %v", g.args)
		}
	}
}

func TestInitWithoutATerminalOrYesOnlyPrintsThePreview(t *testing.T) {
	o := newOrch(t)
	o.install("1.1.0", "pin", "init-rule-pack")
	if code := o.main("init", "--profile", "ai-workspace", "--workspace", t.TempDir()); code != 0 {
		t.Fatalf("exit %d", code)
	}
	doc := o.json(t)
	if doc["status"] != "PREVIEW" || len(o.resolvers) != 1 {
		t.Fatalf("only a preview: %v (%d resolver calls)", doc, len(o.resolvers))
	}
	if !strings.HasPrefix(doc["next"].(string), "idevstd init --profile ai-workspace --workspace ") || !strings.HasSuffix(doc["next"].(string), " --yes") {
		t.Fatalf("next %v", doc["next"])
	}
}

func TestInitAsksForConfirmationOnATerminal(t *testing.T) {
	for answer, applied := range map[string]bool{"y\n": true, "yes\n": true, "n\n": false, "\n": false} {
		o := newOrch(t)
		o.install("1.1.0", "pin", "init-rule-pack")
		o.app.Stdin = strings.NewReader(answer)
		o.app.IsTerminal = func() bool { return true }
		if code := o.main("init", "--profile", "ai-workspace", "--workspace", t.TempDir()); code != 0 {
			t.Fatalf("exit %d", code)
		}
		if got := len(o.resolvers) == 2; got != applied {
			t.Fatalf("answer %q: applied=%v want %v", answer, got, applied)
		}
		if !strings.Contains(o.stderr.String(), "Apply these changes? [y/N]") {
			t.Fatalf("no prompt: %q", o.stderr.String())
		}
		if !applied && o.json(t)["next"] == nil {
			t.Fatalf("a declined preview still names the command: %s", o.stdout.String())
		}
	}
}

func TestInitNothingToChangeNeedsNoConfirmation(t *testing.T) {
	o := newOrch(t)
	o.install("1.1.0", "pin", "init-rule-pack")
	o.answer["init"] = func([]string) (string, int) {
		return `{"status":"UNCHANGED","standards_revision":"` + previewRevision + `","changed_paths":[],"actions":[]}`, 0
	}
	if code := o.main("init", "--profile", "ai-workspace", "--workspace", t.TempDir()); code != 0 || len(o.resolvers) != 1 {
		t.Fatalf("exit %d, %d resolver calls", code, len(o.resolvers))
	}
	if o.json(t)["next"] != nil {
		t.Fatalf("nothing to apply, so no next: %s", o.stdout.String())
	}
}

func TestInitInstallsAMissingPackBeforeInit(t *testing.T) {
	o := newOrch(t)
	_, url, _ := gitSource(t, "demo", "1.0.0", "1.1.0")
	o.addPackSource("demo", url)
	o.install("1.1.0", "pin", "init-rule-pack")
	if code := o.main("init", "--profile", "demo:backend", "--workspace", t.TempDir(), "--yes"); code != 0 {
		t.Fatalf("init: %d %s %s", code, o.stdout.String(), o.stderr.String())
	}
	if len(o.promotions) != 2 || !contains(o.promotions[0].args, "--pack") || argAfter(o.promotions[0].args, "--release") != "1.1.0" {
		t.Fatalf("the latest pack is installed first: %v", o.promotions)
	}
	if argAfter(o.resolvers[0].args, "--rule-pack") != "demo@1.1.0" {
		t.Fatalf("init pins the installed pack: %v", o.resolvers[0].args)
	}
	// An installed pack is used as it is (no network, no promotion).
	o.promotions, o.resolvers = nil, nil
	if code := o.main("init", "--profile", "demo:backend", "--workspace", t.TempDir(), "--yes"); code != 0 || len(o.promotions) != 0 {
		t.Fatalf("installed pack: %d %v", code, o.promotions)
	}
	// A pack with no registered source names the recovery.
	if code := o.main("init", "--profile", "ghost:backend", "--workspace", t.TempDir(), "--yes"); code != route.ExitError {
		t.Fatalf("exit %d", code)
	}
	if c, next := o.errorJSON(t); c != string(route.CodePackSourceMissing) || !strings.HasPrefix(next, "idevstd pack add") {
		t.Fatalf("%s %s", c, next)
	}
}

func TestInitOnABoundWorkspacePointsToPackUse(t *testing.T) {
	o := newOrch(t)
	o.install("1.1.0", "pin", "init-rule-pack")
	o.installPackDir("demo", "1.0.0")
	o.answer["init"] = func([]string) (string, int) {
		return `{"code":"INIT_TARGET_CONFLICT","message":"existing standards.json differs from requested initialization"}`, 2
	}
	if code := o.main("init", "--profile", "demo:backend", "--profile", "go-tools", "--workspace", t.TempDir(), "--yes"); code != route.ExitError {
		t.Fatalf("exit %d", code)
	}
	if c, next := o.errorJSON(t); c != "INIT_TARGET_CONFLICT" || next != "idevstd pack use demo:backend" {
		t.Fatalf("%s %s", c, next)
	}
}

func TestInitOtherFailuresPassThroughAndUsageErrors(t *testing.T) {
	o := newOrch(t)
	o.install("1.1.0", "pin", "init-rule-pack")
	o.answer["init"] = func([]string) (string, int) { return `{"code":"STANDARDS_DIRTY","message":"dirty"}`, 2 }
	if code := o.main("init", "--profile", "ai-workspace", "--workspace", t.TempDir(), "--yes"); code != 2 || !strings.Contains(o.stdout.String(), "STANDARDS_DIRTY") {
		t.Fatalf("pass through: %d %q", code, o.stdout.String())
	}
	for _, args := range [][]string{{"init"}, {"init", "--profile", "x", "--bogus"}, {"init", "extra", "--profile", "x"}} {
		if code := o.main(args...); code != 2 || !strings.Contains(o.stderr.String(), "usage:") {
			t.Fatalf("%v: %d", args, code)
		}
	}
	if code := o.main("init", "--profile", "x", "--workspace", filepath.Join(t.TempDir(), "absent")); code != route.ExitError {
		t.Fatalf("a missing workspace: %d", code)
	}
}

func TestInitFailsWithoutAnyCapableRuntime(t *testing.T) {
	o := newOrch(t)
	o.install("1.0.0")
	o.app.Embedded = nil
	if code := o.main("init", "--profile", "ai-workspace", "--workspace", t.TempDir(), "--yes"); code != route.ExitError {
		t.Fatalf("exit %d", code)
	}
	if c, next := o.errorJSON(t); c != string(route.CodeInstallBundleUnavailable) || next == "" {
		t.Fatalf("%s %s", c, next)
	}
}
