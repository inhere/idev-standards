package cli

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"os"
	"os/exec"
	"path/filepath"
	"reflect"
	"runtime"
	"sort"
	"strings"

	"github.com/inhere/idev-standards/internal/route"
)

const (
	skillsManifestName     = ".idevstd-skills.json"
	legacyShimManifestName = ".inhere-dev-standards-loader.json"
	skillsInstallerID      = "idevstd/skills@2.0.0"
	skillsSchemaVersion    = 2
	legacyShimSkillName    = "inhere-load-standards"
)

type knownAgent struct {
	name     string
	dir      string
	required bool
}

var knownAgents = []knownAgent{
	{name: "agents", dir: ".agents", required: true},
	{name: "claude", dir: ".claude", required: true},
	{name: "codex", dir: ".codex", required: true},
	{name: "cursor", dir: ".cursor"},
	{name: "kimi", dir: ".kimi-code"},
	{name: "suga", dir: ".suga"},
	{name: "pi", dir: ".pi"},
	{name: "gemini", dir: ".gemini"},
}

var agentAliases = map[string]string{"universal": "agents"}

type skillTarget struct {
	Label string `json:"label"`
	Path  string `json:"path"`
}

type skillFileEntry struct {
	Path   string `json:"path"`
	SHA256 string `json:"sha256"`
}

type skillsManifest struct {
	SchemaVersion   int                         `json:"schema_version"`
	Installer       string                      `json:"installer"`
	RuntimeVersion  string                      `json:"runtime_version"`
	RuntimeRevision string                      `json:"runtime_revision"`
	Target          string                      `json:"target"`
	Skills          map[string][]skillFileEntry `json:"skills"`
}

type legacyShimManifest struct {
	Target     string           `json:"target"`
	OwnedFiles []skillFileEntry `json:"owned_files"`
}

type skillTargetResult struct {
	Label              string   `json:"label"`
	Target             string   `json:"target"`
	Status             string   `json:"status"`
	Skills             []string `json:"skills,omitempty"`
	FilesUpdated       int      `json:"files_updated,omitempty"`
	FilesRemoved       int      `json:"files_removed,omitempty"`
	MigratedLegacyShim bool     `json:"migrated_legacy_shim,omitempty"`
	Issues             []string `json:"issues,omitempty"`
}

type skillsReport struct {
	Action          string              `json:"action"`
	Status          string              `json:"status"`
	Error           string              `json:"error,omitempty"`
	RuntimeRoot     string              `json:"runtime_root,omitempty"`
	RuntimeVersion  string              `json:"runtime_version,omitempty"`
	RuntimeRevision string              `json:"runtime_revision,omitempty"`
	Targets         []skillTargetResult `json:"targets"`
}

type skillSourceFile struct {
	Entry   skillFileEntry
	AbsPath string
}

type skillBundle struct {
	RuntimeRoot     string
	RuntimeVersion  string
	RuntimeRevision string
	SkillNames      []string
	Files           map[string][]skillSourceFile
	ManifestSkills  map[string][]skillFileEntry
}

type targetPreflight struct {
	target         skillTarget
	cleanPath      string
	existing       *skillsManifest
	legacy         *legacyShimManifest
	legacyPath     string
	unmanagedForce map[string]bool
}

func skillErr(code route.Code, format string, args ...any) error {
	return &route.Error{Code: code, Message: fmt.Sprintf(format, args...)}
}

// skills implements:
// idevstd skills <install|sync|verify|uninstall> [--agent <a,b>] [--target <abs-dir>] [--runtime-root <dir>] [--force]
func (a *App) skills(o options) (int, error) {
	if len(o.rest) == 0 || (o.rest[0] != "install" && o.rest[0] != "sync" && o.rest[0] != "verify" && o.rest[0] != "uninstall") {
		a.usage()
		return 2, nil
	}
	action := o.rest[0]
	f, ok := parseFlagArgs(o.rest[1:], []string{"--agent", "--target", "--runtime-root"}, []string{"--force"})
	if !ok || len(f.pos) != 0 || ((action == "verify" || action == "uninstall") && f.bools["--force"]) {
		a.usage()
		return 2, nil
	}
	_, config, err := a.loadConfig()
	if err != nil {
		return 0, err
	}
	home, err := a.userHome()()
	if err != nil || home == "" {
		return 0, skillErr(route.CodeConfigInvalid, "cannot determine the home directory: %v", err)
	}
	goos := a.GOOS
	if goos == "" {
		goos = runtime.GOOS
	}
	targets, err := resolveSkillTargetsWithHome(home, goos, config, f.values["--agent"], f.values["--target"])
	if err != nil {
		return 0, err
	}
	runtimeRoot := ""
	if action != "uninstall" || f.value("--runtime-root") != "" {
		rr, _, rErr := a.runtimeRoot(f.value("--runtime-root"), config)
		if rErr != nil && action != "uninstall" {
			return 0, rErr
		}
		runtimeRoot = rr
	}
	var rep skillsReport
	switch action {
	case "install", "sync":
		rep, err = syncSkillsWithOptions(runtimeRoot, home, goos, targets, f.bools["--force"])
		rep.Action = action
	case "verify":
		rep, err = verifySkillsWithOptions(runtimeRoot, home, goos, targets)
		if re, ok := err.(*route.Error); ok && re.Code == route.CodeSkillVerifyFailed {
			rep.Error = string(route.CodeSkillVerifyFailed)
			if wErr := writeJSON(a.Stdout, rep); wErr != nil {
				return 0, wErr
			}
			return 0, passthroughExit(route.ExitError)
		}
	default:
		rep, err = uninstallSkillsWithOptions(runtimeRoot, home, goos, targets)
	}
	if err != nil {
		return 0, err
	}
	return 0, writeJSON(a.Stdout, rep)
}

