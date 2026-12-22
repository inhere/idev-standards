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

// orch wires a harness for orchestrated commands (init, pack, setup, check).
// Git is real against file:// repos under t.TempDir(); Python scripts
// (standards.py init/pack-use/validate/doctor) are faked through answer.
type orch struct {
	*harness
	t             *testing.T
	gitCalls      []call
	resolvers     []call
	answer        map[string]func(args []string) (string, int)
	pythonVersion string
}

const previewRevision = "1111111111111111111111111111111111111111"

func newOrch(t *testing.T) *orch {
	t.Helper()
	isolateGitEnv(t)
	o := &orch{
		harness: newHarness(t),
		t:       t,
		answer:  map[string]func([]string) (string, int){},
	}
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
		return bundle, embedded.Meta{Release: "2.0.0", Revision: installRevision, BundleSHA256: hex.EncodeToString(sum[:])}, true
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
			"command":            "init",
			"status":             "PREVIEW",
			"workspace_root":     argAfter(args, "--workspace"),
			"standards_revision": previewRevision,
			"profiles":           []string{argAfter(args, "--profile")},
			"actions":            []map[string]string{{"path": "standards.json", "action": "create"}},
			"changed_paths":      []string{"standards.json"},
		}
		if pack := argAfter(args, "--rule-pack"); pack != "" {
			doc["rule_pack"] = pack
		}
		if contains(args, "--apply") {
			doc["status"] = "APPLIED"
		}
		return mustJSON(doc), 0
	}
	o.answer["pack-use"] = func(args []string) (string, int) {
		doc := map[string]any{
			"command":        "pack-use",
			"status":         "PREVIEW",
			"workspace_root": argAfter(args, "--workspace"),
			"rule_pack":      argAfter(args, "--rule-pack"),
			"after":          map[string]any{"profiles": []string{argAfter(args, "--profile")}, "rule_pack": argAfter(args, "--rule-pack")},
			"actions":        []map[string]string{{"path": "standards.json", "action": "update"}},
			"changed_paths":  []string{"standards.json"},
		}
		if contains(args, "--apply") {
			doc["status"] = "APPLIED"
		}
		return mustJSON(doc), 0
	}
	o.answer["validate"] = func(args []string) (string, int) {
		return `{"command":"validate","status":"OK"}`, 0
	}
	o.answer["doctor"] = func(args []string) (string, int) {
		return `{"command":"doctor","status":"OK"}`, 0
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
			repo := args[len(args)-1]
			os.MkdirAll(filepath.Dir(route.ResolverPath(route.PluginRoot(repo))), 0o755)
			os.WriteFile(filepath.Join(route.PluginRoot(repo), "standards-catalog.json"), []byte(`{"plugin_version":"2.0.0"}`), 0o644)
			os.WriteFile(route.ResolverPath(route.PluginRoot(repo)), []byte("#"), 0o644)
			return route.CommandResult{}, nil
		}
		if len(args) > 2 && args[0] == "-C" && args[2] == "checkout" && !isRealRepo(args[1]) {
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
	case "standards.py":
		o.resolvers = append(o.resolvers, call{script, rest, extraEnv})
		fn, ok := o.answer[rest[0]]
		if !ok {
			return route.CommandResult{Stdout: []byte(`{"status":"OK"}`)}, nil
		}
		out, exit := fn(rest)
		return route.CommandResult{Stdout: []byte(out), Exit: exit}, nil
	}
	o.t.Fatalf("unexpected command %s %v", name, args)
	return route.CommandResult{}, nil
}

func isRealRepo(dir string) bool {
	_, err := os.Stat(filepath.Join(dir, ".git"))
	return err == nil
}

func (o *orch) installPackDir(name, version string) {
	o.t.Helper()
	dir := filepath.Join(o.packsRoot, name)
	os.MkdirAll(dir, 0o755)
	os.WriteFile(filepath.Join(dir, "rule-pack.json"), []byte(`{"name":"`+name+`","version":"`+version+`"}`), 0o644)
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
	cfg := filepath.Join(o.home, route.HomeDirName, route.ConfigFileName)
	os.MkdirAll(filepath.Dir(cfg), 0o755)
	values, _ := route.LoadConfig(cfg)
	values[route.PackSourceKey(name)] = url
	if err := route.SaveConfig(cfg, values); err != nil {
		o.t.Fatal(err)
	}
}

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

