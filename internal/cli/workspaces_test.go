package cli

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

// ---- E5 A3: the workspaces subcommand ----------------------------------------

// statusOf lists the workspaces and returns status by path.
func (o *orch) statusOf(t *testing.T) map[string]map[string]any {
	t.Helper()
	if code := o.main("workspaces", "--json"); code != 0 {
		t.Fatalf("workspaces: %d %s %s", code, o.stdout.String(), o.stderr.String())
	}
	var doc struct {
		Workspaces []map[string]any `json:"workspaces"`
	}
	if err := json.Unmarshal(o.stdout.Bytes(), &doc); err != nil {
		t.Fatalf("%v: %s", err, o.stdout.String())
	}
	out := map[string]map[string]any{}
	for _, w := range doc.Workspaces {
		out[w["path"].(string)] = w
	}
	return out
}

func TestWorkspacesStatusesAndFixCommands(t *testing.T) {
	o := newOrch(t)
	o.install("1.0.0")
	o.install("1.1.0")
	o.installPackDir("demo", "1.0.0")
	o.installPackDir("demo", "1.1.0")
	okWS := o.bind("1.1.0", `,"rule_pack":{"name":"demo","release":"1.1.0","revision":"x"}`)
	oldCore := o.bind("1.0.0", "")
	oldPack := o.bind("1.1.0", `,"rule_pack":{"name":"demo","release":"1.0.0","revision":"x"}`)
	noCore := o.bind("0.9.0", "")
	noPack := o.bind("1.1.0", `,"rule_pack":{"name":"demo","release":"2.0.0","revision":"x"}`)
	unbound := o.bind("1.1.0", "")
	os.Remove(filepath.Join(unbound, "standards.json"))
	missing := o.bind("1.1.0", "")
	all := []string{okWS, oldCore, oldPack, noCore, noPack, unbound, missing}
	for _, ws := range all {
		if code := o.main("workspaces", "add", ws); ws != unbound && code != 0 {
			t.Fatalf("add %s: %d %s", ws, code, o.stdout.String())
		}
	}
	// register the unbound and the soon-missing directories directly
	store, err := o.app.registryStore()
	if err != nil {
		t.Fatal(err)
	}
	if _, err := store.Add(unbound, missing); err != nil {
		t.Fatal(err)
	}
	os.RemoveAll(missing)
	got := o.statusOf(t)
	want := map[string]struct{ status, fix string }{
		okWS:    {"OK", ""},
		oldCore: {"OUTDATED", "idevstd upgrade --all"},
		oldPack: {"OUTDATED", "idevstd upgrade --all"},
		noCore:  {"NOT_INSTALLED", "idevstd sync --workspace " + shellQuote(noCore)},
		noPack:  {"NOT_INSTALLED", "idevstd sync --workspace " + shellQuote(noPack)},
		unbound: {"UNBOUND", "idevstd workspaces prune"},
		missing: {"MISSING", "idevstd workspaces prune"},
	}
	for path, w := range want {
		row := got[path]
		if row == nil {
			t.Fatalf("%s is not listed: %v", path, got)
		}
		fix, _ := row["fix"].(string)
		if row["status"] != w.status || fix != w.fix {
			t.Fatalf("%s: %v want %+v", path, row, w)
		}
	}
	// the table form carries the same statuses
	if code := o.main("workspaces"); code != 0 {
		t.Fatalf("%d", code)
	}
	table := o.stdout.String()
	for _, s := range []string{"STATUS", "OUTDATED", "NOT_INSTALLED", "UNBOUND", "MISSING", "idevstd upgrade --all"} {
		if !strings.Contains(table, s) {
			t.Fatalf("table lacks %q:\n%s", s, table)
		}
	}
	if len(o.resolvers)+len(o.promotions) != 0 {
		t.Fatal("workspaces runs no resolver or promotion")
	}
}

func TestWorkspacesListIsReadOnly(t *testing.T) {
	o := newOrch(t)
	if code := o.main("workspaces"); code != 0 || !strings.Contains(o.stdout.String(), "no workspaces registered") {
		t.Fatalf("%d %s", code, o.stdout.String())
	}
	if code := o.main("workspaces", "--json"); code != 0 {
		t.Fatalf("%d", code)
	}
	if _, err := os.Stat(o.registryFile()); !os.IsNotExist(err) {
		t.Fatalf("listing created the registry: %v", err)
	}
	if _, err := os.Stat(filepath.Join(o.home, ".idevstd", "locks")); !os.IsNotExist(err) {
		t.Fatalf("listing took the lock: %v", err)
	}
}

