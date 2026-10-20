package cli

import (
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/inhere/idev-standards/internal/route"
)

// ---- C3: pack use / pack update / upgrade ---------------------------------

func TestPackUseMigratesAnOldPinThroughTheTargetRelease(t *testing.T) {
	o := newOrch(t)
	o.install("1.0.0")
	o.install("1.1.0", "pin", "pack-diff")
	o.installPackDir("demo", "1.0.0")
	ws := o.bind("1.0.0", "")
	if code := o.main("pack", "use", "demo:backend", "--workspace", ws, "--yes"); code != 0 {
		t.Fatalf("pack use: %d %s %s", code, o.stdout.String(), o.stderr.String())
	}
	preview, apply := o.resolvers[0].args, o.resolvers[1].args
	for _, want := range []string{"pin", "--workspace " + ws, "--release 1.1.0", "--rule-pack demo@1.0.0", "--profile demo:backend", "--consumer-mode"} {
		if !strings.Contains(strings.Join(preview, " "), want) {
			t.Fatalf("preview %v lacks %q", preview, want)
		}
	}
	if !contains(apply, "--apply") || argAfter(apply, "--expected-revision") != pinRevision {
		t.Fatalf("apply %v", apply)
	}
	if !strings.Contains(o.stderr.String(), "runtime:   1.0.0 -> 1.1.0") {
		t.Fatalf("summary %q", o.stderr.String())
	}
	if !strings.Contains(o.stderr.String(), "core will be upgraded from 1.0.0 to 1.1.0") {
		t.Fatalf("the core move is stated: %q", o.stderr.String())
	}
}

func TestPackUseKeepsAPinnedCoreThatCanPin(t *testing.T) {
	o := newOrch(t)
	o.install("1.1.0", "pin", "pack-diff")
	o.install("1.2.0", "pin", "pack-diff")
	o.installPackDir("demo", "1.0.0")
	ws := o.bind("1.1.0", "")
	if code := o.main("pack", "use", "demo:backend", "--workspace", ws, "--yes"); code != 0 {
		t.Fatalf("pack use: %d %s %s", code, o.stdout.String(), o.stderr.String())
	}
	if got := argAfter(o.resolvers[0].args, "--release"); got != "1.1.0" {
		t.Fatalf("the pinned core runs the change, got %s", got)
	}
	if strings.Contains(o.stderr.String(), "will be upgraded") || len(o.promotions) != 0 {
		t.Fatalf("no core upgrade: %q %v", o.stderr.String(), o.promotions)
	}
}

func TestPackUseFromAPinWithoutCapabilityInstallsTheEmbeddedCore(t *testing.T) {
	o := newOrch(t)
	o.install("1.0.0")
	o.locators["1.1.0"] = []string{"pin"}
	o.installPackDir("demo", "1.0.0")
	ws := o.bind("1.0.0", "")
	if code := o.main("pack", "use", "demo:backend", "--workspace", ws, "--yes"); code != 0 {
		t.Fatalf("pack use: %d %s %s", code, o.stdout.String(), o.stderr.String())
	}
	if len(o.promotions) != 2 || argAfter(o.promotions[0].args, "--release") != "1.1.0" {
		t.Fatalf("embedded core installed offline: %v", o.promotions)
	}
	if !strings.Contains(o.stderr.String(), "core will be upgraded from 1.0.0 to 1.1.0") {
		t.Fatalf("summary %q", o.stderr.String())
	}
}

func TestPackUseFailures(t *testing.T) {
	o := newOrch(t)
	o.install("1.1.0", "pin")
	if code := o.main("pack", "use", "demo:backend", "--workspace", t.TempDir()); code != route.ExitError {
		t.Fatalf("exit %d", code)
	}
	if c, next := o.errorJSON(t); c != string(route.CodeManifestNotFound) || !strings.HasPrefix(next, "idevstd init --profile demo:backend") {
		t.Fatalf("unbound: %s %s", c, next)
	}
	ws := o.bind("1.1.0", "")
	for _, args := range [][]string{{"pack", "use"}, {"pack", "use", "backend"}, {"pack", "use", "a:x", "b:y"}} {
		if code := o.main(append(args, "--workspace", ws)...); code != 2 {
			t.Fatalf("%v: %d", args, code)
		}
	}
}