// resolveSkillTargets resolves Agent skill target directories using os.UserHomeDir.
// Priority: explicit agents/targets > config skills.targets > required defaults + auto-detected optional agents.
func resolveSkillTargets(config map[string]string, agents []string, targets []string) ([]skillTarget, error) {
	home, err := os.UserHomeDir()
	if err != nil || home == "" {
		return nil, skillErr(route.CodeConfigInvalid, "cannot determine the home directory: %v", err)
	}
	return resolveSkillTargetsWithHome(home, runtime.GOOS, config, agents, targets)
}

func resolveSkillTargetsWithHome(home, goos string, config map[string]string, agents []string, targets []string) ([]skillTarget, error) {
	cleanHome := filepath.Clean(home)
	var out []skillTarget
	seen := map[string]bool{}
	add := func(label, path string) {
		clean := filepath.Clean(path)
		if key := pathCompareKey(clean, goos); !seen[key] {
			seen[key] = true
			out = append(out, skillTarget{Label: label, Path: clean})
		}
	}
	var splitAgents []string
	for _, raw := range agents {
		for _, part := range strings.Split(raw, ",") {
			if trimmed := strings.TrimSpace(part); trimmed != "" {
				splitAgents = append(splitAgents, trimmed)
			}
		}
	}
	if len(splitAgents) > 0 || len(targets) > 0 {
		for _, name := range splitAgents {
			agent, ok := lookupKnownAgent(name)
			if !ok {
				return nil, skillErr(route.CodeConfigInvalid, "unknown agent %q", name)
			}
			add(agent.name, filepath.Join(cleanHome, agent.dir, "skills"))
		}
		for _, raw := range targets {
			p := strings.TrimSpace(raw)
			if p == "" || !filepath.IsAbs(p) {
				return nil, skillErr(route.CodeConfigInvalid, "skill target must be an absolute path: %q", raw)
			}
			add(filepath.Clean(p), filepath.Clean(p))
		}
		return out, nil
	}
	if cfgTargets := route.SkillTargets(config); len(cfgTargets) > 0 {
		for _, item := range cfgTargets {
			if agent, ok := lookupKnownAgent(item); ok {
				add(agent.name, filepath.Join(cleanHome, agent.dir, "skills"))
			} else if filepath.IsAbs(item) {
				add(filepath.Clean(item), filepath.Clean(item))
			} else {
				return nil, skillErr(route.CodeConfigInvalid, "invalid skills.targets entry %q (expected known agent name or absolute path)", item)
			}
		}
		return out, nil
	}
	for _, agent := range knownAgents {
		agentDir := filepath.Join(cleanHome, agent.dir)
		if fi, err := os.Stat(agentDir); agent.required || (err == nil && fi.IsDir()) {
			add(agent.name, filepath.Join(agentDir, "skills"))
		}
	}
	return out, nil
}

func lookupKnownAgent(raw string) (knownAgent, bool) {
	name := strings.ToLower(strings.TrimSpace(raw))
	if alias, ok := agentAliases[name]; ok {
		name = alias
	}
	for _, a := range knownAgents {
		if a.name == name {
			return a, true
		}
	}
	return knownAgent{}, false
}
func syncSkills(runtimeRoot string, targets []skillTarget, force bool) (skillsReport, error) {
	home, _ := os.UserHomeDir()
	return syncSkillsWithOptions(runtimeRoot, home, runtime.GOOS, targets, force)
}
func verifySkills(runtimeRoot string, targets []skillTarget) (skillsReport, error) {
	home, _ := os.UserHomeDir()
	return verifySkillsWithOptions(runtimeRoot, home, runtime.GOOS, targets)
}

