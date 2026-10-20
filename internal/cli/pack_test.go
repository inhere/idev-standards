package cli

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/inhere/idev-standards/internal/embedded"
	"github.com/inhere/idev-standards/internal/fetch"
	"github.com/inhere/idev-standards/internal/route"
)

// orch wires a harness for the orchestrated commands. Git is real (against
// file:// repositories under t.TempDir()); Python is faked per script: the
// Locator, the Resolver (init, pin, pack-diff) and promotion answer from the
// fields below, and every call is recorded. Promotion apply only creates the
// target directory, so identity checks (atomic rename, doctor) are covered by
// the host end-to-end run, not here.
type orch struct {
	*harness
	t            *testing.T
	gitCalls     []call
	locators     map[string][]string // release -> capabilities; a missing release has an old Locator (exit 2)
	resolvers    []call
	locatorCalls []call // every Locator select, with its arguments
	promotions   []call
	// answers, by Resolver command; the default answers describe a change.
	answer map[string]func(args []string) (string, int)
	// promotionPreview overrides the promotion preview answer.
	promotionPreview func(args []string) (string, int)
	sourceProblems   []string // what the fake promotion found wrong with a staged source
	pythonVersion    string   // answer to the interpreter version probe; default 3.12.1
	codexList        string   // stdout of `codex plugin list`
	codexCalls       int
}

const (
	previewRevision = "1111111111111111111111111111111111111111"
	pinRevision     = "2222222222222222222222222222222222222222"
)

func newOrch(t *testing.T) *orch {
	t.Helper()
	isolateGitEnv(t)
	o := &orch{harness: newHarness(t), t: t, locators: map[string][]string{}, answer: map[string]func([]string) (string, int){}}
	o.root = filepath.Join(o.home, ".idevstd", "releases")
	os.MkdirAll(o.root, 0o755)
	o.app.LookPath = func(n string) (string, error) {
		if n == "python3" || n == "git" {
			return "/bin/" + n, nil
		}
		return "", errors.New("nf")
	}
	o.app.Run = o.run
	o.app.LockWait = 100 * time.Millisecond
	bundle := []byte("bundle bytes")
	sum := sha256.Sum256(bundle)
	o.app.Embedded = func() ([]byte, embedded.Meta, bool) {
		return bundle, embedded.Meta{Release: "1.1.0", Revision: installRevision, BundleSHA256: hex.EncodeToString(sum[:])}, true
	}
	o.setDefaultAnswers()
	return o
}

func isolateGitEnv(t *testing.T) {
	t.Helper()
	t.Setenv("HOME", t.TempDir())
	t.Setenv("USERPROFILE", t.TempDir())
	t.Setenv("GIT_CONFIG_GLOBAL", os.DevNull)
	t.Setenv("GIT_CONFIG_NOSYSTEM", "1")
}

func (o *orch) setDefaultAnswers() {
	o.answer["init"] = func(args []string) (string, int) {
		doc := map[string]any{
			"command": "init", "status": "PREVIEW", "workspace_root": argAfter(args, "--workspace"),
			"standards_revision": previewRevision, "profiles": []string{argAfter(args, "--profile")},
			"actions":       []map[string]string{{"path": "standards.json", "action": "create"}},
			"changed_paths": []string{"standards.json"},
		}
		if pack := argAfter(args, "--rule-pack"); pack != "" {
			name, ver, _ := strings.Cut(pack, "@")
			doc["rule_pack"] = map[string]string{"name": name, "release": ver}
		}
		if contains(args, "--apply") {
			doc["status"] = "APPLIED"
		}
		return mustJSON(doc), 0
	}
	o.answer["pin"] = func(args []string) (string, int) {
		doc := map[string]any{
			"command": "pin", "status": "PREVIEW", "workspace_root": argAfter(args, "--workspace"),
			"expected_revision": pinRevision,
			"before":            map[string]any{"standards_release": "1.0.0", "profiles": []string{"ai-workspace"}, "rule_pack": nil},
			"after":             map[string]any{"standards_release": argAfter(args, "--release"), "profiles": []string{"ai-workspace"}, "rule_pack": nil},
			"actions":           []map[string]string{{"path": "standards.json", "action": "update"}},
			"changed_paths":     []string{"standards.json"},
		}
		if contains(args, "--apply") {
			doc["status"] = "APPLIED"
		}
		return mustJSON(doc), 0
	}
	o.answer["pack-diff"] = func([]string) (string, int) {
		return `{"command":"pack-diff","added":["SR9103"],"removed":[],"changed":["SR9102"],"profiles_changed":[]}`, 0
	}
}

