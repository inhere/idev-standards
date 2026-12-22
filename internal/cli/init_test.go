package cli

import (
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/inhere/idev-standards/internal/route"
)

func TestInitCallsSingleRuntimeAndAppliesWithExpectedRevision(t *testing.T) {
	o := newOrch(t)
	ws := t.TempDir()
	if code := o.main("init", "--profile", "ai-workspace", "--workspace", ws, "--yes"); code != 0 {
		t.Fatalf("init: %d %s %s", code, o.stdout.String(), o.stderr.String())
	}
	if len(o.resolvers) != 2 {
		t.Fatalf("expected preview and apply calls, got %v", o.resolvers)
	}
	preview, apply := o.resolvers[0].args, o.resolvers[1].args
	for _, want := range []string{"init", "--workspace " + ws, "--standards-root " + o.pluginRoot(), "--consumer-mode", "--profile ai-workspace"} {
		if !strings.Contains(strings.Join(preview, " "), want) {
			t.Fatalf("preview %v lacks %q", preview, want)
		}
	}
	if contains(preview, "--apply") {
		t.Fatalf("first call must be a preview: %v", preview)
	}
	if !contains(apply, "--apply") || argAfter(apply, "--expected-revision") != previewRevision {
		t.Fatalf("apply args unexpected: %v", apply)
	}
	if o.json(t)["status"] != "APPLIED" {
		t.Fatalf("stdout %s", o.stdout.String())
	}
	for _, line := range []string{"workspace: " + ws, "runtime:   " + o.runtimeRoot, "files:     create standards.json"} {
		if !strings.Contains(o.stderr.String(), line) {
			t.Fatalf("summary lacks %q: %s", line, o.stderr.String())
		}
	}
}

func TestInitInstallsEmbeddedRuntimeOfflineWhenMissing(t *testing.T) {
	o := newOrch(t)
	os.Remove(route.ResolverPath(o.pluginRoot()))
	if code := o.main("init", "--profile", "ai-workspace", "--workspace", t.TempDir(), "--yes"); code != 0 {
		t.Fatalf("init: %d %s %s", code, o.stdout.String(), o.stderr.String())
	}
	if _, err := os.Stat(route.ResolverPath(o.pluginRoot())); err != nil {
		t.Fatalf("embedded runtime should have been installed: %v", err)
	}
	var initCalls, doctorCalls int
	for _, r := range o.resolvers {
		switch r.args[0] {
		case "init":
			initCalls++
		case "doctor":
			doctorCalls++
		}
	}
	if strings.Contains(o.stdout.String(), "ALREADY_INSTALLED") || doctorCalls != 1 || initCalls != 2 {
		t.Fatalf("embedded install should be quiet (1 doctor + 2 init); stdout=%q resolvers=%v", o.stdout.String(), o.resolvers)
	}
	for _, g := range o.gitCalls {
		if contains(g.args, "fetch") || contains(g.args, "ls-remote") {
			t.Fatalf("embedded install must be offline: %v", g.args)
		}
	}
}

func TestInitWithoutATerminalOrYesOnlyPrintsPreview(t *testing.T) {
	o := newOrch(t)
	if code := o.main("init", "--profile", "ai-workspace", "--workspace", t.TempDir()); code != 0 {
		t.Fatalf("exit %d %s", code, o.stdout.String())
	}
	doc := o.json(t)
	if doc["status"] != "PREVIEW" || len(o.resolvers) != 1 {
		t.Fatalf("expected preview only: %v (%d resolver calls)", doc, len(o.resolvers))
	}
	if !strings.HasPrefix(doc["next"].(string), "idevstd init --profile ai-workspace --workspace ") || !strings.HasSuffix(doc["next"].(string), " --yes") {
		t.Fatalf("unexpected next: %v", doc["next"])
	}
}

func TestInitAsksForConfirmationOnATerminal(t *testing.T) {
	for answer, applied := range map[string]bool{"y\n": true, "yes\n": true, "n\n": false, "\n": false} {
		o := newOrch(t)
		o.app.Stdin = strings.NewReader(answer)
		o.app.IsTerminal = func() bool { return true }
		if code := o.main("init", "--profile", "ai-workspace", "--workspace", t.TempDir()); code != 0 {
			t.Fatalf("exit %d", code)
		}
		if got := len(o.resolvers) == 2; got != applied {
			t.Fatalf("answer %q: applied=%v want %v", answer, got, applied)
		}
		if !strings.Contains(o.stderr.String(), "Apply these changes? [y/N]") {
			t.Fatalf("missing prompt: %q", o.stderr.String())
		}
		if !applied && o.json(t)["next"] == nil {
			t.Fatalf("declined preview must carry next: %s", o.stdout.String())
		}
	}
}

