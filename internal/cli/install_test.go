package cli

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"

	"github.com/inhere/idev-standards/internal/embedded"
	"github.com/inhere/idev-standards/internal/route"
)

const installRevision = "7f5866dc570818c840fc235517d0125a074c7786"

type installHarness struct {
	*harness
	doctorExit int
	doctorOut  string
	headRev    string
	gitFail    bool
}

func newInstallHarness(t *testing.T) *installHarness {
	t.Helper()
	ih := &installHarness{harness: newHarness(t), doctorExit: 0, doctorOut: `{"status":"OK"}`, headRev: "0000000000000000000000000000000000000000"}
	bundle := []byte("bundle bytes")
	sum := sha256.Sum256(bundle)
	ih.app.Embedded = func() ([]byte, embedded.Meta, bool) {
		return bundle, embedded.Meta{Release: "2.0.0", Revision: installRevision, BundleSHA256: hex.EncodeToString(sum[:])}, true
	}
	ih.app.LookPath = func(n string) (string, error) {
		if n == "python3" || n == "git" {
			return "/bin/" + n, nil
		}
		return "", errors.New("nf")
	}
	ih.app.Run = func(name string, args []string, extraEnv []string) (route.CommandResult, error) {
		ih.runs = append(ih.runs, call{name, args, extraEnv})
		if name == "git" {
			if ih.gitFail {
				return route.CommandResult{Exit: 128, Stderr: []byte("fatal: git failed")}, nil
			}
			if len(args) >= 3 && args[0] == "clone" {
				// Simulate clone creating the staged repo directory.
				repo := args[len(args)-1]
				os.MkdirAll(filepath.Join(repo, "plugins", "inhere-dev-standards", "skills", "inhere-load-standards", "scripts"), 0o755)
				os.WriteFile(filepath.Join(repo, "plugins", "inhere-dev-standards", "standards-catalog.json"), []byte(`{"plugin_version":"2.0.0"}`), 0o644)
				os.WriteFile(filepath.Join(repo, "plugins", "inhere-dev-standards", "skills", "inhere-load-standards", "scripts", "standards.py"), []byte("#"), 0o644)
				return route.CommandResult{}, nil
			}
			if len(args) >= 4 && args[2] == "rev-parse" && args[3] == "HEAD" {
				return route.CommandResult{Stdout: []byte(ih.headRev + "\n")}, nil
			}
			return route.CommandResult{}, nil
		}
		return route.CommandResult{Stdout: []byte(ih.doctorOut), Exit: ih.doctorExit}, nil
	}
	t.Cleanup(func() {
		installRemoveAll = removeTree
		replaceDirWarn = func(format string, args ...any) {}
	})
	return ih
}

func (ih *installHarness) stagingLeft(t *testing.T) []string {
	t.Helper()
	left, _ := filepath.Glob(filepath.Join(filepath.Dir(ih.runtimeRoot), ".runtime-new-*"))
	return left
}

func TestInstallWithoutEmbeddedRuntime(t *testing.T) {
	for _, hook := range []func() ([]byte, embedded.Meta, bool){nil, func() ([]byte, embedded.Meta, bool) { return nil, embedded.Meta{}, false }} {
		ih := newInstallHarness(t)
		ih.app.Embedded = hook
		if code := ih.app.Main([]string{"install"}); code != route.ExitError || ih.errorCode(t) != string(route.CodeInstallBundleUnavailable) {
			t.Fatalf("no bundle: %d %s", code, ih.stdout.String())
		}
	}
}

func TestInstallRejectsCorruptBundle(t *testing.T) {
	ih := newInstallHarness(t)
	ih.app.Embedded = func() ([]byte, embedded.Meta, bool) {
		return []byte("tampered"), embedded.Meta{Release: "2.0.0", Revision: installRevision, BundleSHA256: "00"}, true
	}
	if code := ih.app.Main([]string{"install"}); code != route.ExitError || ih.errorCode(t) != string(route.CodeInstallBundleCorrupt) {
		t.Fatalf("corrupt: %d %s", code, ih.stdout.String())
	}
}

