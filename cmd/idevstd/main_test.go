package main

import (
	"os"
	"path/filepath"
	"runtime"
	"testing"

	"github.com/inhere/idev-standards/internal/route"
)

// The real subprocess adapters must pass exit codes through untouched and
// report an unstartable program as LOCATOR_DISPATCH_FAILED.
func TestSubprocessAdapters(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("uses a POSIX shell stub")
	}
	stub := filepath.Join(t.TempDir(), "stub.sh")
	os.WriteFile(stub, []byte("#!/bin/sh\necho out:$1\necho err >&2\nexit 7\n"), 0o755)
	res, err := capturedRun("/bin/sh", []string{stub, "x"}, []string{"IDEV_STD_TEST_ENV=1"})
	if err != nil || res.Exit != 7 || string(res.Stdout) != "out:x\n" || string(res.Stderr) != "err\n" {
		t.Fatalf("capturedRun %+v %v", res, err)
	}
	if _, err := capturedRun(filepath.Join(t.TempDir(), "missing"), nil, nil); err == nil {
		t.Fatal("unstartable program must return an error")
	}
	if code := passthroughExec("/bin/sh", []string{stub}, nil); code != 7 {
		t.Fatalf("passthroughExec exit %d", code)
	}
	if code := passthroughExec(filepath.Join(t.TempDir(), "missing"), nil, nil); code != route.ExitError {
		t.Fatalf("unstartable passthrough must exit %d, got %d", route.ExitError, code)
	}
}
