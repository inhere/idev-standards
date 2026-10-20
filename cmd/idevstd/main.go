// Command idevstd is the PATH-level fixed entry for IDEV-STD. It locates the
// workspace-pinned runtime release and execs that release's own Python
// scripts; all identity validation stays in the release's Locator.
package main

import (
	"bytes"
	"errors"
	"os"
	"os/exec"
	"runtime"

	"github.com/inhere/idev-standards/internal/cli"
	"github.com/inhere/idev-standards/internal/embedded"
	"github.com/inhere/idev-standards/internal/route"
)

// Injected by build.sh via -ldflags "-X main.version=… -X main.commit=…".
var (
	version = "dev"
	commit  = "unknown"
)

func main() {
	app := &cli.App{
		Getenv:   os.Getenv,
		LookPath: exec.LookPath,
		Getwd:    os.Getwd,
		GOOS:     runtime.GOOS,
		Stdout:   os.Stdout,
		Stderr:   os.Stderr,
		Run:      capturedRun,
		Exec:     passthroughExec,
		UserHome: os.UserHomeDir,
		Version:  version,
		Commit:   commit,
		Embedded: embedded.Get,

		Stdin:      os.Stdin,
		IsTerminal: stdinIsTerminal,
	}
	os.Exit(app.Main(os.Args[1:]))
}

func capturedRun(name string, args []string, extraEnv []string) (route.CommandResult, error) {
	cmd := exec.Command(name, args...)
	cmd.Env = append(os.Environ(), extraEnv...)
	var stdout, stderr bytes.Buffer
	cmd.Stdout, cmd.Stderr, cmd.Stdin = &stdout, &stderr, os.Stdin
	err := cmd.Run()
	res := route.CommandResult{Stdout: stdout.Bytes(), Stderr: stderr.Bytes()}
	var exitErr *exec.ExitError
	switch {
	case err == nil:
		return res, nil
	case errors.As(err, &exitErr):
		res.Exit = exitErr.ExitCode()
		return res, nil
	default:
		return res, err
	}
}

func passthroughExec(name string, args []string, extraEnv []string) int {
	cmd := exec.Command(name, args...)
	cmd.Env = append(os.Environ(), extraEnv...)
	cmd.Stdin, cmd.Stdout, cmd.Stderr = os.Stdin, os.Stdout, os.Stderr
	err := cmd.Run()
	var exitErr *exec.ExitError
	switch {
	case err == nil:
		return 0
	case errors.As(err, &exitErr):
		return exitErr.ExitCode()
	default:
		os.Stdout.WriteString((&route.Error{Code: route.CodeLocatorDispatchFailed, Message: "cannot start " + name + ": " + err.Error()}).JSON() + "\n")
		return route.ExitError
	}
}

// stdinIsTerminal reports whether a person can answer a confirmation prompt.
func stdinIsTerminal() bool {
	info, err := os.Stdin.Stat()
	if err != nil || info.Mode()&os.ModeCharDevice == 0 {
		return false
	}
	null, err := os.Stat(os.DevNull) // /dev/null and NUL are character devices too
	return err != nil || !os.SameFile(info, null)
}
