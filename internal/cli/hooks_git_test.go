package cli

import (
	"bytes"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"testing"

	"github.com/inhere/idev-standards/internal/route"
)

func gitEnv() []string {
	var env []string
	for _, e := range os.Environ() {
		if strings.HasPrefix(e, "GIT_DIR=") || strings.HasPrefix(e, "GIT_WORK_TREE=") || strings.HasPrefix(e, "GIT_INDEX_FILE=") {
			continue
		}
		env = append(env, e)
	}
	return append(env, "GIT_CONFIG_NOSYSTEM=1", "GIT_AUTHOR_NAME=t", "GIT_AUTHOR_EMAIL=t@example.invalid",
		"GIT_COMMITTER_NAME=t", "GIT_COMMITTER_EMAIL=t@example.invalid")
}

func runGit(t *testing.T, dir string, args ...string) {
	t.Helper()
	cmd := exec.Command("git", append([]string{"-C", dir, "-c", "protocol.file.allow=always"}, args...)...)
	cmd.Env = gitEnv()
	if out, err := cmd.CombinedOutput(); err != nil {
		t.Fatalf("git %v: %v\n%s", args, err, out)
	}
}

func newGitRepo(t *testing.T) string {
	t.Helper()
	if _, err := exec.LookPath("git"); err != nil {
		t.Skip("git not available")
	}
	dir := t.TempDir()
	runGit(t, dir, "init", "-q")
	runGit(t, dir, "config", "user.name", "t")
	runGit(t, dir, "config", "user.email", "t@example.invalid")
	runGit(t, dir, "commit", "-q", "--allow-empty", "-m", "init")
	return dir
}

// gitApp wires the harness app to a real git runner.
func gitApp(t *testing.T) *harness {
	h := newHarness(t)
	h.app.Run = func(name string, args []string, extra []string) (route.CommandResult, error) {
		cmd := exec.Command(name, args...)
		cmd.Env = append(gitEnv(), extra...)
		var so, se bytes.Buffer
		cmd.Stdout, cmd.Stderr = &so, &se
		err := cmd.Run()
		res := route.CommandResult{Stdout: so.Bytes(), Stderr: se.Bytes()}
		if ee, ok := err.(*exec.ExitError); ok {
			res.Exit = ee.ExitCode()
			return res, nil
		}
		return res, err
	}
	return h
}

func assertHooks(t *testing.T, dir string) {
	t.Helper()
	for _, n := range []string{"pre-commit", "commit-msg"} {
		p := filepath.Join(dir, n)
		data, err := os.ReadFile(p)
		if err != nil {
			t.Fatalf("%s missing: %v", n, err)
		}
		lines := strings.Split(string(data), "\n")
		if lines[0] != "#!/bin/sh" || lines[1] != "# idevstd-managed" || !strings.HasSuffix(string(data), "exit 0\n") || strings.Contains(string(data), "\r") {
			t.Fatalf("%s content wrong:\n%s", n, data)
		}
		if runtime.GOOS != "windows" {
			if st, _ := os.Stat(p); st.Mode().Perm() != 0o755 {
				t.Fatalf("%s mode %v", n, st.Mode())
			}
		}
	}
}

func TestHooksGitPlainRepo(t *testing.T) {
	repo := newGitRepo(t)
	h := gitApp(t)
	if code := h.app.Main([]string{"hooks", "install", "--git", "--workspace", repo}); code != 0 {
		t.Fatalf("exit %d %s %s", code, h.stdout.String(), h.stderr.String())
	}
	assertHooks(t, filepath.Join(repo, ".git", "hooks"))
	data, _ := os.ReadFile(filepath.Join(repo, ".git", "hooks", "pre-commit"))
	if !strings.Contains(string(data), "\nidevstd lint --staged\n") {
		t.Fatalf("pre-commit lint line: %s", data)
	}
	data, _ = os.ReadFile(filepath.Join(repo, ".git", "hooks", "commit-msg"))
	if !strings.Contains(string(data), "\nidevstd lint --commit-msg-file \"$1\"\n") {
		t.Fatalf("commit-msg lint line: %s", data)
	}
	h.stdout.Reset()
	h.app.Main([]string{"hooks", "check", "--git", "--workspace", repo})
	if strings.Count(h.stdout.String(), "installed (managed)") != 2 {
		t.Fatalf("check: %s", h.stdout.String())
	}
}

