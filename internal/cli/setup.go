package cli

import (
	"fmt"
	"os"
	"path/filepath"

	"github.com/inhere/idev-standards/internal/route"
)

// setup implements minimal single-runtime initialization for C2.
// C4 will rewrite setup.go to integrate full Agent skills sync and check.
func (a *App) setup(o options) (int, error) {
	f, ok := parseFlagArgs(o.rest, []string{"--pack", "--agent", "--runtime-root"}, []string{"--no-skills"})
	if !ok || len(f.pos) != 0 {
		a.usage()
		return 2, nil
	}
	t, err := a.newTools(f.value("--runtime-root"))
	if err != nil {
		return 0, err
	}
	home, err := route.Home(a.Getenv, a.userHome())
	if err != nil {
		return 0, err
	}
	for _, dir := range []string{home, filepath.Dir(t.runtimeRoot), t.packsRoot, filepath.Join(home, "cache"), filepath.Join(home, "locks")} {
		if err := os.MkdirAll(dir, 0o755); err != nil {
			return 0, stagingError("cannot create %s: %v", dir, err)
		}
	}
	report := map[string]any{"global_dir": home, "runtime_root": t.runtimeRoot, "packs_root": t.packsRoot}

	if _, _, hasEmbedded := a.embeddedRuntime(); hasEmbedded {
		core, err := a.installEmbeddedRuntime(t.runtimeRoot, true)
		if err != nil {
			return 0, err
		}
		report["core"] = core
		fmt.Fprintf(a.Stderr, "core %s %s at %s\n", core.Release, core.Status, t.runtimeRoot)
	} else if err := t.requireResolver(); err != nil {
		if _, instErr := a.installEmbeddedRuntime(t.runtimeRoot, true); instErr != nil {
			return 0, instErr
		}
	}

	if url := f.value("--pack"); url != "" {
		added, err := a.registerPack(url, false)
		if err != nil {
			return 0, err
		}
		report["pack"] = added
		fmt.Fprintf(a.Stderr, "rule pack %s registered (latest %s)\n", added["pack"], added["latest_version"])
	}

	if f.bools["--no-skills"] {
		report["skills"] = "SKIPPED"
	} else {
		report["skills"] = "PENDING_C3"
	}

	check := a.runCheck(f.value("--runtime-root"))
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