func syncSkillsWithOptions(runtimeRoot, home, goos string, targets []skillTarget, force bool) (skillsReport, error) {
	bundle, err := loadSkillBundle(runtimeRoot)
	if err != nil {
		return skillsReport{}, err
	}
	plans := make([]targetPreflight, 0, len(targets))
	for _, tgt := range targets {
		pf, err := preflightSyncTarget(tgt, bundle, home, goos, force)
		if err != nil {
			return skillsReport{}, err
		}
		plans = append(plans, pf)
	}
	var rep skillsReport
	rep.Action, rep.RuntimeRoot, rep.RuntimeVersion, rep.RuntimeRevision = "sync", bundle.RuntimeRoot, bundle.RuntimeVersion, bundle.RuntimeRevision
	rep.Targets = make([]skillTargetResult, 0, len(targets))
	anyChanged, anyExisted := false, false
	for _, pf := range plans {
		res, err := applySyncTarget(pf, bundle, goos)
		if err != nil {
			return skillsReport{}, err
		}
		anyChanged = anyChanged || res.Status != "UNCHANGED"
		anyExisted = anyExisted || pf.existing != nil || res.MigratedLegacyShim
		rep.Targets = append(rep.Targets, res)
	}
	if !anyChanged {
		rep.Status = "UNCHANGED"
	} else if anyExisted {
		rep.Status = "UPDATED"
	} else {
		rep.Status = "INSTALLED"
	}
	return rep, nil
}

func preflightSyncTarget(tgt skillTarget, bundle *skillBundle, home, goos string, force bool) (targetPreflight, error) {
	clean, err := validateSkillTargetPath(tgt.Path, bundle.RuntimeRoot, home, goos)
	if err != nil {
		return targetPreflight{}, err
	}
	var pf targetPreflight
	pf.target, pf.cleanPath, pf.unmanagedForce = tgt, clean, map[string]bool{}
	if fi, statErr := os.Lstat(clean); errors.Is(statErr, fs.ErrNotExist) {
		return pf, nil
	} else if statErr != nil || !fi.IsDir() {
		return targetPreflight{}, skillErr(route.CodeConfigInvalid, "skill target is not a directory: %s", clean)
	}
	manifestPath := filepath.Join(clean, skillsManifestName)
	legacyPath := filepath.Join(clean, legacyShimManifestName)
	if exists, err := pathExistsNoFollow(manifestPath); err != nil {
		return targetPreflight{}, err
	} else if exists {
		if pf.existing, err = readSkillsManifest(manifestPath); err != nil {
			return targetPreflight{}, err
		}
		for skillName := range pf.existing.Skills {
			if err := ensureNoLinkInTree(filepath.Join(clean, skillName)); err != nil {
				return targetPreflight{}, skillErr(route.CodeSkillInstallConflict, "%s", err.Error())
			}
		}
	} else if legacyExists, lErr := pathExistsNoFollow(legacyPath); lErr != nil {
		return targetPreflight{}, lErr
	} else if legacyExists {
		if pf.legacy, err = readAndValidateLegacyShimManifest(clean, legacyPath, goos); err != nil {
			return targetPreflight{}, err
		}
		pf.legacyPath = legacyPath
	}
	for _, skillName := range bundle.SkillNames {
		skillDir := filepath.Join(clean, skillName)
		if err := ensureNoLinkInTree(skillDir); err != nil {
			return targetPreflight{}, skillErr(route.CodeSkillInstallConflict, "%s", err.Error())
		}
		if _, sErr := os.Lstat(skillDir); errors.Is(sErr, fs.ErrNotExist) {
			continue
		} else if sErr != nil {
			return targetPreflight{}, skillErr(route.CodeSkillInstallConflict, "cannot inspect %s: %v", skillDir, sErr)
		}
		managed := false
		if pf.existing != nil {
			_, managed = pf.existing.Skills[skillName]
		}
		if !managed && !(pf.legacy != nil && skillName == legacyShimSkillName) {
			if !force {
				return targetPreflight{}, skillErr(route.CodeSkillInstallConflict, "unmanaged skill directory already exists at %s (pass --force to take over)", skillDir)
			}
			pf.unmanagedForce[skillName] = true
		}
	}
	return pf, nil
}