func TestWorkspacesAddNeedsABinding(t *testing.T) {
	o := newOrch(t)
	unbound := t.TempDir()
	if code := o.main("workspaces", "add", unbound); code != 3 {
		t.Fatalf("%d %s", code, o.stdout.String())
	}
	code, next := o.errorJSON(t)
	if code != "WORKSPACE_MANIFEST_NOT_FOUND" || next != "idevstd init --profile <profile>" {
		t.Fatalf("%s %s", code, next)
	}
	if _, err := os.Stat(o.registryFile()); !os.IsNotExist(err) {
		t.Fatal("a failed add created the registry")
	}
	// a subdirectory registers the bound workspace above it
	ws := o.bind("1.1.0", "")
	sub := filepath.Join(ws, "a", "b")
	os.MkdirAll(sub, 0o755)
	if code := o.main("workspaces", "add", sub); code != 0 {
		t.Fatalf("%d %s", code, o.stdout.String())
	}
	if doc := o.json(t); doc["status"] != "ADDED" || doc["path"] != ws {
		t.Fatalf("%v", doc)
	}
	if code := o.main("workspaces", "add", ws); code != 0 || o.json(t)["status"] != "UPDATED" {
		t.Fatalf("%d %s", code, o.stdout.String())
	}
	if len(o.registered()) != 1 {
		t.Fatalf("%v", o.registered())
	}
}

func TestWorkspacesRemove(t *testing.T) {
	o := newOrch(t)
	ws := o.bind("1.1.0", "")
	o.main("workspaces", "add", ws)
	if code := o.main("workspaces", "remove", ws); code != 0 || o.json(t)["status"] != "REMOVED" {
		t.Fatalf("%d %s", code, o.stdout.String())
	}
	if len(o.registered()) != 0 {
		t.Fatal("still registered")
	}
	if _, err := os.Stat(filepath.Join(ws, "standards.json")); err != nil {
		t.Fatal("remove must not touch the workspace")
	}
	if code := o.main("workspaces", "remove", ws); code != 1 || o.json(t)["status"] != "NOT_REGISTERED" {
		t.Fatalf("%d %s", code, o.stdout.String())
	}
	if code := o.main("workspaces", "remove"); code != 2 {
		t.Fatalf("usage: %d", code)
	}
}

func TestWorkspacesPrunePreviewDoesNotDelete(t *testing.T) {
	o := newOrch(t)
	o.install("1.1.0")
	keep := o.bind("1.1.0", "")
	gone := o.bind("1.1.0", "")
	o.main("workspaces", "add", keep)
	o.main("workspaces", "add", gone)
	os.RemoveAll(gone)
	if code := o.main("workspaces", "prune"); code != 0 {
		t.Fatalf("%d", code)
	}
	doc := o.json(t)
	if doc["status"] != "PREVIEW" || doc["next"] != "idevstd workspaces prune --yes" || len(o.registered()) != 2 {
		t.Fatalf("%v %v", doc, o.registered())
	}
	if code := o.main("workspaces", "prune", "--yes"); code != 0 || o.json(t)["status"] != "PRUNED" {
		t.Fatalf("%d %s", code, o.stdout.String())
	}
	if got := o.registered(); len(got) != 1 || got[0] != keep {
		t.Fatalf("%v", got)
	}
	if code := o.main("workspaces", "prune", "--yes"); code != 0 || o.json(t)["status"] != "NOTHING_TO_PRUNE" {
		t.Fatalf("%d %s", code, o.stdout.String())
	}
}