func TestHooksGitWorkspaceSubdirAndAllowLocal(t *testing.T) {
	repo := newGitRepo(t)
	sub := filepath.Join(repo, "a", "b")
	os.MkdirAll(sub, 0o755)
	h := gitApp(t)
	if code := h.app.Main([]string{"hooks", "install", "--git", "--allow-local-commands", "--workspace", sub}); code != 0 {
		t.Fatalf("exit %d %s", code, h.stdout.String())
	}
	assertHooks(t, filepath.Join(repo, ".git", "hooks"))
	for n, want := range map[string]string{"pre-commit": "\nidevstd lint --staged --allow-local-commands\n", "commit-msg": "\nidevstd lint --commit-msg-file \"$1\" --allow-local-commands\n"} {
		data, _ := os.ReadFile(filepath.Join(repo, ".git", "hooks", n))
		if !strings.Contains(string(data), want) {
			t.Fatalf("%s: %s", n, data)
		}
	}
}

func TestHooksGitWorktree(t *testing.T) {
	repo := newGitRepo(t)
	wt := filepath.Join(t.TempDir(), "wt")
	runGit(t, repo, "worktree", "add", "-q", wt)
	h := gitApp(t)
	if code := h.app.Main([]string{"hooks", "install", "--git", "--workspace", wt}); code != 0 {
		t.Fatalf("exit %d %s", code, h.stdout.String())
	}
	assertHooks(t, filepath.Join(repo, ".git", "hooks"))
}

func TestHooksGitSubmodule(t *testing.T) {
	inner := newGitRepo(t)
	outer := newGitRepo(t)
	runGit(t, outer, "submodule", "add", "-q", inner, "sm")
	sm := filepath.Join(outer, "sm")
	if st, err := os.Stat(filepath.Join(sm, ".git")); err != nil || st.IsDir() {
		t.Fatalf("submodule .git must be a file: %v", err)
	}
	h := gitApp(t)
	if code := h.app.Main([]string{"hooks", "install", "--git", "--workspace", sm}); code != 0 {
		t.Fatalf("exit %d %s", code, h.stdout.String())
	}
	assertHooks(t, filepath.Join(outer, ".git", "modules", "sm", "hooks"))
}

func TestHooksGitHooksPathAndForeignHookOnlyPrint(t *testing.T) {
	repo := newGitRepo(t)
	h := gitApp(t)
	runGit(t, repo, "config", "core.hooksPath", "myhooks")
	if code := h.app.Main([]string{"hooks", "install", "--git", "--workspace", repo}); code != 0 {
		t.Fatalf("exit %d", code)
	}
	if !strings.Contains(h.stdout.String(), "core.hooksPath") || !strings.Contains(h.stdout.String(), "idevstd lint --staged") {
		t.Fatalf("snippet expected: %s", h.stdout.String())
	}
	for _, d := range []string{filepath.Join(repo, "myhooks"), filepath.Join(repo, ".git", "hooks", "pre-commit")} {
		if _, err := os.Stat(d); err == nil {
			t.Fatalf("%s must not be written", d)
		}
	}

	repo2 := newGitRepo(t)
	foreign := filepath.Join(repo2, ".git", "hooks", "commit-msg")
	os.MkdirAll(filepath.Dir(foreign), 0o755)
	os.WriteFile(foreign, []byte("#!/bin/sh\necho mine\n"), 0o755)
	h.stdout.Reset()
	if code := h.app.Main([]string{"hooks", "install", "--git", "--workspace", repo2}); code != 0 {
		t.Fatalf("exit %d", code)
	}
	data, _ := os.ReadFile(foreign)
	if string(data) != "#!/bin/sh\necho mine\n" || !strings.Contains(h.stdout.String(), "not managed") {
		t.Fatalf("foreign hook touched or no snippet: %s", h.stdout.String())
	}
	if _, err := os.Stat(filepath.Join(repo2, ".git", "hooks", "pre-commit")); err == nil {
		t.Fatal("pre-commit must not be written when a foreign hook blocks")
	}
}