func TestPackAddReadsNameAndGuardsReplacement(t *testing.T) {
	o := newOrch(t)
	_, url, _ := gitSource(t, "demo", "1.0.0", "1.1.0")
	if code := o.main("pack", "add", url); code != 0 {
		t.Fatalf("add: %d %s", code, o.stdout.String())
	}
	doc := o.json(t)
	if doc["status"] != "ADDED" || doc["pack"] != "demo" || doc["source"] != url || doc["latest_version"] != "1.1.0" {
		t.Fatalf("add output %v", doc)
	}
	cfg := filepath.Join(o.home, route.HomeDirName, route.ConfigFileName)
	if values, _ := route.LoadConfig(cfg); values["packs.demo.source"] != url {
		t.Fatalf("config %v", values)
	}
	if _, err := os.Stat(filepath.Join(o.home, route.HomeDirName, "cache", "packs", "demo.git")); err != nil {
		t.Fatalf("mirror missing: %v", err)
	}
	if code := o.main("pack", "add", url); code != 0 || o.json(t)["status"] != "UNCHANGED" {
		t.Fatalf("re-add same source: %d %s", code, o.stdout.String())
	}
	_, other, _ := gitSource(t, "demo", "2.0.0")
	if code := o.main("pack", "add", other); code != route.ExitError {
		t.Fatalf("conflict must fail: %d", code)
	}
	if c, next := o.errorJSON(t); c != string(route.CodePackSourceConflict) || !strings.HasSuffix(next, "--replace") {
		t.Fatalf("conflict: %s %s", c, next)
	}
	if code := o.main("pack", "add", other, "--replace"); code != 0 || o.json(t)["latest_version"] != "2.0.0" {
		t.Fatalf("replace: %d %s", code, o.stdout.String())
	}
}

func TestPackInstallAndUpdateSingleVersion(t *testing.T) {
	o := newOrch(t)
	dir, url, commits := gitSource(t, "demo", "1.0.0")
	o.addPackSource("demo", url)

	if code := o.main("pack", "install", "demo"); code != 0 {
		t.Fatalf("install: %d %s", code, o.stdout.String())
	}
	doc := o.json(t)
	target := filepath.Join(o.packsRoot, "demo")
	if doc["status"] != "INSTALLED" || doc["version"] != "1.0.0" || doc["revision"] != commits["1.0.0"] || doc["target_path"] != target {
		t.Fatalf("install doc: %v", doc)
	}
	// Re-installing same commit reports UP_TO_DATE
	if code := o.main("pack", "install", "demo"); code != 0 || o.json(t)["status"] != "UP_TO_DATE" {
		t.Fatalf("expected UP_TO_DATE: %d %s", code, o.stdout.String())
	}

	// Add a newer tag and run `pack update` (no args -> updates all registered packs)
	os.WriteFile(filepath.Join(dir, "rule-pack.json"), []byte(`{"name":"demo","version":"1.2.0"}`), 0o644)
	exec.Command("git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-C", dir, "add", "--all").Run()
	exec.Command("git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-C", dir, "commit", "--quiet", "-m", "1.2.0").Run()
	exec.Command("git", "-C", dir, "tag", "v1.2.0").Run()
	newCommitBytes, _ := exec.Command("git", "-C", dir, "rev-parse", "HEAD").Output()
	newCommit := strings.TrimSpace(string(newCommitBytes))

	if code := o.main("pack", "update"); code != 0 {
		t.Fatalf("pack update: %d %s", code, o.stdout.String())
	}
	updateDoc := o.json(t)
	if updateDoc["status"] != "UPDATED" {
		t.Fatalf("expected UPDATED: %v", updateDoc)
	}
	if m := readPackManifest(target); m == nil || m.Version != "1.2.0" {
		t.Fatalf("expected updated manifest 1.2.0, got %+v", m)
	}
	if head, err := o.app.gitHead(target); err != nil || head != newCommit {
		t.Fatalf("expected HEAD %s, got %s (%v)", newCommit, head, err)
	}
	// Running `pack update demo` again reports UP_TO_DATE
	if code := o.main("pack", "update", "demo"); code != 0 || o.json(t)["status"] != "UP_TO_DATE" {
		t.Fatalf("expected UP_TO_DATE: %d %s", code, o.stdout.String())
	}
}