func TestWorkspacesPruneRebuildOnlyWhenCorrupt(t *testing.T) {
	o := newOrch(t)
	ws := o.bind("1.1.0", "")
	o.main("workspaces", "add", ws)
	before, _ := os.ReadFile(o.registryFile())
	if code := o.main("workspaces", "prune", "--rebuild"); code != 2 {
		t.Fatalf("a valid registry is not rebuilt: %d %s", code, o.stdout.String())
	}
	if after, _ := os.ReadFile(o.registryFile()); string(after) != string(before) {
		t.Fatal("the valid registry changed")
	}
	os.WriteFile(o.registryFile(), []byte("{broken"), 0o644)
	if code := o.main("workspaces"); code != 3 {
		t.Fatalf("%d", code)
	}
	if code, next := o.errorJSON(t); code != "IDEV_STD_WORKSPACES_INVALID" || next != "idevstd workspaces prune --rebuild" {
		t.Fatalf("%s %s", code, next)
	}
	if code := o.main("workspaces", "prune", "--rebuild"); code != 0 {
		t.Fatalf("%d %s", code, o.stdout.String())
	}
	doc := o.json(t)
	backup, _ := doc["backup"].(string)
	if doc["status"] != "REBUILT" || !strings.Contains(backup, "workspaces.json.bad-") {
		t.Fatalf("%v", doc)
	}
	if raw, _ := os.ReadFile(backup); string(raw) != "{broken" {
		t.Fatalf("backup %q", raw)
	}
	if len(o.registered()) != 0 {
		t.Fatal("the rebuilt table is empty")
	}
}

func TestWorkspacesScanDepthAndSkippedDirectories(t *testing.T) {
	o := newOrch(t)
	base := t.TempDir()
	mk := func(rel string) string {
		dir := filepath.Join(base, filepath.FromSlash(rel))
		os.MkdirAll(dir, 0o755)
		os.WriteFile(filepath.Join(dir, "standards.json"), []byte(`{"standards_release":"1.1.0"}`), 0o644)
		return dir
	}
	top := mk(".")
	d1 := mk("a")
	d3 := mk("a/b/c")
	mk("a/b/c/d") // depth 4: beyond the default
	// an unpinned manifest (a template or fixture) is not a workspace
	unpinned := filepath.Join(base, "templates", "x")
	os.MkdirAll(unpinned, 0o755)
	os.WriteFile(filepath.Join(unpinned, "standards.json"), []byte(`{"standards_release":"<version>"}`), 0o644)
	mk("node_modules/x") // skipped
	mk("tmp/x")          // skipped
	mk(".git/x")         // skipped
	mk(".worktrees/x")   // skipped
	mk("vendor/x")       // skipped
	os.MkdirAll(filepath.Join(base, "plain"), 0o755)
	if code := o.main("workspaces", "scan", base); code != 0 {
		t.Fatalf("%d %s %s", code, o.stdout.String(), o.stderr.String())
	}
	doc := o.json(t)
	if doc["status"] != "PREVIEW" || !strings.HasSuffix(doc["next"].(string), "--yes") {
		t.Fatalf("%v", doc)
	}
	if o.registered() != nil {
		t.Fatal("a scan preview must not write")
	}
	if _, err := os.Stat(filepath.Join(o.home, ".idevstd", "locks")); !os.IsNotExist(err) {
		t.Fatal("a scan preview must not lock")
	}
	if code := o.main("workspaces", "scan", base, "--yes"); code != 0 {
		t.Fatalf("%d %s", code, o.stdout.String())
	}
	got := o.registered()
	if hasString(got, unpinned) {
		t.Fatalf("an unpinned manifest was registered: %v", got)
	}
	if len(got) != 3 || !hasString(got, top) || !hasString(got, d1) || !hasString(got, d3) {
		t.Fatalf("%v", got)
	}
	// depth 0 looks at the roots only; re-scanning finds nothing new
	if code := o.main("workspaces", "scan", base, "--yes"); code != 0 || o.json(t)["status"] != "NOTHING_NEW" {
		t.Fatalf("%d %s", code, o.stdout.String())
	}
	o.main("workspaces", "remove", top)
	o.main("workspaces", "remove", d1)
	o.main("workspaces", "remove", d3)
	if code := o.main("workspaces", "scan", base, "--depth", "0", "--yes"); code != 0 {
		t.Fatalf("%d", code)
	}
	if got := o.registered(); len(got) != 1 || got[0] != top {
		t.Fatalf("depth 0: %v", got)
	}
	if code := o.main("workspaces", "scan", base, "--depth", "4", "--yes"); code != 0 {
		t.Fatalf("%d", code)
	}
	if got := o.registered(); len(got) != 4 {
		t.Fatalf("depth 4 adds a/b/c/d: %v", got)
	}
	if code := o.main("workspaces", "scan", base, "--depth", "x"); code != 2 {
		t.Fatalf("bad depth: %d", code)
	}
	if code := o.main("workspaces", "scan", filepath.Join(base, "nope")); code != 3 {
		t.Fatalf("missing dir: %d", code)
	}
}