func applySyncTarget(pf targetPreflight, bundle *skillBundle, goos string) (skillTargetResult, error) {
	res := skillTargetResult{Label: pf.target.Label, Target: pf.cleanPath, Skills: append([]string{}, bundle.SkillNames...)}
	if err := os.MkdirAll(pf.cleanPath, 0o755); err != nil {
		return res, stagingError("cannot create skill target %s: %v", pf.cleanPath, err)
	}
	if err := assertNoLinkComponents(pf.cleanPath); err != nil {
		return res, skillErr(route.CodeConfigInvalid, "%s", err.Error())
	}
	if pf.legacy != nil {
		dirs := map[string]bool{}
		removed, err := removeManagedSkills(pf.cleanPath, map[string][]skillFileEntry{legacyShimSkillName: pf.legacy.OwnedFiles}, nil, dirs)
		if err != nil {
			return res, err
		}
		removeEmptyDirsDeepestFirst(dirs, pf.cleanPath, goos)
		if _, err := removeSafeFile(pf.legacyPath); err != nil {
			return res, err
		}
		res.FilesRemoved += removed
		res.MigratedLegacyShim = true
	}
	newFiles := map[string]skillSourceFile{}
	for _, skillName := range bundle.SkillNames {
		for _, sf := range bundle.Files[skillName] {
			newFiles[sf.Entry.Path] = sf
			dst := filepath.Join(pf.cleanPath, filepath.FromSlash(sf.Entry.Path))
			if ok, err := fileMatchesSHA256(dst, sf.Entry.SHA256); err != nil {
				return res, err
			} else if !ok {
				parent := filepath.Dir(dst)
				if err := os.MkdirAll(parent, 0o755); err != nil {
					return res, stagingError("cannot create %s: %v", parent, err)
				}
				if err := assertNoLinkComponents(parent); err != nil {
					return res, skillErr(route.CodeSkillInstallConflict, "%s", err.Error())
				}
				if err := checkNoLink(dst); err != nil {
					return res, skillErr(route.CodeSkillInstallConflict, "%s", err.Error())
				}
				data, err := os.ReadFile(sf.AbsPath)
				if err != nil {
					return res, stagingError("cannot read %s: %v", sf.AbsPath, err)
				}
				if err := atomicWriteFile(dst, data); err != nil {
					return res, err
				}
				res.FilesUpdated++
			}
		}
	}
	toRemoveDirs := map[string]bool{}
	if pf.existing != nil {
		removed, err := removeManagedSkills(pf.cleanPath, pf.existing.Skills, newFiles, toRemoveDirs)
		if err != nil {
			return res, err
		}
		res.FilesRemoved += removed
	}
	for skillName := range pf.unmanagedForce {
		err := filepath.WalkDir(filepath.Join(pf.cleanPath, skillName), func(path string, d fs.DirEntry, walkErr error) error {
			if walkErr != nil {
				return walkErr
			}
			if d.IsDir() {
				toRemoveDirs[path] = true
				return nil
			}
			if rel, err := filepath.Rel(pf.cleanPath, path); err != nil {
				return err
			} else if _, ok := newFiles[filepath.ToSlash(rel)]; !ok {
				if ok, err := removeSafeFile(path); err != nil {
					return err
				} else if ok {
					res.FilesRemoved++
				}
			}
			return nil
		})
		if err != nil && !errors.Is(err, fs.ErrNotExist) {
			return res, err
		}
	}
	removeEmptyDirsDeepestFirst(toRemoveDirs, pf.cleanPath, goos)

	newManifest := skillsManifest{
		SchemaVersion: skillsSchemaVersion, Installer: skillsInstallerID, RuntimeVersion: bundle.RuntimeVersion,
		RuntimeRevision: bundle.RuntimeRevision, Target: pf.cleanPath, Skills: bundle.ManifestSkills,
	}
	if pf.existing != nil && manifestsEqual(*pf.existing, newManifest, goos) && res.FilesUpdated == 0 && res.FilesRemoved == 0 && !res.MigratedLegacyShim {
		res.Status = "UNCHANGED"
		return res, nil
	}
	data, err := json.MarshalIndent(newManifest, "", "  ")
	if err != nil {
		return res, err
	}
	if err := atomicWriteFile(filepath.Join(pf.cleanPath, skillsManifestName), append(data, '\n')); err != nil {
		return res, err
	}
	res.Status = "INSTALLED"
	if pf.existing != nil || res.MigratedLegacyShim {
		res.Status = "UPDATED"
	}
	return res, nil
}

func verifySkillsWithOptions(runtimeRoot, home, goos string, targets []skillTarget) (skillsReport, error) {
	bundle, err := loadSkillBundle(runtimeRoot)
	if err != nil {
		return skillsReport{}, err
	}
	var rep skillsReport
	rep.Action, rep.RuntimeRoot, rep.RuntimeVersion, rep.RuntimeRevision = "verify", bundle.RuntimeRoot, bundle.RuntimeVersion, bundle.RuntimeRevision
	rep.Status, rep.Targets = "OK", make([]skillTargetResult, 0, len(targets))
	failed := false
	for _, tgt := range targets {
		res, err := verifySingleTarget(tgt, bundle, home, goos)
		if err != nil {
			return skillsReport{}, err
		}
		failed = failed || res.Status != "OK"
		rep.Targets = append(rep.Targets, res)
	}
	if failed {
		rep.Status = "FAIL"
		return rep, skillErr(route.CodeSkillVerifyFailed, "one or more skill targets failed verification")
	}
	return rep, nil
}

