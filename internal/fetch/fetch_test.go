package fetch

import (
	"bytes"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/inhere/idev-standards/internal/route"
)

// isolateGit keeps the developer's Git configuration out of the tests.
func isolateGit(t *testing.T) {
	t.Helper()
	t.Setenv("HOME", t.TempDir())
	t.Setenv("USERPROFILE", t.TempDir())
	t.Setenv("GIT_CONFIG_GLOBAL", os.DevNull)
	t.Setenv("GIT_CONFIG_NOSYSTEM", "1")
}

func realGit(t *testing.T, dir string, args ...string) string {
	t.Helper()
	cmd := exec.Command("git", append([]string{"-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "init.defaultBranch=main", "-C", dir}, args...)...)
	out, err := cmd.CombinedOutput()
	if err != nil {
		t.Fatalf("git %v: %v\n%s", args, err, out)
	}
	return strings.TrimSpace(string(out))
}

// sourceRepo creates a repository with one commit and tag per version
// (v<version> annotated for the first, lightweight for the others).
func sourceRepo(t *testing.T, versions ...string) (dir, url string, commits map[string]string) {
	t.Helper()
	dir = t.TempDir()
	realGit(t, dir, "init", "--quiet")
	commits = map[string]string{}
	for i, v := range versions {
		if err := os.WriteFile(filepath.Join(dir, "rule-pack.json"), []byte(`{"name":"demo","version":"`+v+`"}`), 0o644); err != nil {
			t.Fatal(err)
		}
		realGit(t, dir, "add", "--all")
		realGit(t, dir, "commit", "--quiet", "-m", v)
		if i == 0 {
			realGit(t, dir, "tag", "-a", "-m", v, "v"+v)
		} else {
			realGit(t, dir, "tag", "v"+v)
		}
		commits[v] = realGit(t, dir, "rev-parse", "HEAD")
	}
	return dir, "file://" + filepath.ToSlash(dir), commits
}

type recorded struct {
	args []string
	env  []string
}

// testClient runs the real git and records each call.
func testClient(t *testing.T) (*Client, *[]recorded) {
	t.Helper()
	isolateGit(t)
	var calls []recorded
	home := t.TempDir()
	c := &Client{
		Home:   home,
		Getenv: func(string) string { return "" },
		Run: func(name string, args []string, extraEnv []string) (route.CommandResult, error) {
			calls = append(calls, recorded{args, extraEnv})
			cmd := exec.Command(name, args...)
			cmd.Env = append(os.Environ(), extraEnv...)
			var out, errb bytes.Buffer
			cmd.Stdout, cmd.Stderr = &out, &errb
			res := route.CommandResult{}
			err := cmd.Run()
			res.Stdout, res.Stderr = out.Bytes(), errb.Bytes()
			if ee, ok := err.(*exec.ExitError); ok {
				res.Exit = ee.ExitCode()
				err = nil
			}
			return res, err
		},
	}
	return c, &calls
}

func TestGitEnvIsNonInteractive(t *testing.T) {
	c := &Client{Getenv: func(string) string { return "" }}
	env := strings.Join(c.GitEnv(), "\n")
	for _, want := range []string{"GIT_TERMINAL_PROMPT=0", "GIT_SSH_COMMAND=ssh -o BatchMode=yes"} {
		if !strings.Contains(env, want) {
			t.Fatalf("env %q lacks %q", env, want)
		}
	}
	c.Getenv = func(k string) string {
		if k == "GIT_SSH_COMMAND" {
			return "ssh -i /k"
		}
		return ""
	}
	if got := strings.Join(c.GitEnv(), "\n"); !strings.Contains(got, "GIT_SSH_COMMAND=ssh -i /k -o BatchMode=yes") {
		t.Fatalf("an existing GIT_SSH_COMMAND must be extended, not replaced: %q", got)
	}
}

func TestAccessCheckHints(t *testing.T) {
	for source, want := range map[string]string{
		"git@example.invalid:group/rules.git":        "ssh -T git@example.invalid",
		"ssh://git@example.invalid:2222/group/r.git": "ssh -T git@example.invalid",
		"https://example.invalid/group/rules.git":    "git ls-remote https://example.invalid/group/rules.git",
		"file:///srv/rules.git":                      "git ls-remote file:///srv/rules.git",
		"/srv/rules.git":                             "git ls-remote /srv/rules.git",
	} {
		if got := AccessCheck(source); !strings.HasPrefix(got, want) {
			t.Errorf("AccessCheck(%q) = %q, want prefix %q", source, got, want)
		}
	}
}

func TestParseLsRemotePeelsAnnotatedTags(t *testing.T) {
	out := "aaa\trefs/tags/v1.0.0\nbbb\trefs/tags/v1.0.0^{}\nccc\trefs/tags/v1.1.0\nddd\trefs/tags/latest\neee\trefs/heads/main\n"
	tags := parseLsRemote([]byte(out))
	if len(tags) != 2 || tags[0].Commit != "bbb" || tags[1].Commit != "ccc" {
		t.Fatalf("tags %+v", tags)
	}
	best, ok := Highest(tags)
	if !ok || best.Version != "1.1.0" {
		t.Fatalf("highest %+v", best)
	}
}

func TestSyncMirrorServesTagsOfflineAndStagesADetachedCleanClone(t *testing.T) {
	src, url, commits := sourceRepo(t, "1.0.0", "1.1.0")
	c, calls := testClient(t)
	mirror := c.MirrorDir(KindPack, "demo")
	if want := filepath.Join(c.Home, "cache", "packs", "demo.git"); mirror != want {
		t.Fatalf("mirror %s want %s", mirror, want)
	}
	if e := c.Sync(mirror, url); e != nil {
		t.Fatal(e)
	}
	// Move the source away: everything below must work from the mirror alone.
	if err := os.Rename(src, src+".gone"); err != nil {
		t.Fatal(err)
	}
	before := len(*calls)
	tag, ok, err := c.LocalTag(mirror, "1.0.0")
	if err != nil || !ok || tag.Name != "v1.0.0" || tag.Commit != commits["1.0.0"] {
		t.Fatalf("annotated tag must peel to its commit: %+v %v %v", tag, ok, err)
	}
	tags, _ := c.LocalTags(mirror)
	if best, _ := Highest(tags); best.Commit != commits["1.1.0"] {
		t.Fatalf("highest %+v", best)
	}
	for _, call := range (*calls)[before:] {
		if len(call.args) > 2 && (call.args[2] == "fetch" || call.args[2] == "ls-remote") {
			t.Fatalf("a tag already in the mirror must not touch the network: %v", call.args)
		}
	}
	raw, err := c.Show(mirror, tag.Commit, "rule-pack.json")
	if err != nil || !strings.Contains(string(raw), `"1.0.0"`) {
		t.Fatalf("show: %q %v", raw, err)
	}

	repo := filepath.Join(t.TempDir(), "repo")
	if err := c.Stage(mirror, tag.Commit, repo); err != nil {
		t.Fatal(err)
	}
	if head := realGit(t, repo, "rev-parse", "HEAD"); head != tag.Commit {
		t.Fatalf("HEAD %s want %s", head, tag.Commit)
	}
	if out, err := exec.Command("git", "-C", repo, "symbolic-ref", "-q", "HEAD").Output(); err == nil {
		t.Fatalf("staging clone must be detached, on %q", out)
	}
	if st := realGit(t, repo, "status", "--porcelain"); st != "" {
		t.Fatalf("staging clone must be clean: %q", st)
	}
	if _, err := os.Stat(filepath.Join(repo, ".git", "objects", "info", "alternates")); err == nil {
		t.Fatal("staging clone must not borrow objects (alternates)")
	}
	for _, call := range *calls {
		joined := strings.Join(call.args, " ")
		if strings.Contains(joined, "--shared") || strings.Contains(joined, "--reference") {
			t.Fatalf("forbidden clone flag: %s", joined)
		}
		if call.args[0] == "clone" && !strings.Contains(joined, "--no-hardlinks") {
			t.Fatalf("clone must copy objects: %s", joined)
		}
	}
}

func TestEveryGitCallIsNonInteractive(t *testing.T) {
	_, url, _ := sourceRepo(t, "1.0.0")
	c, calls := testClient(t)
	if _, e := c.RemoteTags(url); e != nil {
		t.Fatal(e)
	}
	mirror := c.MirrorDir(KindCore, CoreName)
	if e := c.Sync(mirror, url); e != nil {
		t.Fatal(e)
	}
	c.LocalTags(mirror)
	for _, call := range *calls {
		env := strings.Join(call.env, "\n")
		if !strings.Contains(env, "GIT_TERMINAL_PROMPT=0") || !strings.Contains(env, "BatchMode=yes") {
			t.Fatalf("git %v ran without the non-interactive environment: %v", call.args, call.env)
		}
	}
}

func TestUnreachableSourceIsFetchFailedWithAnAccessCheck(t *testing.T) {
	c, _ := testClient(t)
	missing := "file://" + filepath.ToSlash(filepath.Join(t.TempDir(), "nope"))
	_, e := c.RemoteTags(missing)
	if e == nil || e.Code != route.CodePackFetchFailed || !strings.Contains(e.Next, "git ls-remote") {
		t.Fatalf("ls-remote failure: %+v", e)
	}
	e = c.Sync(c.MirrorDir(KindPack, "demo"), missing)
	if e == nil || e.Code != route.CodePackFetchFailed || e.Next == "" {
		t.Fatalf("sync failure: %+v", e)
	}
}

func TestLocalTagPrefersVPrefixAndIgnoresNonSemver(t *testing.T) {
	_, url, _ := sourceRepo(t, "1.0.0")
	c, _ := testClient(t)
	mirror := c.MirrorDir(KindPack, "demo")
	if e := c.Sync(mirror, url); e != nil {
		t.Fatal(e)
	}
	realGit(t, mirror, "tag", "1.0.0", "v1.0.0")
	realGit(t, mirror, "tag", "nightly", "v1.0.0")
	tag, ok, _ := c.LocalTag(mirror, "1.0.0")
	if !ok || tag.Name != "v1.0.0" {
		t.Fatalf("v-prefixed tag must win: %+v", tag)
	}
	if _, ok, _ := c.LocalTag(mirror, "2.0.0"); ok {
		t.Fatal("unknown version must not be found")
	}
	if tags, _ := c.LocalTags(mirror); len(tags) != 2 {
		t.Fatalf("non-SemVer tags must be ignored: %+v", tags)
	}
	if tags, err := c.LocalTags(filepath.Join(t.TempDir(), "absent.git")); tags != nil || err != nil {
		t.Fatalf("a missing mirror has no tags: %v %v", tags, err)
	}
}

func TestLockSerializesSameSourceAndReleases(t *testing.T) {
	c := &Client{Home: t.TempDir(), Getenv: func(string) string { return "" }, LockWait: 150 * time.Millisecond}
	if want := filepath.Join(c.Home, "locks", "packs-demo.lock"); c.LockPath(KindPack, "demo") != want {
		t.Fatalf("lock path %s want %s", c.LockPath(KindPack, "demo"), want)
	}
	unlock, e := c.Lock(KindPack, "demo")
	if e != nil {
		t.Fatal(e)
	}
	other, e := c.Lock(KindPack, "other")
	if e != nil {
		t.Fatalf("different sources must not block each other: %v", e)
	}
	other()
	if _, e := c.Lock(KindPack, "demo"); e == nil || e.Code != route.CodePackFetchFailed || e.Next == "" {
		t.Fatalf("second holder must time out with a recovery: %+v", e)
	}
	unlock()
	again, e := c.Lock(KindPack, "demo")
	if e != nil {
		t.Fatalf("lock must be free after unlock: %v", e)
	}
	again()
}
