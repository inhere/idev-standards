package cli

import (
	"os"
	"runtime"

	"github.com/inhere/idev-standards/internal/fetch"
	"github.com/inhere/idev-standards/internal/route"
)

// updateReport is the single JSON document printed by `idevstd update`.
type updateReport struct {
	Status string `json:"status"`
	Core   any    `json:"core"`
	Packs  any    `json:"packs"`
	Skills any    `json:"skills"`
}

// update implements:
// idevstd update [--core-only | --packs-only | --skills-only] [--runtime-root <dir>] [--agent <a,b>] [--force]
//
// With no selector it updates the single runtime, every registered rule pack,
// and syncs the 4 tracked skills to all Agent target directories.
func (a *App) update(o options) (int, error) {
	f, ok := parseFlagArgs(o.rest, []string{"--runtime-root", "--agent"}, []string{"--core-only", "--packs-only", "--skills-only", "--force"})
	if !ok || len(f.pos) != 0 {
		a.usage()
		return 2, nil
	}
	selectors := 0
	for _, name := range []string{"--core-only", "--packs-only", "--skills-only"} {
		if f.bools[name] {
			selectors++
		}
	}
	if selectors > 1 {
		a.usage()
		return 2, nil
	}
	coreOnly, packsOnly, skillsOnly := f.bools["--core-only"], f.bools["--packs-only"], f.bools["--skills-only"]
	doCore := !packsOnly && !skillsOnly
	doPacks := !coreOnly && !skillsOnly
	doSkills := !coreOnly && !packsOnly

	t, err := a.newTools(f.value("--runtime-root"))
	if err != nil {
		return 0, err
	}
	rep := updateReport{Status: "SKIPPED", Core: "SKIPPED", Packs: "SKIPPED", Skills: "SKIPPED"}
	changed := false
	ran := false

	if doCore {
		core, cErr := a.updateCore(t)
		if cErr != nil {
			return 0, cErr
		}
		rep.Core = core
		if core.Status == "INSTALLED" || core.Status == "UPDATED" {
			changed = true
		}
		if core.Status != "SKIPPED" {
			ran = true
		}
	}

	if doPacks {
		names := route.PackNames(t.config)
		packs := make([]packInstalled, 0, len(names))
		for _, name := range names {
			res, pErr := a.installPackLatest(t, name)
			if pErr != nil {
				return 0, pErr
			}
			if res.Status == "INSTALLED" || res.Status == "UPDATED" {
				changed = true
			}
			packs = append(packs, res)
		}
		rep.Packs = packs
		ran = true
	}

	if doSkills {
		home, hErr := a.userHome()()
		if hErr != nil || home == "" {
			return 0, skillErr(route.CodeConfigInvalid, "cannot determine the home directory: %v", hErr)
		}
		goos := a.GOOS
		if goos == "" {
			goos = runtime.GOOS
		}
		targets, rErr := resolveSkillTargetsWithHome(home, goos, t.config, f.values["--agent"], nil)
		if rErr != nil {
			return 0, rErr
		}
		skillsRep, sErr := syncSkillsWithOptions(t.runtimeRoot, home, goos, targets, f.bools["--force"])
		if sErr != nil {
			return 0, sErr
		}
		rep.Skills = skillsRep
		if skillsRep.Status == "INSTALLED" || skillsRep.Status == "UPDATED" {
			changed = true
		}
		ran = true
	}

	switch {
	case changed:
		rep.Status = "UPDATED"
	case ran:
		rep.Status = "UP_TO_DATE"
	default:
		rep.Status = "SKIPPED"
	}
	return 0, writeJSON(a.Stdout, rep)
}

// updateCore picks the newest source: with core.source configured it compares
// the latest remote SemVer tag against the embedded bundle (same version
// prefers the embedded bundle); otherwise it installs the embedded bundle. With
// neither source and an existing runtime, core updates are skipped.
func (a *App) updateCore(t *tools) (installedCore, error) {
	source := t.config[route.CoreSourceKey]
	bundle, meta, hasEmbedded := a.embeddedRuntime()
	_ = bundle
	if source != "" {
		unlock, lockErr := t.client.Lock(fetch.KindCore, fetch.CoreName)
		if lockErr != nil {
			return installedCore{}, lockErr
		}
		mirror := t.client.MirrorDir(fetch.KindCore, fetch.CoreName)
		tag, tagErr := a.resolveLatestTag(t, mirror, source)
		unlock()
		if tagErr != nil {
			return installedCore{}, tagErr
		}
		if hasEmbedded && route.CompareSemver(meta.Release, tag.Version) >= 0 {
			return a.installEmbeddedRuntime(t.runtimeRoot, true)
		}
		return a.installCoreFromSource(t, t.runtimeRoot)
	}
	if hasEmbedded {
		return a.installEmbeddedRuntime(t.runtimeRoot, true)
	}
	if info, err := os.Stat(t.runtimeRoot); err == nil && info.IsDir() {
		return installedCore{Status: "SKIPPED", TargetPath: t.runtimeRoot}, nil
	}
	return installedCore{}, &route.Error{
		Code:    route.CodeInstallBundleUnavailable,
		Message: "this idevstd binary was built without an embedded runtime and no runtime is installed",
		Next:    "idevstd setup",
	}
}