func verifySingleTarget(tgt skillTarget, bundle *skillBundle, home, goos string) (skillTargetResult, error) {
	clean, err := validateSkillTargetPath(tgt.Path, bundle.RuntimeRoot, home, goos)
	if err != nil {
		return skillTargetResult{}, err
	}
	res := skillTargetResult{Label: tgt.Label, Target: clean, Status: "OK", Skills: append([]string{}, bundle.SkillNames...)}
	addIssue := func(format string, args ...any) {
		res.Status = "FAIL"
		res.Issues = append(res.Issues, fmt.Sprintf(format, args...))
	}
	if fi, err := os.Lstat(clean); errors.Is(err, fs.ErrNotExist) {
		addIssue("target directory does not exist: %s", clean)
		return res, nil
	} else if err != nil || !fi.IsDir() {
		addIssue("target is not a readable directory: %s", clean)
		return res, nil
	}
	manifestPath := filepath.Join(clean, skillsManifestName)
	if exists, err := pathExistsNoFollow(manifestPath); err != nil {
		addIssue("%s", err.Error())
		return res, nil
	} else if !exists {
		if ok, _ := pathExistsNoFollow(filepath.Join(clean, legacyShimManifestName)); ok {
			addIssue("legacy 1.x shim detected (%s); run idevstd skills sync to migrate", legacyShimManifestName)
		} else {
			addIssue("missing %s; run idevstd skills sync", skillsManifestName)
		}
		return res, nil
	}
	m, err := readSkillsManifest(manifestPath)
	if err != nil {
		addIssue("%s", err.Error())
		return res, nil
	}
	if m.Installer != skillsInstallerID {
		addIssue("installer mismatch: got %q, want %q", m.Installer, skillsInstallerID)
	}
	if m.RuntimeVersion != bundle.RuntimeVersion {
		addIssue("runtime_version mismatch: got %q, want %q", m.RuntimeVersion, bundle.RuntimeVersion)
	}
	if m.RuntimeRevision != bundle.RuntimeRevision {
		addIssue("runtime_revision mismatch: got %q, want %q", m.RuntimeRevision, bundle.RuntimeRevision)
	}
	manifestFiles, expectedFiles := map[string]string{}, map[string]string{}
	for skillName, entries := range m.Skills {
		if _, ok := bundle.ManifestSkills[skillName]; !ok {
			addIssue("stale skill in manifest: %s", skillName)
		}
		for _, entry := range entries {
			manifestFiles[entry.Path] = entry.SHA256
		}
	}
	for _, skillName := range bundle.SkillNames {
		if err := ensureNoLinkInTree(filepath.Join(clean, skillName)); err != nil {
			addIssue("%s", err.Error())
		}
		if _, ok := m.Skills[skillName]; !ok {
			addIssue("missing skill in manifest: %s", skillName)
		}
		for _, sf := range bundle.Files[skillName] {
			expectedFiles[sf.Entry.Path] = sf.Entry.SHA256
			if rec, ok := manifestFiles[sf.Entry.Path]; !ok {
				addIssue("missing file in manifest: %s", sf.Entry.Path)
			} else if rec != sf.Entry.SHA256 {
				addIssue("manifest sha256 mismatch for %s", sf.Entry.Path)
			}
			if match, err := fileMatchesSHA256(filepath.Join(clean, filepath.FromSlash(sf.Entry.Path)), sf.Entry.SHA256); err != nil {
				addIssue("cannot verify %s: %v", sf.Entry.Path, err)
			} else if !match {
				addIssue("file missing or modified: %s", sf.Entry.Path)
			}
		}
	}
	for relPath := range manifestFiles {
		if _, ok := expectedFiles[relPath]; !ok {
			addIssue("stale file in manifest: %s", relPath)
		}
	}
	sort.Strings(res.Issues)
	return res, nil
}

func uninstallSkillsWithOptions(runtimeRoot, home, goos string, targets []skillTarget) (skillsReport, error) {
	rep := skillsReport{Action: "uninstall", Status: "NOT_INSTALLED", Targets: make([]skillTargetResult, 0, len(targets))}
	for _, tgt := range targets {
		clean, err := validateSkillTargetPath(tgt.Path, runtimeRoot, home, goos)
		if err != nil {
			return skillsReport{}, err
		}
		res := skillTargetResult{Label: tgt.Label, Target: clean, Status: "NOT_INSTALLED"}
		manifestPath := filepath.Join(clean, skillsManifestName)
		if exists, err := pathExistsNoFollow(manifestPath); err != nil {
			return skillsReport{}, err
		} else if !exists {
			rep.Targets = append(rep.Targets, res)
			continue
		}
		m, err := readSkillsManifest(manifestPath)
		if err != nil {
			return skillsReport{}, err
		}
		skillNames := sortedKeys(m.Skills)
		for _, skillName := range skillNames {
			if err := ensureNoLinkInTree(filepath.Join(clean, skillName)); err != nil {
				return skillsReport{}, skillErr(route.CodeSkillInstallConflict, "%s", err.Error())
			}
		}
		dirsToPrune := map[string]bool{}
		if removed, err := removeManagedSkills(clean, m.Skills, nil, dirsToPrune); err != nil {
			return skillsReport{}, err
		} else {
			res.FilesRemoved = removed
		}
		removeEmptyDirsDeepestFirst(dirsToPrune, clean, goos)
		if _, err := removeSafeFile(manifestPath); err != nil {
			return skillsReport{}, err
		}
		res.Status, res.Skills, rep.Status = "UNINSTALLED", skillNames, "UNINSTALLED"
		rep.Targets = append(rep.Targets, res)
	}
	return rep, nil
}