func TestHooksGitUninstallOnlyManaged(t *testing.T) {
	repo := newGitRepo(t)
	h := gitApp(t)
	h.app.Main([]string{"hooks", "install", "--git", "--workspace", repo})
	cm := filepath.Join(repo, ".git", "hooks", "commit-msg")
	os.WriteFile(cm, []byte("#!/bin/sh\necho mine\n"), 0o755)
	if code := h.app.Main([]string{"hooks", "uninstall", "--git", "--workspace", repo}); code != 0 {
		t.Fatalf("exit %d", code)
	}
	if _, err := os.Stat(filepath.Join(repo, ".git", "hooks", "pre-commit")); err == nil {
		t.Fatal("managed pre-commit must be removed")
	}
	if _, err := os.Stat(cm); err != nil {
		t.Fatal("foreign commit-msg must be kept")
	}
}

func TestHooksGitAgentConflictIsUsageError(t *testing.T) {
	repo := newGitRepo(t)
	h := gitApp(t)
	if code := h.app.Main([]string{"hooks", "install", "--git", "--agent", "claude", "--workspace", repo}); code != 2 {
		t.Fatalf("want usage exit 2, got %d", code)
	}
	if _, err := os.Stat(filepath.Join(repo, ".git", "hooks", "pre-commit")); err == nil {
		t.Fatal("nothing may be written")
	}
}

func TestHooksGitScriptExitCodes(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("needs sh")
	}
	repo := newGitRepo(t)
	h := gitApp(t)
	h.app.Main([]string{"hooks", "install", "--git", "--workspace", repo})
	bin := t.TempDir()
	stub := filepath.Join(bin, "idevstd")
	os.WriteFile(stub, []byte("#!/bin/sh\necho \"$@\" > \"$STUB_ARGS\"\nexit $STUB_RC\n"), 0o755)
	argsFile := filepath.Join(bin, "args")
	for _, hook := range []string{"pre-commit", "commit-msg"} {
		for rc, wantExit := range map[string]int{"0": 0, "1": 1, "2": 0} {
			cmd := exec.Command("/bin/sh", filepath.Join(repo, ".git", "hooks", hook), "MSGFILE")
			cmd.Env = append(os.Environ(), "PATH="+bin+string(os.PathListSeparator)+os.Getenv("PATH"), "STUB_RC="+rc, "STUB_ARGS="+argsFile)
			err := cmd.Run()
			got := 0
			if ee, ok := err.(*exec.ExitError); ok {
				got = ee.ExitCode()
			} else if err != nil {
				t.Fatal(err)
			}
			if got != wantExit {
				t.Fatalf("%s rc=%s: exit %d want %d", hook, rc, got, wantExit)
			}
		}
	}
	data, _ := os.ReadFile(argsFile)
	if strings.TrimSpace(string(data)) != "lint --commit-msg-file MSGFILE" {
		t.Fatalf("commit-msg args: %q", data)
	}
	// idevstd absent from PATH: allowed.
	cmd := exec.Command("/bin/sh", filepath.Join(repo, ".git", "hooks", "pre-commit"))
	cmd.Env = []string{"PATH=/nonexistent"}
	if err := cmd.Run(); err != nil {
		t.Fatalf("missing idevstd must allow: %v", err)
	}
}