func mustJSON(v any) string {
	b, _ := json.Marshal(v)
	return string(b)
}

func contains(args []string, want string) bool {
	for _, a := range args {
		if a == want {
			return true
		}
	}
	return false
}

// argAfter returns the value after the last occurrence of flag.
func argAfter(args []string, flag string) string {
	v := ""
	for i := 0; i+1 < len(args); i++ {
		if args[i] == flag {
			v = args[i+1]
		}
	}
	return v
}

func (o *orch) run(name string, args []string, extraEnv []string) (route.CommandResult, error) {
	if name == "git" {
		o.gitCalls = append(o.gitCalls, call{name, args, extraEnv})
		if len(args) > 0 && args[0] == "clone" && strings.Contains(strings.Join(args, " "), "runtime.bundle") {
			return route.CommandResult{}, nil // the embedded bundle bytes are fake
		}
		if len(args) > 2 && args[0] == "-C" && args[2] == "checkout" && strings.Contains(args[1], "repo") && !isRealRepo(args[1]) {
			return route.CommandResult{}, nil
		}
		cmd := exec.Command("git", append([]string{"-c", "user.name=t", "-c", "user.email=t@example.invalid"}, args...)...)
		cmd.Env = append(os.Environ(), extraEnv...)
		var out, errb bytes.Buffer
		cmd.Stdout, cmd.Stderr = &out, &errb
		res := route.CommandResult{}
		err := cmd.Run()
		res.Stdout, res.Stderr = out.Bytes(), errb.Bytes()
		var ee *exec.ExitError
		if errors.As(err, &ee) {
			res.Exit, err = ee.ExitCode(), nil
		}
		return res, err
	}
	if name == "codex" {
		o.codexCalls++
		return route.CommandResult{Stdout: []byte(o.codexList)}, nil
	}
	script, rest := "", []string(nil)
	for i, a := range args {
		if strings.HasSuffix(a, ".py") {
			script, rest = filepath.Base(a), args[i+1:]
			break
		}
	}
	switch script {
	case "":
		if contains(args, "-c") {
			version := o.pythonVersion
			if version == "" {
				version = "3.12.1"
			}
			return route.CommandResult{Stdout: []byte(version + "\n")}, nil
		}
	case "runtime_locator.py":
		o.locatorCalls = append(o.locatorCalls, call{script, rest, extraEnv})
		release := argAfter(rest, "--release")
		caps, ok := o.locators[release]
		if !ok {
			return route.CommandResult{Stdout: []byte(`{"status":"ERROR"}`), Stderr: []byte("unrecognized arguments: --migration-target"), Exit: 2}, nil
		}
		plugin := route.PluginRoot(filepath.Join(o.root, release))
		return route.CommandResult{Stdout: []byte(mustJSON(map[string]any{
			"status": "SELECTED", "plugin_root": plugin, "resolver_path": route.ResolverPath(plugin),
			"standards_release": release, "capabilities": caps, "selection_source": "migration-target",
		}))}, nil
	case "standards.py":
		o.resolvers = append(o.resolvers, call{script, rest, extraEnv})
		out, exit := o.answer[rest[0]](rest)
		return route.CommandResult{Stdout: []byte(out), Exit: exit}, nil
	case "runtime_release_promotion.py":
		o.promotions = append(o.promotions, call{script, rest, extraEnv})
		return o.promote(rest), nil
	}
	o.t.Fatalf("unexpected command %s %v", name, args)
	return route.CommandResult{}, nil
}