func TestInstallArgumentRules(t *testing.T) {
	for _, args := range [][]string{{"install", "--release", "2.0.0"}, {"install", "--bogus"}, {"install", "extra"}} {
		ih := newInstallHarness(t)
		if code := ih.app.Main(args); code != 2 || !strings.Contains(ih.stderr.String(), "usage:") {
			t.Fatalf("%v: expected exit 2 usage, got %d %q", args, code, ih.stderr.String())
		}
	}
}

func TestInstallEmbeddedValidatesAndReplacesRuntime(t *testing.T) {
	ih := newInstallHarness(t)
	if code := ih.app.Main([]string{"install"}); code != 0 {
		t.Fatalf("install: %d %s", code, ih.stdout.String())
	}
	var out installedCore
	if err := json.Unmarshal(ih.stdout.Bytes(), &out); err != nil {
		t.Fatalf("bad json: %v %q", err, ih.stdout.String())
	}
	if out.Status != "INSTALLED" || out.Release != "2.0.0" || out.Revision != installRevision || out.TargetPath != ih.runtimeRoot {
		t.Fatalf("unexpected output: %+v", out)
	}
	if _, err := os.Stat(filepath.Join(route.PluginRoot(ih.runtimeRoot), "standards-catalog.json")); err != nil {
		t.Fatalf("installed runtime missing catalog: %v", err)
	}
	if left := ih.stagingLeft(t); len(left) != 0 {
		t.Fatalf("staging leftover: %v", left)
	}
	sawDoctor := false
	for _, r := range ih.runs {
		if r.name == "python3" && strings.Contains(joined(r), "doctor --consumer --standards-root ") {
			sawDoctor = true
		}
	}
	if !sawDoctor {
		t.Fatalf("expected doctor --consumer check, runs=%v", ih.runs)
	}
}

func TestInstallEmbeddedAlreadyInstalledSkipsReplace(t *testing.T) {
	ih := newInstallHarness(t)
	ih.headRev = installRevision
	if code := ih.app.Main([]string{"install"}); code != 0 {
		t.Fatalf("install: %d %s", code, ih.stdout.String())
	}
	var out installedCore
	json.Unmarshal(ih.stdout.Bytes(), &out)
	if out.Status != "ALREADY_INSTALLED" || out.Revision != installRevision {
		t.Fatalf("expected ALREADY_INSTALLED, got %+v", out)
	}
	for _, r := range ih.runs {
		if r.name == "git" && len(r.args) > 0 && r.args[0] == "clone" {
			t.Fatalf("must not clone when already installed: %v", ih.runs)
		}
	}
}

func TestInstallEmbeddedDoctorFailureKeepsExistingRuntime(t *testing.T) {
	ih := newInstallHarness(t)
	marker := filepath.Join(ih.runtimeRoot, "keep-me")
	os.WriteFile(marker, []byte("ok"), 0o644)
	ih.doctorExit = 2
	ih.doctorOut = `{"error":"BAD_RUNTIME"}`
	if code := ih.app.Main([]string{"install"}); code != route.ExitError || ih.errorCode(t) != string(route.CodeInstallStagingFailed) {
		t.Fatalf("doctor fail: %d %s", code, ih.stdout.String())
	}
	if _, err := os.Stat(marker); err != nil {
		t.Fatal("existing runtime must remain intact when doctor fails")
	}
	if left := ih.stagingLeft(t); len(left) != 0 {
		t.Fatalf("staging leftover: %v", left)
	}
}

