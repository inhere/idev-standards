package cli

import (
	"errors"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"

	"github.com/inhere/idev-standards/internal/route"
)

// ---- C5: host execution detection -------------------------------------------

func failingProbe(count *int) func(string) error {
	return func(string) error {
		*count++
		return errors.New("native create-new rename failed (simulated)")
	}
}

func TestWriteCommandsStopWhenTheReleasesRootCannotCreateAtomically(t *testing.T) {
	o := newOrch(t)
	probes := 0
	o.app.ProbeAtomic = failingProbe(&probes)
	ws := o.bind("1.1.0", pinExtra(installRevision, "demo", "1.0.0", commitA))
	cases := [][]string{
		{"install"},
		{"pack", "install", "demo"},
		{"init", "--profile", "ai-workspace", "--workspace", ws},
		{"pack", "use", "demo:backend", "--workspace", ws},
		{"pack", "update", "--workspace", ws},
		{"upgrade", "--workspace", ws},
		{"sync", "--workspace", ws},
	}
	for _, args := range cases {
		before := probes
		if code := o.main(args...); code != route.ExitError {
			t.Fatalf("%v: exit %d %s", args, code, o.stdout.String())
		}
		code, next := o.errorJSON(t)
		if code != string(route.CodeHostExecutionRequired) {
			t.Fatalf("%v: %s", args, code)
		}
		if want := "idevstd " + strings.Join(args, " ") + " --releases-root " + o.root; next != want {
			t.Fatalf("next %q want %q", next, want)
		}
		if probes != before+1 {
			t.Fatalf("%v: probed %d times", args, probes-before)
		}
	}
	if len(o.promotions)+len(o.resolvers)+len(o.gitCalls) != 0 {
		t.Fatalf("nothing runs after a failed probe: %v %v %v", o.promotions, o.resolvers, o.gitCalls)
	}
}

func TestHostCommandConvertsDrivePathsAndKeepsTheRoot(t *testing.T) {
	o := newOrch(t)
	probes := 0
	o.app.ProbeAtomic = failingProbe(&probes)
	if code := o.main("pack", "install", "demo", "--releases-root", "/d/shared/releases", "--workspace=/c/work/my ws"); code != route.ExitError {
		t.Fatalf("exit %d", code)
	}
	if _, next := o.errorJSON(t); next != "idevstd pack install demo --releases-root D:/shared/releases '--workspace=C:/work/my ws'" {
		t.Fatalf("flag root: %q", next)
	}
	// A root from the environment is passed explicitly, converted.
	env := o.app.Getenv
	o.app.Getenv = func(k string) string {
		if k == route.ReleasesRootEnv {
			return "/e/rules/releases"
		}
		return env(k)
	}
	if code := o.main("pack", "install", "demo"); code != route.ExitError {
		t.Fatalf("exit %d", code)
	}
	if _, next := o.errorJSON(t); next != "idevstd pack install demo --releases-root E:/rules/releases" {
		t.Fatalf("env root: %q", next)
	}
	// The built-in default root is not a host path, so nothing is added.
	o.app.Getenv = func(k string) string {
		if k == route.ReleasesRootEnv {
			return ""
		}
		return env(k)
	}
	o.main("pack", "install", "demo")
	if _, next := o.errorJSON(t); next != "idevstd pack install demo" {
		t.Fatalf("default root: %q", next)
	}
}

func TestHostPath(t *testing.T) {
	for in, want := range map[string]string{
		"/c/src/x": "C:/src/x", "/D/a": "D:/a", `\d\a\b`: "D:/a/b", "/usr/lib": "/usr/lib", "rel/path": "rel/path", "/c": "/c",
	} {
		if got := hostPath(in); got != want {
			t.Errorf("hostPath(%q) = %q want %q", in, got, want)
		}
	}
}

func TestReadOnlyCommandsNeverProbe(t *testing.T) {
	h := newHarness(t)
	probes := 0
	h.app.ProbeAtomic = failingProbe(&probes)
	for _, args := range [][]string{
		{"load", "--task", "explain"}, {"resolve", "--task", "explain"}, {"probe"}, {"doctor"}, {"which"}, {"locate"},
		{"releases"}, {"version"}, {"config", "list"}, {"pack", "list"}, {"trusted"}, {"script", "validate_document"},
	} {
		h.app.Main(append(args, "--workspace", h.ws))
	}
	if probes != 0 {
		t.Fatalf("read-only commands probed %d times", probes)
	}
}

func TestProbeAtomicCreateLeavesNothingBehind(t *testing.T) {
	if runtime.GOOS != "linux" && runtime.GOOS != "windows" {
		t.Skip("no native create-new rename on " + runtime.GOOS)
	}
	root := filepath.Join(t.TempDir(), "releases")
	if err := probeAtomicCreate(root); err != nil {
		t.Skipf("this filesystem cannot do the native rename: %v", err)
	}
	entries, _ := os.ReadDir(root)
	if len(entries) != 0 {
		t.Fatalf("probe directories left behind: %v", entries)
	}
	blocker := filepath.Join(t.TempDir(), "file")
	os.WriteFile(blocker, []byte("x"), 0o644)
	if err := probeAtomicCreate(filepath.Join(blocker, "releases")); err == nil {
		t.Fatal("a root below a regular file cannot be probed")
	}
}
