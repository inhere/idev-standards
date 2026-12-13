package cli

import (
	"fmt"
	"os"
	"path/filepath"
	"strings"

	"github.com/inhere/idev-standards/internal/route"
)

// gitHookMarker is the second line of every hook file idevstd writes; only
// files carrying it are ever overwritten or removed.
const gitHookMarker = "# idevstd-managed"

// gitHookNames are the managed hooks and the lint invocation each one runs.
var gitHookNames = []struct{ name, lint string }{
	{"pre-commit", "idevstd lint --staged"},
	{"commit-msg", `idevstd lint --commit-msg-file "$1"`},
}

// gitHookScript renders one hook. Only lint exit 1 (an error finding) blocks
// the commit; a missing idevstd or a lint that failed to run lets it through.
func gitHookScript(lintCmd string, allowLocal bool) string {
	if allowLocal {
		lintCmd += " --allow-local-commands"
	}
	return "#!/bin/sh\n" + gitHookMarker + "\n" +
		"if ! command -v idevstd >/dev/null 2>&1; then\n" +
		"  echo \"idevstd: not found on PATH, lint skipped\" >&2\n" +
		"  exit 0\n" +
		"fi\n" +
		lintCmd + "\n" +
		"rc=$?\n" +
		"if [ \"$rc\" -eq 1 ]; then\n" +
		"  exit 1\n" +
		"fi\n" +
		"if [ \"$rc\" -ne 0 ]; then\n" +
		"  echo \"idevstd: lint failed to run (exit $rc), commit allowed\" >&2\n" +
		"fi\n" +
		"exit 0\n"
}

func isManagedHook(data []byte) bool {
	lines := strings.SplitN(string(data), "\n", 3)
	return len(lines) >= 2 && strings.TrimRight(lines[1], "\r") == gitHookMarker
}

func (a *App) gitHookOut(ws string, args ...string) (string, int, error) {
	res, err := a.Run("git", append([]string{"-C", ws}, args...), nil)
	if err != nil {
		return "", 0, &route.Error{Code: "GIT_UNAVAILABLE", Message: "cannot run git: " + err.Error()}
	}
	return strings.TrimSpace(string(res.Stdout)), res.Exit, nil
}

// hooksGit implements `hooks install|check|uninstall --git`.
func (a *App) hooksGit(sub string, f *flagSet) (int, error) {
	if !f.bools["--git"] || f.value("--agent") != "" || len(f.pos) != 0 ||
		(f.bools["--allow-local-commands"] && sub != "install") || f.bools["--yes"] || f.bools["--project"] {
		a.usage()
		return 2, nil
	}
	ws, err := a.absWorkspace(f.value("--workspace"))
	if err != nil {
		return 0, err
	}
	dir, exit, err := a.gitHookOut(ws, "rev-parse", "--git-path", "hooks")
	if err != nil {
		return 0, err
	}
	if exit != 0 || dir == "" {
		return 0, &route.Error{Code: "GIT_HOOKS_DIR_UNAVAILABLE", Message: ws + " is not inside a git repository"}
	}
	if !filepath.IsAbs(dir) {
		dir = filepath.Join(ws, dir)
	}
	hooksPath, _, err := a.gitHookOut(ws, "config", "--get", "core.hooksPath")
	if err != nil {
		return 0, err
	}
	switch sub {
	case "install":
		return a.hooksGitInstall(dir, hooksPath, f.bools["--allow-local-commands"])
	case "uninstall":
		return a.hooksGitUninstall(dir)
	}
	return a.hooksGitCheck(dir, hooksPath)
}

func (a *App) hooksGitInstall(dir, hooksPath string, allowLocal bool) (int, error) {
	blocked := ""
	if hooksPath != "" {
		blocked = "core.hooksPath is set (" + hooksPath + ")"
	}
	for _, h := range gitHookNames {
		data, rErr := os.ReadFile(filepath.Join(dir, h.name))
		if rErr == nil && !isManagedHook(data) && blocked == "" {
			blocked = filepath.Join(dir, h.name) + " exists and is not managed by idevstd"
		}
	}
	if blocked != "" {
		fmt.Fprintf(a.Stdout, "not writing hooks: %s\nadd these to your hook setup manually:\n", blocked)
		for _, h := range gitHookNames {
			fmt.Fprintf(a.Stdout, "\n--- %s ---\n%s", h.name, gitHookScript(h.lint, allowLocal))
		}
		return 0, nil
	}
	if err := os.MkdirAll(dir, 0o755); err != nil {
		return 0, &route.Error{Code: "GIT_HOOKS_WRITE_FAILED", Message: err.Error()}
	}
	for _, h := range gitHookNames {
		path := filepath.Join(dir, h.name)
		if err := os.WriteFile(path, []byte(gitHookScript(h.lint, allowLocal)), 0o755); err != nil {
			return 0, &route.Error{Code: "GIT_HOOKS_WRITE_FAILED", Message: err.Error()}
		}
		if err := os.Chmod(path, 0o755); err != nil {
			return 0, &route.Error{Code: "GIT_HOOKS_WRITE_FAILED", Message: err.Error()}
		}
		fmt.Fprintf(a.Stdout, "installed %s\n", path)
	}
	return 0, nil
}

func (a *App) hooksGitUninstall(dir string) (int, error) {
	for _, h := range gitHookNames {
		path := filepath.Join(dir, h.name)
		data, err := os.ReadFile(path)
		switch {
		case err != nil:
			fmt.Fprintf(a.Stdout, "absent %s\n", path)
		case !isManagedHook(data):
			fmt.Fprintf(a.Stdout, "kept %s (not managed by idevstd)\n", path)
		default:
			if err := os.Remove(path); err != nil {
				return 0, &route.Error{Code: "GIT_HOOKS_WRITE_FAILED", Message: err.Error()}
			}
			fmt.Fprintf(a.Stdout, "removed %s\n", path)
		}
	}
	return 0, nil
}

func (a *App) hooksGitCheck(dir, hooksPath string) (int, error) {
	if hooksPath != "" {
		fmt.Fprintf(a.Stdout, "core.hooksPath=%s\n", hooksPath)
	}
	for _, h := range gitHookNames {
		path := filepath.Join(dir, h.name)
		data, err := os.ReadFile(path)
		state := "installed (managed)"
		switch {
		case err != nil:
			state = "not installed"
		case !isManagedHook(data):
			state = "present (not managed by idevstd)"
		}
		fmt.Fprintf(a.Stdout, "%s: %s %s\n", h.name, state, path)
	}
	return 0, nil
}