func loadSkillBundle(runtimeRoot string) (*skillBundle, error) {
	if runtimeRoot == "" {
		return nil, skillErr(route.CodeRuntimeMissing, "runtime root is empty")
	}
	cleanRoot := filepath.Clean(runtimeRoot)
	pluginRoot := route.PluginRoot(cleanRoot)
	catalogPath := filepath.Join(pluginRoot, "standards-catalog.json")
	raw, err := os.ReadFile(catalogPath)
	if err != nil {
		return nil, skillErr(route.CodeRuntimeMissing, "cannot read %s: %v", catalogPath, err)
	}
	var catalog struct {
		PluginVersion string            `json:"plugin_version"`
		Skills        map[string]string `json:"skills"`
	}
	if err := json.Unmarshal(raw, &catalog); err != nil || len(catalog.Skills) == 0 {
		return nil, skillErr(route.CodeRuntimeMissing, "invalid or empty skills catalog %s: %v", catalogPath, err)
	}
	rev := ""
	if out, err := exec.Command("git", "-C", cleanRoot, "rev-parse", "HEAD").Output(); err == nil {
		rev = strings.TrimSpace(string(out))
	}
	bundle := &skillBundle{
		RuntimeRoot: cleanRoot, RuntimeVersion: catalog.PluginVersion, RuntimeRevision: rev,
		SkillNames: sortedKeys(catalog.Skills), Files: map[string][]skillSourceFile{}, ManifestSkills: map[string][]skillFileEntry{},
	}
	for _, skillName := range bundle.SkillNames {
		relDir := catalog.Skills[skillName]
		if !isSafeSkillName(skillName) || !isSafeRelPosix(relDir) {
			return nil, skillErr(route.CodeRuntimeMissing, "invalid skill entry %q -> %q in %s", skillName, relDir, catalogPath)
		}
		skillDir := filepath.Join(pluginRoot, filepath.FromSlash(relDir))
		if !pathWithin(pluginRoot, skillDir, runtime.GOOS) {
			return nil, skillErr(route.CodeRuntimeMissing, "skill path %q escapes plugin root", relDir)
		}
		if err := checkNoLink(skillDir); err != nil {
			return nil, skillErr(route.CodeRuntimeMissing, "%s", err.Error())
		}
		if fi, err := os.Stat(skillDir); err != nil || !fi.IsDir() {
			return nil, skillErr(route.CodeRuntimeMissing, "source skill directory not found: %s", skillDir)
		}
		sources, err := collectSkillFiles(skillName, skillDir)
		if err != nil {
			return nil, err
		}
		entries := make([]skillFileEntry, 0, len(sources))
		for _, sf := range sources {
			entries = append(entries, sf.Entry)
		}
		bundle.Files[skillName], bundle.ManifestSkills[skillName] = sources, entries
	}
	return bundle, nil
}

func collectSkillFiles(skillName, skillDir string) ([]skillSourceFile, error) {
	var files []skillSourceFile
	err := filepath.WalkDir(skillDir, func(path string, d fs.DirEntry, walkErr error) error {
		if walkErr != nil || path == skillDir {
			return walkErr
		}
		rel, err := filepath.Rel(skillDir, path)
		if err != nil {
			return err
		}
		relPosix := filepath.ToSlash(rel)
		segments := strings.Split(relPosix, "/")
		if d.IsDir() {
			if shouldSkipSkillEntry(segments, true) {
				return filepath.SkipDir
			}
			return checkNoLink(path)
		}
		if shouldSkipSkillEntry(segments, false) {
			return nil
		}
		if d.Type()&fs.ModeSymlink != 0 {
			return fmt.Errorf("source skill contains symlink: %s", path)
		}
		if err := checkNoLink(path); err != nil {
			return err
		}
		digest, err := fileSHA256(path)
		if err != nil {
			return err
		}
		files = append(files, skillSourceFile{Entry: skillFileEntry{Path: skillName + "/" + relPosix, SHA256: digest}, AbsPath: path})
		return nil
	})
	if err != nil {
		return nil, skillErr(route.CodeRuntimeMissing, "cannot read source skill %s: %v", skillName, err)
	}
	sort.Slice(files, func(i, j int) bool { return files[i].Entry.Path < files[j].Entry.Path })
	return files, nil
}

func shouldSkipSkillEntry(segments []string, isDir bool) bool {
	if len(segments) == 0 || segments[0] == "scripts" {
		return len(segments) > 0
	}
	for i, seg := range segments {
		if (seg == "__pycache__" || seg == ".pytest_cache") && (isDir || i < len(segments)-1) {
			return true
		}
	}
	if !isDir {
		lower := strings.ToLower(segments[len(segments)-1])
		return strings.HasSuffix(lower, ".pyc") || strings.HasSuffix(lower, ".pyo")
	}
	return false
}

