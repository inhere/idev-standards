package cli

import (
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
)

// ---- E5 B1: upgrade --all and pack update --all -------------------------------

func gitIn(t *testing.T, dir string, args ...string) string {
	t.Helper()
	cmd := exec.Command("git", append([]string{"-C", dir, "-c", "user.name=t", "-c", "user.email=t@example.invalid"}, args...)...)
	out, err := cmd.CombinedOutput()
	if err != nil {
		t.Fatalf("git %v: %v %s", args, err, out)
	}
	return string(out)
}

// bindGit is bind() as a temp git repository with the manifest committed.
func (o *orch) bindGit(release, extra string) string {
	dir := o.bind(release, extra)
	gitIn(o.t, dir, "init", "-q")
	gitIn(o.t, dir, "add", ".")
	gitIn(o.t, dir, "commit", "-q", "-m", "init")
	return dir
}

// writingPin makes the fake pin Resolver really rewrite standards.json on
// apply; failFor names workspaces whose apply fails.
func (o *orch) writingPin(failFor ...string) {
	base := o.answer["pin"]
	o.answer["pin"] = func(args []string) (string, int) {
		out, exit := base(args)
		if pack := argAfter(args, "--rule-pack"); pack != "" {
			var doc map[string]any
			json.Unmarshal([]byte(out), &doc)
			name, ver, _ := strings.Cut(pack, "@")
			doc["after"].(map[string]any)["rule_pack"] = map[string]any{"name": name, "release": ver}
			out = mustJSON(doc)
		}
		ws := argAfter(args, "--workspace")
		if contains(args, "--apply") {
			if hasString(failFor, ws) {
				return `{"code":"PIN_FAILED","message":"boom"}`, 1
			}
			os.WriteFile(filepath.Join(ws, "standards.json"),
				[]byte(`{"standards_release":"`+argAfter(args, "--release")+`","profiles":["ai-workspace"]}`), 0o644)
		}
		return out, exit
	}
}

func (o *orch) register(dirs ...string) {
	o.t.Helper()
	store, err := o.app.registryStore()
	if err != nil {
		o.t.Fatal(err)
	}
	if _, err := store.Add(dirs...); err != nil {
		o.t.Fatal(err)
	}
}

func (o *orch) batchStatuses(t *testing.T) map[string]map[string]any {
	t.Helper()
	doc := o.json(t)
	out := map[string]map[string]any{}
	for _, w := range doc["workspaces"].([]any) {
		row := w.(map[string]any)
		out[row["path"].(string)] = row
	}
	return out
}

func TestUpgradeAllPreviewWritesNothing(t *testing.T) {
	o := newOrch(t)
	o.install("1.1.0", "pin")
	o.writingPin()
	a, b := o.bindGit("1.0.0", ""), o.bindGit("1.0.0", "")
	o.register(a, b)
	if code := o.main("upgrade", "--all"); code != 0 {
		t.Fatalf("%d %s %s", code, o.stdout.String(), o.stderr.String())
	}
	doc := o.json(t)
	if doc["status"] != "PREVIEW" || doc["next"] != "idevstd upgrade --all --yes" {
		t.Fatalf("%v", doc)
	}
	for _, r := range o.resolvers {
		if contains(r.args, "--apply") {
			t.Fatalf("preview applied: %v", r.args)
		}
	}
	for _, ws := range []string{a, b} {
		if raw, _ := os.ReadFile(filepath.Join(ws, "standards.json")); !strings.Contains(string(raw), `"1.0.0"`) {
			t.Fatalf("preview changed %s: %s", ws, raw)
		}
	}
	st := o.batchStatuses(t)
	if st[a]["status"] != "PENDING" || st[a]["from"] != "1.0.0" || st[a]["to"] != "1.1.0" {
		t.Fatalf("%v", st[a])
	}
}