func TestInstallFromRepoUsesHeadAndValidates(t *testing.T) {
	ih := newInstallHarness(t)
	repoDir := t.TempDir()
	run := func(args ...string) string {
		cmd := exec.Command("git", append([]string{"-c", "user.name=t", "-c", "user.email=t@example.invalid", "-C", repoDir}, args...)...)
		out, err := cmd.CombinedOutput()
		if err != nil {
			t.Fatalf("git %v: %v %s", args, err, out)
		}
		return strings.TrimSpace(string(out))
	}
	run("init", "--quiet")
	os.WriteFile(filepath.Join(repoDir, "README.md"), []byte("hi"), 0o644)
	run("add", ".")
	run("commit", "--quiet", "-m", "init")
	head := run("rev-parse", "HEAD")

	// Route real git rev-parse for the repoDir lookup
	baseRun := ih.app.Run
	ih.app.Run = func(name string, args []string, env []string) (route.CommandResult, error) {
		if name == "git" && len(args) >= 4 && args[1] == repoDir && args[2] == "rev-parse" {
			return route.CommandResult{Stdout: []byte(head + "\n")}, nil
		}
		return baseRun(name, args, env)
	}

	if code := ih.app.Main([]string{"install", "--from", repoDir}); code != 0 {
		t.Fatalf("install --from: %d %s", code, ih.stdout.String())
	}
	var out installedCore
	json.Unmarshal(ih.stdout.Bytes(), &out)
	if out.Status != "INSTALLED" || out.Revision != head || out.Release != "2.0.0" {
		t.Fatalf("unexpected output: %+v", out)
	}
}

func TestReplaceDirCreatesSwapsAndWarnsOnCleanupFailure(t *testing.T) {
	parent := t.TempDir()
	staged := filepath.Join(parent, "staged-1")
	os.MkdirAll(staged, 0o755)
	os.WriteFile(filepath.Join(staged, "v"), []byte("v1"), 0o644)

	// Target does not exist -> direct rename
	if err := replaceDir(parent, "runtime", staged); err != nil {
		t.Fatalf("initial replaceDir: %v", err)
	}
	got, _ := os.ReadFile(filepath.Join(parent, "runtime", "v"))
	if string(got) != "v1" {
		t.Fatalf("got %q want v1", got)
	}

	// Target exists -> backup swap + remove
	staged2 := filepath.Join(parent, "staged-2")
	os.MkdirAll(staged2, 0o755)
	os.WriteFile(filepath.Join(staged2, "v"), []byte("v2"), 0o644)
	if err := replaceDir(parent, "runtime", staged2); err != nil {
		t.Fatalf("swap replaceDir: %v", err)
	}
	got, _ = os.ReadFile(filepath.Join(parent, "runtime", "v"))
	if string(got) != "v2" {
		t.Fatalf("got %q want v2", got)
	}

	// Backup cleanup failure only warns and does not fail swap
	staged3 := filepath.Join(parent, "staged-3")
	os.MkdirAll(staged3, 0o755)
	os.WriteFile(filepath.Join(staged3, "v"), []byte("v3"), 0o644)
	installRemoveAll = func(string) error { return errors.New("locked") }
	warned := ""
	replaceDirWarn = func(format string, args ...any) { warned = format }
	t.Cleanup(func() {
		installRemoveAll = removeTree
		replaceDirWarn = func(string, ...any) {}
	})
	if err := replaceDir(parent, "runtime", staged3); err != nil {
		t.Fatalf("swap with cleanup error must succeed: %v", err)
	}
	if warned == "" {
		t.Fatal("expected backup cleanup warning")
	}
}

func TestRemoveTreeHandlesReadOnlyEntries(t *testing.T) {
	dir := filepath.Join(t.TempDir(), "staging")
	objects := filepath.Join(dir, "repo", ".git", "objects", "ab")
	if err := os.MkdirAll(objects, 0o755); err != nil {
		t.Fatal(err)
	}
	file := filepath.Join(objects, "cdef")
	os.WriteFile(file, []byte("x"), 0o444)
	os.Chmod(objects, 0o555)
	if err := removeTree(dir); err != nil {
		t.Fatalf("removeTree: %v", err)
	}
	if _, err := os.Stat(dir); !os.IsNotExist(err) {
		t.Fatalf("dir still exists: %v", err)
	}
}