func isRealRepo(dir string) bool {
	_, err := os.Stat(filepath.Join(dir, ".git"))
	return err == nil
}

// promote answers promotion preview/apply and inspects the staged source.
func (o *orch) promote(args []string) route.CommandResult {
	op := args[len(args)-1]
	if op == "preview" {
		if src := argAfter(args, "--source"); isRealRepo(src) {
			o.checkSource(src, argAfter(args, "--revision"))
		}
		if o.promotionPreview != nil {
			out, exit := o.promotionPreview(args)
			return route.CommandResult{Stdout: []byte(out), Exit: exit}
		}
		target := filepath.Join(argAfter(args, "--releases-root"), argAfter(args, "--release"))
		if _, err := os.Stat(target); err == nil {
			return route.CommandResult{Stdout: []byte(`{"planned_result":"ALREADY_PRESENT","staging_token":"tok"}`)}
		}
		return route.CommandResult{Stdout: []byte(`{"planned_result":"CREATED","staging_token":"tok"}`)}
	}
	target := filepath.Join(argAfter(args, "--releases-root"), argAfter(args, "--release"))
	os.MkdirAll(target, 0o755)
	return route.CommandResult{Stdout: []byte(`{"status":"APPLIED"}`)}
}

func (o *orch) checkSource(repo, revision string) {
	problem := func(s string) { o.sourceProblems = append(o.sourceProblems, s) }
	git := func(args ...string) (string, error) {
		out, err := exec.Command("git", append([]string{"-C", repo}, args...)...).Output()
		return strings.TrimSpace(string(out)), err
	}
	if head, _ := git("rev-parse", "HEAD"); head != revision {
		problem("HEAD " + head + " != revision " + revision)
	}
	if _, err := git("symbolic-ref", "-q", "HEAD"); err == nil {
		problem("HEAD is attached")
	}
	if st, _ := git("status", "--porcelain"); st != "" {
		problem("dirty: " + st)
	}
	if info, err := os.Stat(filepath.Join(repo, ".git")); err != nil || !info.IsDir() {
		problem(".git is not a directory")
	}
	if _, err := os.Stat(filepath.Join(repo, ".git", "objects", "info", "alternates")); err == nil {
		problem("alternates present")
	}
}

func (o *orch) install(release string, caps ...string) {
	o.t.Helper()
	os.MkdirAll(route.PluginRoot(filepath.Join(o.root, release)), 0o755)
	if caps != nil {
		o.locators[release] = caps
	}
}

func (o *orch) installPackDir(name, version string) {
	os.MkdirAll(filepath.Join(o.root, "packs", name, version), 0o755)
}

func (o *orch) bind(release string, extra string) string {
	dir := o.t.TempDir()
	os.WriteFile(filepath.Join(dir, "standards.json"), []byte(`{"standards_release":"`+release+`","profiles":["ai-workspace"]`+extra+`}`), 0o644)
	return dir
}

func (o *orch) main(args ...string) int {
	o.stdout.Reset()
	o.stderr.Reset()
	return o.app.Main(args)
}

func (o *orch) json(t *testing.T) map[string]any {
	t.Helper()
	var doc map[string]any
	if err := json.Unmarshal(o.stdout.Bytes(), &doc); err != nil {
		t.Fatalf("stdout is not one JSON document: %q", o.stdout.String())
	}
	return doc
}

func (o *orch) errorJSON(t *testing.T) (code, next string) {
	t.Helper()
	doc := o.json(t)
	code, _ = doc["error"].(string)
	next, _ = doc["next"].(string)
	return code, next
}

func (o *orch) addPackSource(name, url string) {
	o.t.Helper()
	cfg := filepath.Join(o.home, ".idevstd", "config.json")
	os.MkdirAll(filepath.Dir(cfg), 0o755)
	values, _ := route.LoadConfig(cfg)
	values[route.PackSourceKey(name)] = url
	if err := route.SaveConfig(cfg, values); err != nil {
		o.t.Fatal(err)
	}
}

