package cli

import (
	"fmt"
	"os"
	"path/filepath"

	"github.com/inhere/idev-standards/internal/route"
)

// setup implements `idevstd setup [--pack <url>] [--no-shims]`, the once-per-
// machine step: create the global directories, install the embedded core
// offline (writing stable when it is missing), register the pack source,
// install the user-scope discovery shims through the core's own
// `skill-shims`, then run `check`. Running setup is the consent for those
// writes, so there is no extra confirmation; a shim that cannot be installed is
// reported and does not stop the rest.
func (a *App) setup(o options) (int, error) {
	f, ok := parseFlagArgs(o.rest, []string{"--pack", "--releases-root"}, []string{"--no-shims"})
	if !ok || len(f.pos) != 0 {
		a.usage()
		return 2, nil
	}
	t, err := a.newTools(f.value("--releases-root"))
	if err != nil {
		return 0, err
	}
	home, err := route.Home(a.Getenv, a.userHome())
	if err != nil {
		return 0, err
	}
	for _, dir := range []string{home, t.root, filepath.Join(home, "cache"), filepath.Join(home, "locks")} {
		if err := os.MkdirAll(dir, 0o755); err != nil {
			return 0, stagingError("cannot create %s: %v", dir, err)
		}
	}
	report := map[string]any{"global_dir": home, "releases_root": t.root}

	if _, _, hasEmbedded := a.embeddedRuntime(); hasEmbedded {
		meta, exit, err := a.installEmbedded(t.root, true)
		if err != nil {
			return 0, err
		}
		if exit != 0 {
			return exit, nil
		}
		report["core"] = map[string]string{"release": meta.Release, "status": "INSTALLED"}
		fmt.Fprintf(a.Stderr, "core %s installed in %s\n", meta.Release, t.root)
	} else if len(t.installedReleases()) == 0 {
		_, _, err := a.installEmbedded(t.root, true) // reports INSTALL_BUNDLE_UNAVAILABLE
		return 0, err
	}

	if url := f.value("--pack"); url != "" {
		added, err := a.registerPack(url, false)
		if err != nil {
			return 0, err
		}
		report["pack"] = added
		fmt.Fprintf(a.Stderr, "rule pack %s registered (latest %s)\n", added["pack"], added["latest_version"])
	}

	if f.bools["--no-shims"] {
		report["shims"] = "SKIPPED"
	} else {
		report["shims"] = a.installShims(t)
	}

	check := a.runCheck("", f.value("--releases-root"))
	a.printCheck(check)
	report["check"] = check
	if err := writeJSON(a.Stdout, report); err != nil {
		return 0, err
	}
	if check.Status == checkFail {
		return route.ExitError, nil
	}
	return 0, nil
}

// installShims previews and applies the user-scope shims of every adapter with
// the highest installed core. A failure is a warning, never a setup failure.
func (a *App) installShims(t *tools) map[string]string {
	out := map[string]string{}
	release := installedShimRelease(a, t.root)
	if release == "" {
		fmt.Fprintln(a.Stderr, "shims skipped: no installed core")
		return map[string]string{"status": "SKIPPED"}
	}
	sel, err := a.shimResolver(t.python, t.root, release)
	if err != nil {
		fmt.Fprintf(a.Stderr, "shims skipped: %v\n", err)
		return map[string]string{"status": "SKIPPED", "detail": err.Error()}
	}
	for _, adapter := range shimAdapters {
		preview, code, err := a.runShim(t.python, sel, t.root, "preview", adapter, false)
		if err != nil || code != "" {
			out[adapter] = shimFailure(a, adapter, code, err)
			continue
		}
		fmt.Fprintf(a.Stderr, "shim %s: %v\n", adapter, preview["target"])
		applied, code, err := a.runShim(t.python, sel, t.root, "install", adapter, true)
		if err != nil || code != "" {
			out[adapter] = shimFailure(a, adapter, code, err)
			continue
		}
		status, _ := applied["status"].(string)
		out[adapter] = status
	}
	return out
}

func shimFailure(a *App, adapter, code string, err error) string {
	reason := code
	if err != nil {
		reason = err.Error()
	}
	fmt.Fprintf(a.Stderr, "shim %s not installed: %s\n", adapter, reason)
	return "FAILED: " + reason
}
