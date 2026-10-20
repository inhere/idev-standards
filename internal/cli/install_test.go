package cli

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/inhere/idev-standards/internal/embedded"
	"github.com/inhere/idev-standards/internal/route"
)

const installRevision = "7f5866dc570818c840fc235517d0125a074c7786"

// installHarness wires a harness whose Run fakes git and the promotion
// preview; preview is the stdout/exit the fake promotion returns.
type installHarness struct {
	*harness
	preview     string
	previewExit int
	gitFail     bool
	runErr      error
}

func newInstallHarness(t *testing.T) *installHarness {
	t.Helper()
	ih := &installHarness{harness: newHarness(t), preview: `{"planned_result":"CREATED","staging_token":"tok123"}`}
	bundle := []byte("bundle bytes")
	sum := sha256.Sum256(bundle)
	ih.app.Embedded = func() ([]byte, embedded.Meta, bool) {
		return bundle, embedded.Meta{Release: "0.27.0", Revision: installRevision, BundleSHA256: hex.EncodeToString(sum[:])}, true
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
				return route.CommandResult{Exit: 128, Stderr: []byte("fatal: bad bundle")}, nil
			}
			return route.CommandResult{}, nil
		}
		if ih.runErr != nil {
			return route.CommandResult{}, ih.runErr
		}
		return route.CommandResult{Stdout: []byte(ih.preview), Exit: ih.previewExit}, nil
	}
	t.Cleanup(func() { installRemoveAll = removeTree })
	return ih
}

func (ih *installHarness) stagingLeft(t *testing.T) []string {
	t.Helper()
	left, _ := filepath.Glob(filepath.Join(ih.root, ".install-*"))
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
		return []byte("tampered"), embedded.Meta{Release: "0.27.0", Revision: installRevision, BundleSHA256: "00"}, true
	}
	if code := ih.app.Main([]string{"install"}); code != route.ExitError || ih.errorCode(t) != string(route.CodeInstallBundleCorrupt) {
		t.Fatalf("corrupt: %d %s", code, ih.stdout.String())
	}
}

func TestInstallArgumentRules(t *testing.T) {
	ih := newInstallHarness(t)
	if code := ih.app.Main([]string{"install", "--release", "0.27.0"}); code != route.ExitError || ih.errorCode(t) != string(route.CodeReleaseOverrideRejected) {
		t.Fatalf("--release: %d %s", code, ih.stdout.String())
	}
	for _, extra := range []string{"--workspace", "--standards-root", "bogus"} {
		ih = newInstallHarness(t)
		if code := ih.app.Main([]string{"install", extra, "x"}); code != 2 || !strings.Contains(ih.stderr.String(), "usage:") {
			t.Fatalf("%s must be a usage error: %d", extra, code)
		}
	}
	ih = newInstallHarness(t)
	ih.app.Getenv = func(string) string { return "" }
	ih.app.UserHome = func() (string, error) { return "", errors.New("no home") }
	if code := ih.app.Main([]string{"install"}); code != route.ExitError || ih.errorCode(t) != string(route.CodeReleasesRootMissing) {
		t.Fatalf("missing root: %d %s", code, ih.stdout.String())
	}
	ih = newInstallHarness(t)
	ih.app.Getenv = func(string) string { return "" }
	other := t.TempDir()
	ih.app.Main([]string{"install", "--releases-root=" + other})
	if len(ih.execs) != 1 || !strings.Contains(joined(ih.execs[0]), "--releases-root "+other) {
		t.Fatalf("--releases-root= must select the root: %v", ih.execs)
	}
}

func TestInstallCreatedRunsApplyWithStagingToken(t *testing.T) {
	ih := newInstallHarness(t)
	ih.exit = 0
	if code := ih.app.Main([]string{"install"}); code != 0 {
		t.Fatalf("created: exit %d %s", code, ih.stdout.String())
	}
	if len(ih.runs) != 3 || ih.runs[0].name != "git" || ih.runs[1].name != "git" {
		t.Fatalf("expected clone, checkout, preview: %v", ih.runs)
	}
	if got := joined(ih.runs[1]); !strings.Contains(got, "checkout --detach "+installRevision) {
		t.Fatalf("checkout: %s", got)
	}
	preview := joined(ih.runs[2])
	if !strings.HasSuffix(preview, " preview") || !strings.Contains(preview, "--release 0.27.0 --revision "+installRevision) {
		t.Fatalf("preview: %s", preview)
	}
	if len(ih.execs) != 1 || !strings.HasSuffix(joined(ih.execs[0]), "--staging-token tok123 apply") {
		t.Fatalf("apply: %v", ih.execs)
	}
	if left := ih.stagingLeft(t); len(left) != 0 {
		t.Fatalf("staging not removed: %v", left)
	}
}

func TestInstallApplyExitCodePassesThrough(t *testing.T) {
	ih := newInstallHarness(t)
	ih.exit = 2
	if code := ih.app.Main([]string{"install"}); code != 2 {
		t.Fatalf("apply exit must pass through, got %d", code)
	}
}