func readSkillsManifest(path string) (*skillsManifest, error) {
	if err := checkNoLink(path); err != nil {
		return nil, skillErr(route.CodeSkillInstallConflict, "%s", err.Error())
	}
	raw, err := os.ReadFile(path)
	if err != nil {
		return nil, skillErr(route.CodeSkillInstallConflict, "cannot read %s: %v", path, err)
	}
	var m skillsManifest
	if err := json.Unmarshal(raw, &m); err != nil {
		return nil, skillErr(route.CodeSkillInstallConflict, "invalid %s: %v", path, err)
	}
	if m.SchemaVersion != skillsSchemaVersion {
		return nil, skillErr(route.CodeSkillInstallConflict, "%s has unsupported schema_version %d (want %d)", path, m.SchemaVersion, skillsSchemaVersion)
	}
	if m.Skills == nil {
		m.Skills = map[string][]skillFileEntry{}
	}
	for skillName, entries := range m.Skills {
		if !isSafeSkillName(skillName) {
			return nil, skillErr(route.CodeSkillInstallConflict, "%s contains invalid skill name %q", path, skillName)
		}
		for _, entry := range entries {
			if !isSafeRelPosix(entry.Path) || !strings.HasPrefix(entry.Path, skillName+"/") {
				return nil, skillErr(route.CodeSkillInstallConflict, "%s contains unsafe path %q for skill %s", path, entry.Path, skillName)
			}
		}
	}
	return &m, nil
}

func readAndValidateLegacyShimManifest(target, legacyPath, goos string) (*legacyShimManifest, error) {
	raw, err := os.ReadFile(legacyPath)
	if err != nil {
		return nil, skillErr(route.CodeSkillInstallConflict, "cannot read legacy shim manifest %s: %v", legacyPath, err)
	}
	var lm legacyShimManifest
	if err := json.Unmarshal(raw, &lm); err != nil || len(lm.OwnedFiles) == 0 {
		return nil, skillErr(route.CodeSkillInstallConflict, "invalid legacy shim manifest %s: %v", legacyPath, err)
	}
	skillRoot := filepath.Join(target, legacyShimSkillName)
	for _, entry := range lm.OwnedFiles {
		full := filepath.Join(target, filepath.FromSlash(entry.Path))
		if !isSafeRelPosix(entry.Path) || !strings.HasPrefix(entry.Path, legacyShimSkillName+"/") || !pathWithin(skillRoot, full, goos) {
			return nil, skillErr(route.CodeSkillInstallConflict, "legacy shim manifest %s contains invalid owned path %q", legacyPath, entry.Path)
		}
		if err := assertNoLinkComponents(full); err != nil {
			return nil, skillErr(route.CodeSkillInstallConflict, "%s", err.Error())
		}
	}
	return &lm, nil
}

func removeManagedSkills(target string, skills map[string][]skillFileEntry, keep map[string]skillSourceFile, dirs map[string]bool) (int, error) {
	removed := 0
	for skillName, entries := range skills {
		dirs[filepath.Join(target, skillName)] = true
		for _, entry := range entries {
			if _, ok := keep[entry.Path]; ok {
				continue
			}
			dst := filepath.Join(target, filepath.FromSlash(entry.Path))
			if ok, err := removeSafeFile(dst); err != nil {
				return removed, err
			} else if ok {
				removed++
			}
			for cur := filepath.Dir(dst); cur != filepath.Clean(target) && filepath.Dir(cur) != cur; cur = filepath.Dir(cur) {
				dirs[cur] = true
			}
		}
	}
	return removed, nil
}

func validateSkillTargetPath(rawTarget, runtimeRoot, home, goos string) (string, error) {
	if rawTarget == "" || !filepath.IsAbs(rawTarget) {
		return "", skillErr(route.CodeConfigInvalid, "skill target must be an absolute path: %q", rawTarget)
	}
	clean := filepath.Clean(rawTarget)
	if filepath.Dir(clean) == clean {
		return "", skillErr(route.CodeConfigInvalid, "refusing to use filesystem root as skill target: %s", clean)
	}
	if home != "" && pathCompareKey(clean, goos) == pathCompareKey(home, goos) {
		return "", skillErr(route.CodeConfigInvalid, "refusing to use home directory as skill target: %s", clean)
	}
	if runtimeRoot != "" && pathWithin(runtimeRoot, clean, goos) {
		return "", skillErr(route.CodeConfigInvalid, "refusing skill target inside runtime root %s: %s", runtimeRoot, clean)
	}
	if err := assertNoLinkComponents(clean); err != nil {
		return "", skillErr(route.CodeConfigInvalid, "%s", err.Error())
	}
	return clean, nil
}

func checkNoLink(path string) error {
	if linked, err := isLinkOrReparse(path); err != nil {
		return fmt.Errorf("cannot inspect %s: %w", path, err)
	} else if linked {
		return fmt.Errorf("refusing symlink or reparse point: %s", path)
	}
	return nil
}

func assertNoLinkComponents(path string) error {
	var chain []string
	for cur := filepath.Clean(path); ; cur = filepath.Dir(cur) {
		chain = append(chain, cur)
		if filepath.Dir(cur) == cur {
			break
		}
	}
	for i := len(chain) - 1; i >= 0; i-- {
		if err := checkNoLink(chain[i]); err != nil {
			return err
		}
	}
	return nil
}