func TestPackInstallRejectsCoreTooOldAndMissingSource(t *testing.T) {
	o := newOrch(t)
	if code := o.main("pack", "install", "demo"); code != route.ExitError {
		t.Fatalf("missing source exit %d", code)
	}
	if c, next := o.errorJSON(t); c != string(route.CodePackSourceMissing) || !strings.HasPrefix(next, "idevstd pack add ") {
		t.Fatalf("%s %s", c, next)
	}

	_, url, _ := gitSource(t, "demo", "1.0.0")
	o.addPackSource("demo", url)
	o.answer["validate"] = func([]string) (string, int) {
		return `{"status":"FAIL","errors":[{"code":"RULE_PACK_CORE_TOO_OLD","message":"too old"}]}`, 2
	}
	if code := o.main("pack", "install", "demo"); code != route.ExitError {
		t.Fatalf("core too old exit %d", code)
	}
	if c, next := o.errorJSON(t); c != "RULE_PACK_CORE_TOO_OLD" || next != "idevstd update" {
		t.Fatalf("%s %s", c, next)
	}
	if _, err := os.Stat(filepath.Join(o.packsRoot, "demo")); !os.IsNotExist(err) {
		t.Fatal("failed validation must not leave pack installed")
	}
}

func TestPackListShowsSourcesAndInstalledVersion(t *testing.T) {
	o := newOrch(t)
	o.addPackSource("demo", "git@example.invalid:g/demo.git")
	o.installPackDir("demo", "1.2.0")
	o.installPackDir("local", "0.1.0")
	if code := o.main("pack", "list"); code != 0 {
		t.Fatalf("list: %d %s", code, o.stdout.String())
	}
	var out struct {
		PacksRoot string `json:"packs_root"`
		Packs     []struct {
			Name      string `json:"name"`
			Source    string `json:"source"`
			Installed bool   `json:"installed"`
			Version   string `json:"version"`
		} `json:"packs"`
	}
	if err := json.Unmarshal(o.stdout.Bytes(), &out); err != nil {
		t.Fatalf("bad json: %v", err)
	}
	if len(out.Packs) != 2 || out.Packs[0].Name != "demo" || !out.Packs[0].Installed || out.Packs[0].Version != "1.2.0" || out.Packs[1].Name != "local" {
		t.Fatalf("unexpected list: %+v", out)
	}
}

func TestPackUseCallsStandardsPackUse(t *testing.T) {
	o := newOrch(t)
	o.installPackDir("demo", "1.0.0")
	ws := t.TempDir()
	if code := o.main("pack", "use", "demo:backend", "--workspace", ws, "--yes"); code != 0 {
		t.Fatalf("pack use: %d %s %s", code, o.stdout.String(), o.stderr.String())
	}
	if len(o.resolvers) != 2 || o.resolvers[0].args[0] != "pack-use" {
		t.Fatalf("expected preview+apply pack-use, got %v", o.resolvers)
	}
	if argAfter(o.resolvers[0].args, "--rule-pack") != "demo" || !contains(o.resolvers[1].args, "--apply") {
		t.Fatalf("unexpected args: %v", o.resolvers)
	}
	if o.json(t)["status"] != "APPLIED" {
		t.Fatalf("stdout: %s", o.stdout.String())
	}
}

func TestPackInstallWaitsForLock(t *testing.T) {
	o := newOrch(t)
	_, url, _ := gitSource(t, "demo", "1.0.0")
	o.addPackSource("demo", url)
	client := &fetch.Client{Home: filepath.Join(o.home, route.HomeDirName), Getenv: o.app.Getenv}
	unlock, e := client.Lock(fetch.KindPack, "demo")
	if e != nil {
		t.Fatal(e)
	}
	if code := o.main("pack", "install", "demo"); code != route.ExitError {
		t.Fatalf("exit %d", code)
	}
	if c, _ := o.errorJSON(t); c != string(route.CodePackFetchFailed) {
		t.Fatalf("expected lock failure, got %s", c)
	}
	unlock()
	if code := o.main("pack", "install", "demo"); code != 0 {
		t.Fatalf("after unlock: %d %s", code, o.stdout.String())
	}
}

func TestCoreInstallFromSource(t *testing.T) {
	o := newOrch(t)
	_, url, commits := gitSource(t, "core", "2.1.0")
	tools, err := o.app.newTools("")
	if err != nil {
		t.Fatal(err)
	}
	if _, err := o.app.installCoreFromSource(tools, o.runtimeRoot); err == nil {
		t.Fatal("expected CodeCoreSourceMissing")
	}
	cfg := filepath.Join(o.home, route.HomeDirName, route.ConfigFileName)
	os.MkdirAll(filepath.Dir(cfg), 0o755)
	route.SaveConfig(cfg, map[string]string{route.CoreSourceKey: url})
	tools, err = o.app.newTools("")
	if err != nil {
		t.Fatal(err)
	}
	res, err := o.app.installCoreFromSource(tools, o.runtimeRoot)
	if err != nil {
		t.Fatalf("installCoreFromSource: %v", err)
	}
	if res.Status != "INSTALLED" || res.Release != "2.1.0" || res.Revision != commits["2.1.0"] {
		t.Fatalf("unexpected result: %+v", res)
	}
}
