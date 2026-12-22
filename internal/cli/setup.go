package cli

import (
	"fmt"
	"os"
	"path/filepath"
	"runtime"

	"github.com/inhere/idev-standards/internal/route"
)

// setup implements:
// idevstd setup [--pack <git url>] [--agent <a,b>] [--runtime-root <dir>] [--no-skills] [--force]
//
// It initializes the global idevstd directory, installs the embedded runtime,
// optionally registers and installs a rule pack, installs the 4 tracked skills
// to the Agent target directories, and finally runs check.
func (a *App) setup(o options) (int, error) {
	f, ok := parseFlagArgs(o.rest, []string{"--pack", "--agent", "--runtime-root"}, []string{"--no-skills", "--force"})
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
	for _, dir := range []string{home, filepath.Join(home, "cache"), filepath.Join(home, "locks"), t.packsRoot, filepath.Dir(t.runtimeRoot)} {
		if err := os.MkdirAll(dir, 0o755); err != nil {
			return 0, stagingError("cannot create %s: %v", dir, err)
		}
	}
	report := map[string]any{"global_dir": home, "runtime_root": t.runtimeRoot, "packs_root": t.packsRoot}

	if _, _, hasEmbedded := a.embeddedRuntime(); hasEmbedded {
		core, cErr := a.installEmbeddedRuntime(t.runtimeRoot, true)
		if cErr != nil {
			return 0, cErr
		}
		report["core"] = core
		fmt.Fprintf(a.Stderr, "core %s %s at %s\n", core.Release, core.Status, t.runtimeRoot)
	} else if rErr := t.requireResolver(); rErr != nil {
		return 0, &route.Error{
			Code:    route.CodeInstallBundleUnavailable,
			Message: "this idevstd binary was built without an embedded runtime and no runtime is installed",
			Next:    "download an idevstd build with an embedded runtime",
		}
	} else {
		rev, _ := a.gitHead(t.runtimeRoot)
		report["core"] = installedCore{
			Status: "ALREADY_INSTALLED", Release: readCatalogVersion(t.pluginRoot),
			Revision: rev, TargetPath: t.runtimeRoot,
		}
	}

	if url := f.value("--pack"); url != "" {
		added, rErr := a.registerPack(url, false)
		if rErr != nil {
			return 0, rErr
		}
		name := added["pack"]
		if name != "" {
			t.config[route.PackSourceKey(name)] = url
		}
		packReport := map[string]any{}
		for k, v := range added {
			packReport[k] = v
		}
		if name != "" {
			installed, iErr := a.installPackLatest(t, name)
			if iErr != nil {
				return 0, iErr
			}
			packReport["installed"] = installed
		}
		report["pack"] = packReport
		fmt.Fprintf(a.Stderr, "rule pack %s registered (latest %s)\n", name, added["latest_version"])
	}

	if f.bools["--no-skills"] {
		report["skills"] = "SKIPPED"
	} else {
		userHome, hErr := a.userHome()()
		if hErr != nil || userHome == "" {
			return 0, skillErr(route.CodeConfigInvalid, "cannot determine the home directory: %v", hErr)
		}
		goos := a.GOOS
		if goos == "" {
			goos = runtime.GOOS
		}
		targets, rErr := resolveSkillTargetsWithHome(userHome, goos, t.config, f.values["--agent"], nil)
		if rErr != nil {
			return 0, rErr
		}
		skillsRep, sErr := syncSkillsWithOptions(t.runtimeRoot, userHome, goos, targets, f.bools["--force"])
		if sErr != nil {
			return 0, sErr
		}
		report["skills"] = skillsRep
	}

	check := a.runCheck("", t.runtimeRoot)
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