func TestUpgradeAllAppliesCommitsOnlyPinFilesAndKeepsGoing(t *testing.T) {
	o := newOrch(t)
	o.install("1.1.0", "pin")
	probes := 0
	o.app.ProbeAtomic = func(string) error { probes++; return nil }
	clean := o.bindGit("1.0.0", "")
	dirtyPin := o.bindGit("1.0.0", "")
	failing := o.bindGit("1.0.0", "")
	plain := o.bind("1.0.0", "") // not a git work tree: --commit is ignored
	other := o.bindGit("1.0.0", "")
	o.writingPin(failing)
	o.register(clean, dirtyPin, failing, plain, other, filepath.Join(o.home, "no-such-dir"))
	// other dirty files must stay exactly as they are
	os.WriteFile(filepath.Join(clean, "notes.txt"), []byte("untracked"), 0o644)
	os.WriteFile(filepath.Join(other, "staged.txt"), []byte("staged"), 0o644)
	gitIn(t, other, "add", "staged.txt")
	os.WriteFile(filepath.Join(dirtyPin, "standards.json"), []byte(`{"standards_release":"1.0.0","profiles":["ai-workspace"],"x":1}`), 0o644)
	dirtyBefore, _ := os.ReadFile(filepath.Join(dirtyPin, "standards.json"))

	code := o.main("upgrade", "--all", "--yes", "--commit")
	if code != 1 {
		t.Fatalf("a skipped or failed workspace gives exit 1, got %d %s %s", code, o.stdout.String(), o.stderr.String())
	}
	st := o.batchStatuses(t)
	want := map[string]string{clean: "UPGRADED", dirtyPin: "SKIPPED_DIRTY", failing: "FAILED", plain: "UPGRADED", other: "UPGRADED"}
	for ws, status := range want {
		if st[ws]["status"] != status {
			t.Fatalf("%s: %v want %s", ws, st[ws], status)
		}
	}
	if s := st[filepath.Join(o.home, "no-such-dir")]["status"]; s != "SKIPPED_MISSING" {
		t.Fatalf("%v", s)
	}
	if !strings.Contains(st[failing]["message"].(string), "boom") {
		t.Fatalf("%v", st[failing])
	}
	if probes != 1 {
		t.Fatalf("one host-execution probe, got %d", probes)
	}
	// the clean workspace: one new commit with only standards.json, notes.txt still untracked
	if files := strings.Fields(gitIn(t, clean, "show", "--name-only", "--format=", "HEAD")); len(files) != 1 || files[0] != "standards.json" {
		t.Fatalf("commit files %v", files)
	}
	if msg := strings.TrimSpace(gitIn(t, clean, "log", "-1", "--format=%B")); msg != "release: pin standards workspace to 1.1.0" {
		t.Fatalf("message %q", msg)
	}
	if status := gitIn(t, clean, "status", "--porcelain"); !strings.Contains(status, "?? notes.txt") || strings.Contains(status, "standards.json") {
		t.Fatalf("status %q", status)
	}
	if st[clean]["commit"] == "" || st[clean]["commit"] != strings.TrimSpace(gitIn(t, clean, "rev-parse", "HEAD")) {
		t.Fatalf("%v", st[clean])
	}
	// the staged unrelated file is neither committed nor unstaged
	if files := strings.Fields(gitIn(t, other, "show", "--name-only", "--format=", "HEAD")); len(files) != 1 || files[0] != "standards.json" {
		t.Fatalf("commit files %v", files)
	}
	if status := gitIn(t, other, "status", "--porcelain"); !strings.Contains(status, "A  staged.txt") {
		t.Fatalf("status %q", status)
	}
	// the dirty pin workspace is untouched, with no commit and no apply
	if after, _ := os.ReadFile(filepath.Join(dirtyPin, "standards.json")); string(after) != string(dirtyBefore) {
		t.Fatalf("a dirty pin file was changed: %s", after)
	}
	if n := strings.Count(gitIn(t, dirtyPin, "log", "--oneline"), "\n"); n != 1 {
		t.Fatalf("%d commits", n)
	}
	for _, r := range o.resolvers {
		if contains(r.args, "--apply") && argAfter(r.args, "--workspace") == dirtyPin {
			t.Fatal("apply ran on the dirty workspace")
		}
	}
	// the non-git directory was upgraded without a commit
	if raw, _ := os.ReadFile(filepath.Join(plain, "standards.json")); !strings.Contains(string(raw), `"1.1.0"`) || st[plain]["commit"] != nil {
		t.Fatalf("%s %v", raw, st[plain])
	}
	// the failing workspace did not stop the ones after it
	if st[plain]["status"] != "UPGRADED" || st[other]["status"] != "UPGRADED" {
		t.Fatal("later workspaces must still run")
	}
}