func TestPackUseWithoutTerminalOnlyPreviews(t *testing.T) {
	o := newOrch(t)
	o.install("1.1.0", "pin")
	o.installPackDir("demo", "1.0.0")
	ws := o.bind("1.1.0", "")
	if code := o.main("pack", "use", "demo:backend", "--workspace", ws); code != 0 || len(o.resolvers) != 1 {
		t.Fatalf("exit %d, %d calls", code, len(o.resolvers))
	}
	next, _ := o.json(t)["next"].(string)
	if next != "idevstd pack use demo:backend --workspace "+ws+" --yes" {
		t.Fatalf("next %q", next)
	}
}

func TestPackUpdateInstallsDiffsAndPins(t *testing.T) {
	o := newOrch(t)
	_, url, commits := gitSource(t, "demo", "1.0.0", "1.1.0")
	o.addPackSource("demo", url)
	o.install("1.1.0", "pin", "pack-diff")
	o.install("1.2.0", "pin", "pack-diff")
	o.installPackDir("demo", "1.0.0")
	ws := o.bind("1.1.0", `,"rule_pack":{"name":"demo","release":"1.0.0","revision":"`+commits["1.0.0"]+`"}`)
	if code := o.main("pack", "update", "--workspace", ws, "--yes"); code != 0 {
		t.Fatalf("pack update: %d %s %s", code, o.stdout.String(), o.stderr.String())
	}
	if len(o.promotions) != 2 || argAfter(o.promotions[0].args, "--release") != "1.1.0" {
		t.Fatalf("the new pack version is installed: %v", o.promotions)
	}
	diff, pin := o.resolvers[0].args, o.resolvers[1].args
	if diff[0] != "pack-diff" || argAfter(diff, "--from") != filepath.Join(o.root, "packs", "demo", "1.0.0") || argAfter(diff, "--to") != filepath.Join(o.root, "packs", "demo", "1.1.0") {
		t.Fatalf("pack-diff %v", diff)
	}
	if pin[0] != "pin" || argAfter(pin, "--rule-pack") != "demo@1.1.0" || contains(pin, "--profile") || argAfter(pin, "--release") != "1.1.0" {
		t.Fatalf("pin %v", pin)
	}
	if !strings.Contains(o.stderr.String(), "added (1): SR9103") || !strings.Contains(o.stderr.String(), "changed (1): SR9102") {
		t.Fatalf("diff summary %q", o.stderr.String())
	}
}

func TestPackUpdateReportsUpToDate(t *testing.T) {
	o := newOrch(t)
	_, url, commits := gitSource(t, "demo", "1.0.0")
	o.addPackSource("demo", url)
	o.install("1.1.0", "pin", "pack-diff")
	o.installPackDir("demo", "1.0.0")
	ws := o.bind("1.1.0", `,"rule_pack":{"name":"demo","release":"1.0.0","revision":"`+commits["1.0.0"]+`"}`)
	if code := o.main("pack", "update", "--workspace", ws); code != 0 {
		t.Fatalf("exit %d %s", code, o.stdout.String())
	}
	if doc := o.json(t); doc["status"] != "UP_TO_DATE" || doc["pinned"] != "1.0.0" || len(o.resolvers) != 0 {
		t.Fatalf("newest tag already pinned: %v", doc)
	}
	// A newer tag with identical rules is also reported as up to date.
	_, url2, _ := gitSource(t, "demo", "1.0.0", "1.0.1")
	o.addPackSource("demo", url2)
	os.RemoveAll(filepath.Join(o.home, ".idevstd", "cache"))
	o.answer["pack-diff"] = func([]string) (string, int) {
		return `{"command":"pack-diff","added":[],"removed":[],"changed":[],"profiles_changed":[]}`, 0
	}
	if code := o.main("pack", "update", "--workspace", ws); code != 0 {
		t.Fatalf("exit %d %s", code, o.stdout.String())
	}
	if doc := o.json(t); doc["status"] != "UP_TO_DATE" || doc["installed"] != "1.0.1" || doc["note"] != "no rule differences" {
		t.Fatalf("no differences: %v", doc)
	}
	for _, r := range o.resolvers {
		if r.args[0] == "pin" {
			t.Fatalf("an up-to-date pack is not pinned: %v", r.args)
		}
	}
}

func TestPackUpdateNeedsAPinnedPack(t *testing.T) {
	o := newOrch(t)
	ws := o.bind("1.1.0", "")
	if code := o.main("pack", "update", "--workspace", ws); code != route.ExitError {
		t.Fatalf("exit %d", code)
	}
	if c, next := o.errorJSON(t); c != string(route.CodePackNotPinned) || !strings.HasPrefix(next, "idevstd pack use") {
		t.Fatalf("%s %s", c, next)
	}
	if code := o.main("pack", "update", "--to", "not-semver", "--workspace", ws); code != 2 {
		t.Fatalf("usage: %d", code)
	}
}