func TestInitNothingToChangeNeedsNoConfirmation(t *testing.T) {
	o := newOrch(t)
	o.answer["init"] = func([]string) (string, int) {
		return `{"status":"UNCHANGED","standards_revision":"` + previewRevision + `","changed_paths":[],"actions":[]}`, 0
	}
	if code := o.main("init", "--profile", "ai-workspace", "--workspace", t.TempDir()); code != 0 || len(o.resolvers) != 1 {
		t.Fatalf("exit %d, %d resolver calls", code, len(o.resolvers))
	}
	if o.json(t)["next"] != nil {
		t.Fatalf("unchanged must not emit next: %s", o.stdout.String())
	}
}

func TestInitInstallsMissingPackAndPassesPackName(t *testing.T) {
	o := newOrch(t)
	_, url, _ := gitSource(t, "demo", "1.0.0", "1.1.0")
	o.addPackSource("demo", url)
	if code := o.main("init", "--profile", "demo:backend", "--workspace", t.TempDir(), "--yes"); code != 0 {
		t.Fatalf("init: %d %s %s", code, o.stdout.String(), o.stderr.String())
	}
	if _, err := os.Stat(filepath.Join(o.packsRoot, "demo", "rule-pack.json")); err != nil {
		t.Fatalf("missing pack should have been installed: %v", err)
	}
	// Find init resolver call (validate --rule-pack ran before init)
	var initCall *call
	for i := range o.resolvers {
		if o.resolvers[i].args[0] == "init" {
			initCall = &o.resolvers[i]
			break
		}
	}
	if initCall == nil || argAfter(initCall.args, "--rule-pack") != "demo" {
		t.Fatalf("expected --rule-pack demo (no version), got %v", o.resolvers)
	}

	// Missing source gives actionable recovery
	if code := o.main("init", "--profile", "ghost:backend", "--workspace", t.TempDir(), "--yes"); code != route.ExitError {
		t.Fatalf("exit %d", code)
	}
	if c, next := o.errorJSON(t); c != string(route.CodePackSourceMissing) || !strings.HasPrefix(next, "idevstd pack add") {
		t.Fatalf("%s %s", c, next)
	}
}

func TestInitConflictPointsToPackUseAndUsageErrors(t *testing.T) {
	o := newOrch(t)
	o.installPackDir("demo", "1.0.0")
	o.answer["init"] = func([]string) (string, int) {
		return `{"code":"INIT_TARGET_CONFLICT","message":"existing standards.json differs"}`, 2
	}
	if code := o.main("init", "--profile", "demo:backend", "--profile", "go-tools", "--workspace", t.TempDir(), "--yes"); code != route.ExitError {
		t.Fatalf("exit %d", code)
	}
	if c, next := o.errorJSON(t); c != "INIT_TARGET_CONFLICT" || next != "idevstd pack use demo:backend" {
		t.Fatalf("%s %s", c, next)
	}

	for _, args := range [][]string{{"init"}, {"init", "--profile", "x", "--bogus"}, {"init", "extra", "--profile", "x"}} {
		if code := o.main(args...); code != 2 || !strings.Contains(o.stderr.String(), "usage:") {
			t.Fatalf("%v: %d", args, code)
		}
	}
	if code := o.main("init", "--profile", "x", "--workspace", filepath.Join(t.TempDir(), "absent")); code != route.ExitError {
		t.Fatalf("missing workspace: %d", code)
	}
}

func TestInitFailsWithoutRuntimeOrEmbeddedBundle(t *testing.T) {
	o := newOrch(t)
	os.Remove(route.ResolverPath(o.pluginRoot()))
	o.app.Embedded = nil
	if code := o.main("init", "--profile", "ai-workspace", "--workspace", t.TempDir(), "--yes"); code != route.ExitError {
		t.Fatalf("exit %d", code)
	}
	if c, next := o.errorJSON(t); c != string(route.CodeRuntimeMissing) || next != "idevstd setup" {
		t.Fatalf("%s %s", c, next)
	}
}