func ensureNoLinkInTree(root string) error {
	if err := checkNoLink(root); err != nil {
		return err
	}
	fi, err := os.Lstat(root)
	if errors.Is(err, fs.ErrNotExist) || (err == nil && !fi.IsDir()) {
		return nil
	}
	if err != nil {
		return fmt.Errorf("cannot inspect %s: %w", root, err)
	}
	return filepath.WalkDir(root, func(path string, d fs.DirEntry, walkErr error) error {
		if walkErr != nil {
			return walkErr
		}
		if d.Type()&fs.ModeSymlink != 0 {
			return fmt.Errorf("refusing symlink inside managed skill directory: %s", path)
		}
		return checkNoLink(path)
	})
}

func pathExistsNoFollow(path string) (bool, error) {
	if err := checkNoLink(path); err != nil {
		return false, skillErr(route.CodeSkillInstallConflict, "%s", err.Error())
	}
	if _, err := os.Lstat(path); errors.Is(err, fs.ErrNotExist) {
		return false, nil
	} else if err != nil {
		return false, skillErr(route.CodeSkillInstallConflict, "cannot inspect %s: %v", path, err)
	}
	return true, nil
}

func removeSafeFile(path string) (bool, error) {
	if err := checkNoLink(path); err != nil {
		return false, skillErr(route.CodeSkillInstallConflict, "%s", err.Error())
	}
	if fi, err := os.Lstat(path); errors.Is(err, fs.ErrNotExist) {
		return false, nil
	} else if err != nil {
		return false, stagingError("cannot inspect %s: %v", path, err)
	} else if fi.IsDir() {
		return false, skillErr(route.CodeSkillInstallConflict, "expected file but found directory: %s", path)
	}
	if err := os.Remove(path); err != nil {
		return false, stagingError("cannot remove %s: %v", path, err)
	}
	return true, nil
}

func removeEmptyDirsDeepestFirst(dirs map[string]bool, stop, goos string) {
	stopKey := pathCompareKey(stop, goos)
	list := make([]string, 0, len(dirs))
	for d := range dirs {
		if clean := filepath.Clean(d); pathCompareKey(clean, goos) != stopKey && pathWithin(stop, clean, goos) {
			list = append(list, clean)
		}
	}
	sort.Slice(list, func(i, j int) bool { return len(list[i]) > len(list[j]) })
	for _, d := range list {
		if checkNoLink(d) == nil {
			_ = os.Remove(d)
		}
	}
}

func atomicWriteFile(dst string, data []byte) error {
	tmp, err := os.CreateTemp(filepath.Dir(dst), ".idevstd-tmp-*")
	if err != nil {
		return stagingError("create temp for %s: %v", dst, err)
	}
	tmpName, ok := tmp.Name(), false
	defer func() {
		if !ok {
			_ = os.Remove(tmpName)
		}
	}()
	if _, err := tmp.Write(data); err != nil {
		_ = tmp.Close()
		return stagingError("write %s: %v", tmpName, err)
	}
	if err := tmp.Close(); err != nil {
		return stagingError("close %s: %v", tmpName, err)
	}
	if err := os.Chmod(tmpName, 0o644); err != nil {
		return stagingError("chmod %s: %v", tmpName, err)
	}
	if err := os.Rename(tmpName, dst); err != nil {
		return stagingError("replace %s: %v", dst, err)
	}
	ok = true
	return nil
}

func fileSHA256(path string) (string, error) {
	f, err := os.Open(path)
	if err != nil {
		return "", err
	}
	defer f.Close()
	h := sha256.New()
	if _, err := io.Copy(h, f); err != nil {
		return "", err
	}
	return "sha256:" + hex.EncodeToString(h.Sum(nil)), nil
}

func fileMatchesSHA256(path, want string) (bool, error) {
	if err := checkNoLink(path); err != nil {
		return false, err
	}
	if fi, err := os.Lstat(path); errors.Is(err, fs.ErrNotExist) || (err == nil && fi.IsDir()) {
		return false, nil
	} else if err != nil {
		return false, err
	}
	got, err := fileSHA256(path)
	return err == nil && got == want, err
}

func manifestsEqual(a, b skillsManifest, goos string) bool {
	a.Target, b.Target = pathCompareKey(a.Target, goos), pathCompareKey(b.Target, goos)
	return reflect.DeepEqual(a, b)
}

func isSafeSkillName(name string) bool {
	return name != "" && name != "." && name != ".." && !strings.ContainsAny(name, `/\:`)
}
func isSafeRelPosix(rel string) bool {
	if rel == "" || strings.HasPrefix(rel, "/") || strings.Contains(rel, `\`) || (len(rel) >= 2 && rel[1] == ':') {
		return false
	}
	for _, seg := range strings.Split(rel, "/") {
		if seg == "" || seg == "." || seg == ".." {
			return false
		}
	}
	return true
}
func pathCompareKey(path, goos string) string {
	clean := filepath.Clean(path)
	if goos == "windows" {
		return strings.ToLower(clean)
	}
	return clean
}
func pathWithin(base, target, goos string) bool {
	return route.Contains(pathCompareKey(base, goos), pathCompareKey(target, goos))
}