func TestUpgradeEmbeddedInstallThenPin(t *testing.T) {
	o := newOrch(t)
	o.install("1.0.0")
	ws := o.bind("1.0.0", "")
	o.locators["1.1.0"] = []string{"pin"}
	if code := o.main("upgrade", "--workspace", ws, "--yes"); code != 0 {
		t.Fatalf("upgrade: %d %s %s", code, o.stdout.String(), o.stderr.String())
	}
	if len(o.promotions) != 2 || argAfter(o.promotions[0].args, "--release") != "1.1.0" {
		t.Fatalf("the embedded runtime is installed offline first: %v", o.promotions)
	}
	pin := o.resolvers[len(o.resolvers)-1].args
	if pin[0] != "pin" || argAfter(pin, "--release") != "1.1.0" || argAfter(pin, "--expected-revision") != pinRevision || contains(pin, "--rule-pack") {
		t.Fatalf("pin %v", pin)
	}
}

func TestUpgradeToAnInstalledReleaseAndItsCapabilityGate(t *testing.T) {
	o := newOrch(t)
	o.install("1.0.0")
	o.install("1.1.0", "pin")
	o.install("1.2.0", "init-rule-pack")
	ws := o.bind("1.0.0", "")
	if code := o.main("upgrade", "--to", "1.1.0", "--workspace", ws); code != 0 {
		t.Fatalf("exit %d", code)
	}
	if doc := o.json(t); doc["next"] != "idevstd upgrade --to 1.1.0 --workspace "+ws+" --yes" || len(o.resolvers) != 1 {
		t.Fatalf("non-interactive upgrade is a preview: %v", doc)
	}
	if code := o.main("upgrade", "--to", "1.2.0", "--workspace", ws); code != route.ExitError {
		t.Fatalf("exit %d", code)
	}
	if c, next := o.errorJSON(t); c != string(route.CodeCoreCapability) || next != "idevstd upgrade" {
		t.Fatalf("capability: %s %s", c, next)
	}
	if code := o.main("upgrade", "--to", "1.0.0", "--workspace", ws); code != 2 && code != route.ExitError {
		t.Fatalf("a release whose Locator predates migration-target is refused: %d", code)
	}
	if !strings.Contains(o.stderr.String()+o.stdout.String(), "migration-target") {
		t.Fatalf("the Locator's refusal is shown: %q %q", o.stdout.String(), o.stderr.String())
	}
}

func TestUpgradeInstallsANonEmbeddedCoreFromCoreSource(t *testing.T) {
	o := newOrch(t)
	ws := o.bind("1.0.0", "")
	o.install("1.0.0")
	if code := o.main("upgrade", "--to", "1.2.0", "--workspace", ws); code != route.ExitError {
		t.Fatalf("exit %d", code)
	}
	if c, next := o.errorJSON(t); c != string(route.CodeCoreSourceMissing) || !strings.Contains(next, "core.source") {
		t.Fatalf("core source missing: %s %s", c, next)
	}
	_, url, commits := gitSource(t, "core", "1.2.0")
	cfg := filepath.Join(o.home, ".idevstd", "config.json")
	os.MkdirAll(filepath.Dir(cfg), 0o755)
	route.SaveConfig(cfg, map[string]string{route.CoreSourceKey: url})
	o.locators["1.2.0"] = []string{"pin"}
	if code := o.main("upgrade", "--to", "1.2.0", "--workspace", ws, "--yes"); code != 0 {
		t.Fatalf("upgrade: %d %s %s", code, o.stdout.String(), o.stderr.String())
	}
	if len(o.promotions) != 2 {
		t.Fatalf("core promotion preview+apply: %v", o.promotions)
	}
	preview := strings.Join(o.promotions[0].args, " ")
	if strings.Contains(preview, "--pack") || !strings.Contains(preview, "--release 1.2.0 --revision "+commits["1.2.0"]) {
		t.Fatalf("core preview %q", preview)
	}
	o.assertNoSourceProblems()
	if _, err := os.Stat(filepath.Join(o.home, ".idevstd", "cache", "core", "runtime.git")); err != nil {
		t.Fatalf("core mirror: %v", err)
	}
	if raw, _ := os.ReadFile(filepath.Join(o.root, "stable")); strings.TrimSpace(string(raw)) != "1.2.0" {
		t.Fatalf("a missing stable pointer is written, got %q", raw)
	}
}