// gitSource creates a repository tagged v<version> per version; each commit
// holds a rule-pack.json with the pack name and version.
func gitSource(t *testing.T, name string, versions ...string) (dir, url string, commits map[string]string) {
	t.Helper()
	dir = t.TempDir()
	run := func(args ...string) string {
		cmd := exec.Command("git", append([]string{"-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "init.defaultBranch=main", "-C", dir}, args...)...)
		out, err := cmd.CombinedOutput()
		if err != nil {
			t.Fatalf("git %v: %v\n%s", args, err, out)
		}
		return strings.TrimSpace(string(out))
	}
	run("init", "--quiet")
	commits = map[string]string{}
	for _, v := range versions {
		os.WriteFile(filepath.Join(dir, "rule-pack.json"), []byte(`{"name":"`+name+`","version":"`+v+`"}`), 0o644)
		run("add", "--all")
		run("commit", "--quiet", "-m", v)
		run("tag", "v"+v)
		commits[v] = run("rev-parse", "HEAD")
	}
	return dir, "file://" + filepath.ToSlash(dir), commits
}

func (o *orch) assertNoSourceProblems() {
	o.t.Helper()
	if len(o.sourceProblems) > 0 {
		o.t.Fatalf("staged source is not a clean detached self-contained clone: %v", o.sourceProblems)
	}
}

// ---- C1: pack add / install -------------------------------------------------

func TestPackAddReadsTheNameFromTheManifestAndGuardsReplacement(t *testing.T) {
	o := newOrch(t)
	_, url, _ := gitSource(t, "demo", "1.0.0", "1.1.0")
	if code := o.main("pack", "add", url); code != 0 {
		t.Fatalf("add: %d %s", code, o.stdout.String())
	}
	doc := o.json(t)
	if doc["status"] != "ADDED" || doc["pack"] != "demo" || doc["source"] != url || doc["latest_version"] != "1.1.0" {
		t.Fatalf("add output %v", doc)
	}
	cfg := filepath.Join(o.home, ".idevstd", "config.json")
	if values, _ := route.LoadConfig(cfg); values["packs.demo.source"] != url {
		t.Fatalf("config %v", values)
	}
	if _, err := os.Stat(filepath.Join(o.home, ".idevstd", "cache", "packs", "demo.git")); err != nil {
		t.Fatalf("the mirror must be kept under cache/packs: %v", err)
	}
	if code := o.main("pack", "add", url); code != 0 || o.json(t)["status"] != "UNCHANGED" {
		t.Fatalf("same source again: %d %s", code, o.stdout.String())
	}

	_, other, _ := gitSource(t, "demo", "2.0.0")
	if code := o.main("pack", "add", other); code != route.ExitError {
		t.Fatalf("a different source for the same name needs --replace: %d", code)
	}
	if c, next := o.errorCode2(t); c != string(route.CodePackSourceConflict) || !strings.Contains(next, "pack add") || !strings.HasSuffix(next, "--replace") {
		t.Fatalf("conflict: %s %s", c, next)
	}
	if code := o.main("pack", "add", other, "--replace"); code != 0 || o.json(t)["latest_version"] != "2.0.0" {
		t.Fatalf("replace: %d %s", code, o.stdout.String())
	}
	if values, _ := route.LoadConfig(cfg); values["packs.demo.source"] != other {
		t.Fatalf("replace must rewrite the source: %v", values)
	}
}

func (o *orch) errorCode2(t *testing.T) (string, string) { return o.errorJSON(t) }

func TestPackAddFailures(t *testing.T) {
	o := newOrch(t)
	missing := "file://" + filepath.ToSlash(filepath.Join(t.TempDir(), "nope"))
	if code := o.main("pack", "add", missing); code != route.ExitError {
		t.Fatalf("unreachable: %d", code)
	}
	if c, next := o.errorJSON(t); c != string(route.CodePackFetchFailed) || !strings.Contains(next, "git ls-remote") {
		t.Fatalf("unreachable source: %s %s", c, next)
	}
	empty := t.TempDir()
	exec.Command("git", "init", "--quiet", empty).Run()
	if code := o.main("pack", "add", "file://"+filepath.ToSlash(empty)); code != route.ExitError {
		t.Fatalf("no tags: %d", code)
	}
	if c, next := o.errorJSON(t); c != string(route.CodePackTagMissing) || next == "" {
		t.Fatalf("no tag: %s %s", c, next)
	}
	if code := o.main("pack", "add"); code != 2 {
		t.Fatalf("usage: %d", code)
	}
}

func TestPackInstallWithoutASourceNamesTheRecovery(t *testing.T) {
	o := newOrch(t)
	if code := o.main("pack", "install", "demo"); code != route.ExitError {
		t.Fatalf("exit %d", code)
	}
	if c, next := o.errorJSON(t); c != string(route.CodePackSourceMissing) || !strings.HasPrefix(next, "idevstd pack add ") {
		t.Fatalf("%s %s", c, next)
	}
}

func TestPackInstallFetchesTheLatestTagAndPromotesIt(t *testing.T) {
	o := newOrch(t)
	_, url, commits := gitSource(t, "demo", "1.0.0", "1.1.0")
	o.addPackSource("demo", url)
	o.install("1.0.0")
	o.install("1.1.0", "pin")
	if code := o.main("pack", "install", "demo"); code != 0 {
		t.Fatalf("install: %d %s", code, o.stdout.String())
	}
	doc := o.json(t)
	packRoot := filepath.Join(o.root, "packs", "demo")
	if doc["status"] != "INSTALLED" || doc["release"] != "1.1.0" || doc["revision"] != commits["1.1.0"] || doc["target_path"] != filepath.Join(packRoot, "1.1.0") {
		t.Fatalf("install output %v", doc)
	}
	o.assertNoSourceProblems()
	if len(o.promotions) != 2 {
		t.Fatalf("expected preview and apply: %v", o.promotions)
	}
	preview := strings.Join(o.promotions[0].args, " ")
	for _, want := range []string{"--releases-root " + packRoot, "--release 1.1.0", "--revision " + commits["1.1.0"], "--pack", "--validator-release 1.1.0"} {
		if !strings.Contains(preview, want) {
			t.Fatalf("preview %q lacks %q", preview, want)
		}
	}
	if !strings.HasSuffix(strings.Join(o.promotions[1].args, " "), "--staging-token tok apply") {
		t.Fatalf("apply %v", o.promotions[1].args)
	}
	if left, _ := filepath.Glob(filepath.Join(o.root, ".install-*")); len(left) != 0 {
		t.Fatalf("staging not removed: %v", left)
	}
	for _, g := range o.gitCalls {
		env := strings.Join(g.env, "\n")
		if !strings.Contains(env, "GIT_TERMINAL_PROMPT=0") || !strings.Contains(env, "BatchMode=yes") {
			t.Fatalf("git %v without the non-interactive environment", g.args)
		}
	}
	// Installing the same version again is a success that changes nothing.
	if code := o.main("pack", "install", "demo@1.1.0"); code != 0 || o.json(t)["status"] != "ALREADY_INSTALLED" {
		t.Fatalf("again: %d %s", code, o.stdout.String())
	}
	if len(o.promotions) != 3 {
		t.Fatalf("an installed version must not be applied again: %d promotion calls", len(o.promotions))
	}
}

func TestPackInstallOfACachedTagNeedsNoNetwork(t *testing.T) {
	o := newOrch(t)
	src, url, _ := gitSource(t, "demo", "1.0.0")
	o.addPackSource("demo", url)
	o.install("1.1.0", "pin")
	if code := o.main("pack", "install", "demo@1.0.0"); code != 0 {
		t.Fatalf("first install: %d %s", code, o.stdout.String())
	}
	os.RemoveAll(filepath.Join(o.root, "packs", "demo", "1.0.0")) // as if never installed
	os.Rename(src, src+".offline")                                // the remote is gone
	o.gitCalls = nil
	if code := o.main("pack", "install", "demo@1.0.0"); code != 0 {
		t.Fatalf("offline install from the mirror: %d %s", code, o.stdout.String())
	}
	for _, g := range o.gitCalls {
		if contains(g.args, "fetch") || contains(g.args, "ls-remote") {
			t.Fatalf("a tag already in the mirror must not use the network: %v", g.args)
		}
	}
}

func TestPackInstallTagMissingAndMoved(t *testing.T) {
	o := newOrch(t)
	_, url, _ := gitSource(t, "demo", "1.0.0")
	o.addPackSource("demo", url)
	o.install("1.1.0", "pin")
	if code := o.main("pack", "install", "demo@9.9.9"); code != route.ExitError {
		t.Fatalf("exit %d", code)
	}
	if c, next := o.errorJSON(t); c != string(route.CodePackTagMissing) || next != "idevstd pack update" {
		t.Fatalf("tag missing: %s %s", c, next)
	}
	o.promotionPreview = func([]string) (string, int) {
		return `{"status":"STANDARDS_RUNTIME_VERSION_CONFLICT","error":{"code":"STANDARDS_RUNTIME_VERSION_CONFLICT","message":"x"}}`, 2
	}
	if code := o.main("pack", "install", "demo@1.0.0"); code != route.ExitError {
		t.Fatalf("exit %d", code)
	}
	if c, next := o.errorJSON(t); c != string(route.CodePackTagMoved) || !strings.Contains(next, "maintainer") {
		t.Fatalf("tag moved: %s %s", c, next)
	}
	if len(o.promotions) != 1 {
		t.Fatalf("a moved tag must never be applied over the installed copy: %v", o.promotions)
	}
}

func TestPackInstallOtherPromotionFailuresPassThrough(t *testing.T) {
	o := newOrch(t)
	_, url, _ := gitSource(t, "demo", "1.0.0")
	o.addPackSource("demo", url)
	o.install("1.1.0", "pin")
	o.promotionPreview = func([]string) (string, int) {
		return `{"error":{"code":"RULE_PACK_INVALID","message":"bad"}}`, 2
	}
	if code := o.main("pack", "install", "demo"); code != 2 || !strings.Contains(o.stdout.String(), "RULE_PACK_INVALID") {
		t.Fatalf("pass through: %d %q", code, o.stdout.String())
	}
	o.promotionPreview = func([]string) (string, int) {
		return `{"error":{"code":"RULE_PACK_CORE_TOO_OLD","message":"old"}}`, 2
	}
	if code := o.main("pack", "install", "demo"); code != route.ExitError {
		t.Fatalf("exit %d", code)
	}
	if c, next := o.errorJSON(t); c != "RULE_PACK_CORE_TOO_OLD" || next != "idevstd upgrade" {
		t.Fatalf("core too old: %s %s", c, next)
	}
}

func TestPackInstallPicksTheValidatorByCoreMin(t *testing.T) {
	o := newOrch(t)
	dir, url, _ := gitSource(t, "demo", "1.0.0")
	// A second commit carries core_min and a newer tag.
	os.WriteFile(filepath.Join(dir, "rule-pack.json"), []byte(`{"name":"demo","version":"1.2.0","core_min":"1.1.0"}`), 0o644)
	for _, args := range [][]string{{"add", "--all"}, {"commit", "--quiet", "-m", "core_min"}, {"tag", "v1.2.0"}} {
		if out, err := exec.Command("git", append([]string{"-c", "user.name=t", "-c", "user.email=t@example.invalid", "-C", dir}, args...)...).CombinedOutput(); err != nil {
			t.Fatalf("%v %s", err, out)
		}
	}
	o.addPackSource("demo", url)
	o.install("1.0.0")
	o.install("1.1.0")
	os.WriteFile(filepath.Join(o.root, "stable"), []byte("1.0.0\n"), 0o644)
	ws := o.bind("1.0.0", "")

	validator := func(version string) string {
		o.promotions = nil
		if code := o.main("pack", "install", "demo@"+version, "--workspace", ws); code != 0 {
			t.Fatalf("install %s: %d %s", version, code, o.stdout.String())
		}
		return argAfter(o.promotions[0].args, "--validator-release")
	}
	if got := validator("1.0.0"); got != "1.0.0" {
		t.Fatalf("a pack without core_min is validated by the workspace pin's core, got %s", got)
	}
	if got := validator("1.2.0"); got != "1.1.0" {
		t.Fatalf("core_min 1.1.0 skips the 1.0.0 pin and takes the highest installed core, got %s", got)
	}
	os.RemoveAll(filepath.Join(o.root, "1.1.0"))
	os.RemoveAll(filepath.Join(o.root, "packs", "demo", "1.2.0"))
	if got := validator("1.2.0"); got != "1.0.0" {
		t.Fatalf("with nothing satisfying core_min the stable core decides (promotion then refuses), got %s", got)
	}
}

func TestPackInstallWaitsForTheSourceLock(t *testing.T) {
	o := newOrch(t)
	_, url, _ := gitSource(t, "demo", "1.0.0")
	o.addPackSource("demo", url)
	o.install("1.1.0", "pin")
	client := &fetch.Client{Home: filepath.Join(o.home, ".idevstd"), Getenv: o.app.Getenv}
	unlock, e := client.Lock(fetch.KindPack, "demo")
	if e != nil {
		t.Fatal(e)
	}
	if code := o.main("pack", "install", "demo"); code != route.ExitError {
		t.Fatalf("exit %d", code)
	}
	if c, next := o.errorJSON(t); c != string(route.CodePackFetchFailed) || next == "" {
		t.Fatalf("lock held: %s %s", c, next)
	}
	unlock()
	if code := o.main("pack", "install", "demo"); code != 0 {
		t.Fatalf("after unlock: %d %s", code, o.stdout.String())
	}
}

func TestPackListShowsSourcesAndInstalledVersions(t *testing.T) {
	o := newOrch(t)
	o.addPackSource("demo", "git@example.invalid:g/demo.git")
	o.installPackDir("demo", "1.0.0")
	o.installPackDir("demo", "1.2.0")
	o.installPackDir("local", "0.1.0")
	if code := o.main("pack", "list"); code != 0 {
		t.Fatalf("list: %d", code)
	}
	var out struct {
		Packs []struct {
			Name      string   `json:"name"`
			Source    string   `json:"source"`
			Installed []string `json:"installed"`
		} `json:"packs"`
	}
	json.Unmarshal(o.stdout.Bytes(), &out)
	if len(out.Packs) != 2 || out.Packs[0].Name != "demo" || strings.Join(out.Packs[0].Installed, ",") != "1.2.0,1.0.0" || out.Packs[1].Name != "local" {
		t.Fatalf("list %+v", out)
	}
}

func TestCoreInstallFromCoreSource(t *testing.T) {
	o := newOrch(t)
	o.install("1.0.0")
	tools, err := o.app.newTools("")
	if err != nil {
		t.Fatal(err)
	}
	err = o.app.installCore(tools, "1.2.0")
	var re *route.Error
	if !errors.As(err, &re) || re.Code != route.CodeCoreSourceMissing || !strings.Contains(re.JSON(), "core.source") {
		t.Fatalf("core source missing: %v", err)
	}
	_, url, commits := gitSource(t, "core", "1.2.0")
	cfg := filepath.Join(o.home, ".idevstd", "config.json")
	os.MkdirAll(filepath.Dir(cfg), 0o755)
	route.SaveConfig(cfg, map[string]string{route.CoreSourceKey: url})
	if tools, err = o.app.newTools(""); err != nil {
		t.Fatal(err)
	}
	if err := o.app.installCore(tools, "1.2.0"); err != nil {
		t.Fatalf("install core: %v", err)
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
	// A moved core tag is refused like a moved pack tag.
	os.RemoveAll(filepath.Join(o.root, "stable"))
	o.promotionPreview = func([]string) (string, int) {
		return `{"error":{"code":"STANDARDS_RUNTIME_VERSION_CONFLICT","message":"x"}}`, 2
	}
	err = o.app.installCore(tools, "1.2.0")
	if !errors.As(err, &re) || re.Code != route.CodePackTagMoved {
		t.Fatalf("moved core tag: %v", err)
	}
}