func TestUpgradeAllWithoutCommitLeavesChangesUncommitted(t *testing.T) {
	o := newOrch(t)
	o.install("1.1.0", "pin")
	o.writingPin()
	ws := o.bindGit("1.0.0", "")
	o.register(ws)
	if code := o.main("upgrade", "--all", "--yes"); code != 0 {
		t.Fatalf("%d %s", code, o.stdout.String())
	}
	if status := gitIn(t, ws, "status", "--porcelain"); !strings.Contains(status, "M standards.json") {
		t.Fatalf("%q", status)
	}
}

func TestUpgradeAllUsageErrors(t *testing.T) {
	o := newOrch(t)
	o.install("1.1.0", "pin")
	for _, args := range [][]string{
		{"upgrade", "--all", "--workspace", t.TempDir()},
		{"upgrade", "--all", "somedir"},
		{"upgrade", "--commit"},
		{"pack", "update", "--all", "--workspace", t.TempDir()},
		{"pack", "update", "--all", "--to", "1.0.0"},
		{"pack", "update", "--all", "x"},
	} {
		if code := o.main(args...); code != 2 {
			t.Fatalf("%v: exit %d", args, code)
		}
	}
}

func TestUpgradeAllInstallsTheEmbeddedCoreOnce(t *testing.T) {
	count := func(n int) int {
		o := newOrch(t)
		o.install("1.0.0")
		o.writingPin()
		o.locators["1.1.0"] = []string{"pin"}
		var dirs []string
		for i := 0; i < n; i++ {
			dirs = append(dirs, o.bind("1.0.0", ""))
		}
		o.register(dirs...)
		if code := o.main("upgrade", "--all", "--yes"); code != 0 {
			t.Fatalf("%d %s %s", code, o.stdout.String(), o.stderr.String())
		}
		return len(o.promotions)
	}
	if one, three := count(1), count(3); one == 0 || one != three {
		t.Fatalf("promotions: %d for one workspace, %d for three", one, three)
	}
}

func TestUpgradeAllWithNothingRegistered(t *testing.T) {
	o := newOrch(t)
	o.install("1.1.0", "pin")
	if code := o.main("upgrade", "--all", "--yes"); code != 0 || o.json(t)["status"] != "NO_WORKSPACES" {
		t.Fatalf("%d %s", code, o.stdout.String())
	}
}

func TestPackUpdateAll(t *testing.T) {
	o := newOrch(t)
	_, url, commits := gitSource(t, "demo", "1.0.0", "1.1.0")
	o.addPackSource("demo", url)
	o.install("1.1.0", "pin", "pack-diff")
	o.installPackDir("demo", "1.0.0")
	o.writingPin()
	withPack := o.bindGit("1.1.0", `,"rule_pack":{"name":"demo","release":"1.0.0","revision":"`+commits["1.0.0"]+`"}`)
	noPack := o.bindGit("1.1.0", "")
	o.register(withPack, noPack)
	if code := o.main("pack", "update", "--all"); code != 0 || o.json(t)["next"] != "idevstd pack update --all --yes" {
		t.Fatalf("%d %s", code, o.stdout.String())
	}
	if code := o.main("pack", "update", "--all", "--yes", "--commit"); code != 0 {
		t.Fatalf("%d %s %s", code, o.stdout.String(), o.stderr.String())
	}
	st := o.batchStatuses(t)
	if st[withPack]["status"] != "UPGRADED" || st[withPack]["to"] != "demo@1.1.0" || st[noPack]["status"] != "SKIPPED_NO_PACK" {
		t.Fatalf("%v", st)
	}
	if files := strings.Fields(gitIn(t, withPack, "show", "--name-only", "--format=", "HEAD")); len(files) != 1 || files[0] != "standards.json" {
		t.Fatalf("%v", files)
	}
	if msg := strings.TrimSpace(gitIn(t, withPack, "log", "-1", "--format=%B")); msg != "release: pin rule pack demo@1.1.0" {
		t.Fatalf("commit message %q", msg)
	}
}
