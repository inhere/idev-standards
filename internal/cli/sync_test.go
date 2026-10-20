package cli

import (
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/inhere/idev-standards/internal/route"
)

// ---- C4: sync -----------------------------------------------------------------

func pinExtra(coreRevision, pack, packRelease, packRevision string) string {
	extra := `,"standards_revision":"` + coreRevision + `"`
	if pack != "" {
		extra += `,"rule_pack":{"name":"` + pack + `","release":"` + packRelease + `","revision":"` + packRevision + `"}`
	}
	return extra
}

func TestSyncInstallsAMissingCoreAndPack(t *testing.T) {
	o := newOrch(t)
	_, url, commits := gitSource(t, "demo", "1.0.0", "1.1.0")
	o.addPackSource("demo", url)
	ws := o.bind("1.1.0", pinExtra(installRevision, "demo", "1.0.0", commits["1.0.0"]))
	if code := o.main("sync", "--workspace", ws); code != 0 {
		t.Fatalf("sync: %d %s %s", code, o.stdout.String(), o.stderr.String())
	}
	doc := o.json(t)
	if doc["status"] != "SYNCED" {
		t.Fatalf("%v", doc)
	}
	if len(o.promotions) != 4 || argAfter(o.promotions[0].args, "--release") != "1.1.0" || argAfter(o.promotions[2].args, "--release") != "1.0.0" {
		t.Fatalf("core then pack promotion: %v", o.promotions)
	}
	if argAfter(o.promotions[2].args, "--revision") != commits["1.0.0"] {
		t.Fatalf("the pinned tag is installed, not the newest: %v", o.promotions[2].args)
	}
	if _, err := os.Stat(filepath.Join(o.root, "packs", "demo", "1.0.0")); err != nil {
		t.Fatal(err)
	}
	o.assertNoSourceProblems()
}

func TestSyncInstallsOnlyTheMissingPack(t *testing.T) {
	o := newOrch(t)
	_, url, commits := gitSource(t, "demo", "1.0.0")
	o.addPackSource("demo", url)
	o.install("1.1.0")
	ws := o.bind("1.1.0", pinExtra(installRevision, "demo", "1.0.0", commits["1.0.0"]))
	if code := o.main("sync", "--workspace", ws); code != 0 {
		t.Fatalf("sync: %d %s", code, o.stdout.String())
	}
	if len(o.promotions) != 2 || !contains(o.promotions[0].args, "--pack") {
		t.Fatalf("only the pack: %v", o.promotions)
	}
	if doc := o.json(t); doc["status"] != "SYNCED" || doc["core"].(map[string]any)["status"] != "PRESENT" {
		t.Fatalf("%v", doc)
	}
}

func TestSyncWithEverythingPresentDoesNothing(t *testing.T) {
	o := newOrch(t)
	o.install("1.1.0")
	o.installPackDir("demo", "1.0.0")
	ws := o.bind("1.1.0", pinExtra(installRevision, "demo", "1.0.0", commitA))
	if code := o.main("sync", "--workspace", ws); code != 0 {
		t.Fatalf("sync: %d %s", code, o.stdout.String())
	}
	if doc := o.json(t); doc["status"] != "UP_TO_DATE" || len(o.promotions) != 0 {
		t.Fatalf("%v %v", doc, o.promotions)
	}
}

const commitA = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"

func TestSyncRefusesAMovedTagAndLeavesNothingInstalled(t *testing.T) {
	o := newOrch(t)
	_, url, _ := gitSource(t, "demo", "1.0.0")
	o.addPackSource("demo", url)
	o.install("1.1.0")
	ws := o.bind("1.1.0", pinExtra(installRevision, "demo", "1.0.0", commitA))
	if code := o.main("sync", "--workspace", ws); code != route.ExitError {
		t.Fatalf("exit %d", code)
	}
	if c, next := o.errorJSON(t); c != string(route.CodeRevisionMismatch) || next != "idevstd pack update" {
		t.Fatalf("%s %s", c, next)
	}
	if len(o.promotions) != 0 {
		t.Fatalf("nothing is promoted: %v", o.promotions)
	}
}

func TestSyncReportsAPinnedTagThatNoLongerExists(t *testing.T) {
	o := newOrch(t)
	_, url, _ := gitSource(t, "demo", "1.0.0")
	o.addPackSource("demo", url)
	o.install("1.1.0")
	ws := o.bind("1.1.0", pinExtra(installRevision, "demo", "9.9.9", commitA))
	if code := o.main("sync", "--workspace", ws); code != route.ExitError {
		t.Fatalf("exit %d", code)
	}
	if c, next := o.errorJSON(t); c != string(route.CodePackTagMissing) || next != "idevstd pack update" {
		t.Fatalf("%s %s", c, next)
	}
}

func TestSyncCoreFailures(t *testing.T) {
	o := newOrch(t)
	ws := o.bind("1.1.0", pinExtra(commitA, "", "", ""))
	if code := o.main("sync", "--workspace", ws); code != route.ExitError {
		t.Fatalf("exit %d", code)
	}
	if c, next := o.errorJSON(t); c != string(route.CodeRevisionMismatch) || next != "idevstd upgrade" {
		t.Fatalf("embedded core with another revision: %s %s", c, next)
	}
	ws = o.bind("1.3.0", pinExtra(installRevision, "", "", ""))
	if code := o.main("sync", "--workspace", ws); code != route.ExitError {
		t.Fatalf("exit %d", code)
	}
	if c, next := o.errorJSON(t); c != string(route.CodeCoreSourceMissing) || !strings.Contains(next, "core.source") {
		t.Fatalf("%s %s", c, next)
	}
	ws = o.bind("1.1.0", pinExtra(installRevision, "demo", "1.0.0", commitA))
	o.install("1.1.0")
	if code := o.main("sync", "--workspace", ws); code != route.ExitError {
		t.Fatalf("exit %d", code)
	}
	if c, next := o.errorJSON(t); c != string(route.CodePackSourceMissing) || !strings.HasPrefix(next, "idevstd pack add") {
		t.Fatalf("%s %s", c, next)
	}
}

func TestSyncNeedsABoundWorkspaceAndRejectsArguments(t *testing.T) {
	o := newOrch(t)
	if code := o.main("sync", "--workspace", t.TempDir()); code != route.ExitError {
		t.Fatalf("exit %d", code)
	}
	if c, next := o.errorJSON(t); c != string(route.CodeManifestNotFound) || !strings.HasPrefix(next, "idevstd init") {
		t.Fatalf("%s %s", c, next)
	}
	if code := o.main("sync", "extra"); code != 2 {
		t.Fatalf("usage %d", code)
	}
}