func TestInstallAlreadyPresentSkipsApply(t *testing.T) {
	ih := newInstallHarness(t)
	ih.preview = `{"planned_result":"ALREADY_PRESENT","staging_token":"tok"}`
	if code := ih.app.Main([]string{"install"}); code != 0 {
		t.Fatalf("already present: exit %d", code)
	}
	if len(ih.execs) != 0 {
		t.Fatalf("apply must not run: %v", ih.execs)
	}
	var out map[string]string
	if err := json.Unmarshal(ih.stdout.Bytes(), &out); err != nil || out["status"] != "ALREADY_INSTALLED" || out["target_path"] != filepath.Join(ih.root, "0.27.0") {
		t.Fatalf("ALREADY_INSTALLED line: %q", ih.stdout.String())
	}
}

func TestInstallPreviewFailurePassesThrough(t *testing.T) {
	ih := newInstallHarness(t)
	ih.preview, ih.previewExit = `{"status":"ERROR","error":"STANDARDS_RUNTIME_VERSION_CONFLICT"}`, 2
	if code := ih.app.Main([]string{"install"}); code != 2 || !strings.Contains(ih.stdout.String(), "STANDARDS_RUNTIME_VERSION_CONFLICT") {
		t.Fatalf("preview failure: %d %q", code, ih.stdout.String())
	}
	if len(ih.execs) != 0 {
		t.Fatal("apply must not run after a failed preview")
	}
}

func TestInstallStagingFailures(t *testing.T) {
	cases := map[string]func(*installHarness){
		"git fails": func(ih *installHarness) { ih.gitFail = true },
		"git missing": func(ih *installHarness) {
			ih.app.LookPath = func(n string) (string, error) {
				if n == "python3" {
					return "/bin/python3", nil
				}
				return "", errors.New("nf")
			}
		},
		"python cannot start": func(ih *installHarness) { ih.runErr = errors.New("exec: no such file") },
		"preview not json":    func(ih *installHarness) { ih.preview = "garbage" },
		"preview no token":    func(ih *installHarness) { ih.preview = `{"planned_result":"CREATED"}` },
		"preview unknown":     func(ih *installHarness) { ih.preview = `{"planned_result":"WHAT","staging_token":"t"}` },
	}
	for name, setup := range cases {
		ih := newInstallHarness(t)
		setup(ih)
		if code := ih.app.Main([]string{"install"}); code != route.ExitError || ih.errorCode(t) != string(route.CodeInstallStagingFailed) {
			t.Fatalf("%s: %d %s", name, code, ih.stdout.String())
		}
		if left := ih.stagingLeft(t); len(left) != 0 {
			t.Fatalf("%s: staging not removed: %v", name, left)
		}
	}
}

func TestInstallCleanupFailureKeepsSuccess(t *testing.T) {
	ih := newInstallHarness(t)
	ih.preview = `{"planned_result":"ALREADY_PRESENT","staging_token":"tok"}`
	installRemoveAll = func(string) error { return errors.New("locked") }
	if code := ih.app.Main([]string{"install"}); code != 0 {
		t.Fatalf("cleanup failure must not change success: %d", code)
	}
	if !strings.Contains(ih.stderr.String(), "staging left at "+filepath.Join(ih.root, ".install-")) {
		t.Fatalf("leftover path not reported: %q", ih.stderr.String())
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

func TestInstallWritesStableOnlyWhenAbsent(t *testing.T) {
	stable := func(ih *installHarness) string {
		raw, _ := os.ReadFile(filepath.Join(ih.root, route.StablePointerFile))
		return string(raw)
	}
	ih := newInstallHarness(t)
	if code := ih.app.Main([]string{"install"}); code != 0 || stable(ih) != "0.27.0\n" {
		t.Fatalf("created install must write a missing stable pointer: %d %q", code, stable(ih))
	}
	ih = newInstallHarness(t)
	ih.preview = `{"planned_result":"ALREADY_PRESENT","staging_token":"tok"}`
	if code := ih.app.Main([]string{"install"}); code != 0 || stable(ih) != "0.27.0\n" {
		t.Fatalf("already-present install must write a missing stable pointer: %d %q", code, stable(ih))
	}
	ih = newInstallHarness(t)
	os.WriteFile(filepath.Join(ih.root, route.StablePointerFile), []byte("0.19.0\n"), 0o644)
	if code := ih.app.Main([]string{"install"}); code != 0 || stable(ih) != "0.19.0\n" {
		t.Fatalf("an existing stable pointer must never change: %d %q", code, stable(ih))
	}
	ih = newInstallHarness(t)
	ih.exit = 2
	if ih.app.Main([]string{"install"}); stable(ih) != "" {
		t.Fatalf("a failed apply must not write the stable pointer: %q", stable(ih))
	}
}
