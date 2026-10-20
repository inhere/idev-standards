package cli

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"strings"

	"github.com/inhere/idev-standards/internal/fetch"
	"github.com/inhere/idev-standards/internal/route"
)

var packNameRe = regexp.MustCompile(`^[a-z][a-z0-9-]*$`)

// packManifest is the part of rule-pack.json that fetching needs. Whether the
// pack is valid is decided by the validator runtime inside promotion.
type packManifest struct {
	Name    string `json:"name"`
	Version string `json:"version"`
	CoreMin string `json:"core_min"`
}

// pack dispatches `idevstd pack add|install|list|use|update`.
func (a *App) pack(o options) (int, error) {
	if len(o.rest) == 0 {
		a.usage()
		return 2, nil
	}
	args := o.rest[1:]
	switch o.rest[0] {
	case "add":
		return a.packAdd(args)
	case "install":
		return a.packInstall(args)
	case "list":
		return a.packList(args)
	case "use":
		return a.packUse(args)
	case "update":
		return a.packUpdate(args)
	default:
		a.usage()
		return 2, nil
	}
}

// packAdd registers a rule pack source: `pack add <url> [--replace]`. The pack
// name comes from rule-pack.json at the highest SemVer tag, never from the user.
func (a *App) packAdd(args []string) (int, error) {
	f, ok := parseFlagArgs(args, nil, []string{"--replace"})
	if !ok || len(f.pos) != 1 {
		a.usage()
		return 2, nil
	}
	result, err := a.registerPack(f.pos[0], f.bools["--replace"])
	if err != nil {
		return 0, err
	}
	return 0, writeJSON(a.Stdout, result)
}

// registerPack validates a pack source and records it in the config; the pack
// name comes from rule-pack.json at the highest SemVer tag.
func (a *App) registerPack(source string, replace bool) (map[string]string, error) {
	configPath, config, err := a.loadConfig()
	if err != nil {
		return nil, err
	}
	client, err := a.newClient()
	if err != nil {
		return nil, err
	}
	if _, err := a.LookPath("git"); err != nil {
		return nil, stagingError("git not found on PATH: %v", err)
	}
	remote, fetchErr := client.RemoteTags(source)
	if fetchErr != nil {
		return nil, fetchErr
	}
	latest, found := fetch.Highest(remote)
	if !found {
		return nil, &route.Error{Code: route.CodePackTagMissing,
			Message: fmt.Sprintf("%s has no SemVer tag (v<major>.<minor>.<patch>)", source),
			Next:    "ask the pack maintainer to tag a release, then run: idevstd pack add " + source}
	}
	token, err := randomToken()
	if err != nil {
		return nil, stagingError("cannot create a staging token: %v", err)
	}
	probe := client.MirrorDir(fetch.KindPack, ".add-"+token)
	defer installRemoveAll(probe)
	if fetchErr := client.Sync(probe, source); fetchErr != nil {
		return nil, fetchErr
	}
	tag, _, err := client.LocalTag(probe, latest.Version)
	if err != nil {
		return nil, fetch.FetchFailed(source, err.Error())
	}
	raw, err := client.Show(probe, tag.Commit, "rule-pack.json")
	if err != nil {
		return nil, &route.Error{Code: route.CodePackTagMissing,
			Message: fmt.Sprintf("tag %s of %s has no rule-pack.json: %v", tag.Name, source, err),
			Next:    "ask the pack maintainer for a tag that contains rule-pack.json"}
	}
	var manifest packManifest
	if json.Unmarshal(raw, &manifest) != nil || !packNameRe.MatchString(manifest.Name) {
		return nil, &route.Error{Code: route.CodePackTagMissing,
			Message: fmt.Sprintf("rule-pack.json at tag %s of %s has no valid name", tag.Name, source),
			Next:    "ask the pack maintainer to fix rule-pack.json"}
	}
	name := manifest.Name
	existing := config[route.PackSourceKey(name)]
	if existing != "" && existing != source && !replace {
		return nil, &route.Error{Code: route.CodePackSourceConflict,
			Message: fmt.Sprintf("pack %s is already registered with source %s", name, existing),
			Next:    "idevstd pack add " + shellQuote(source) + " --replace"}
	}
	unlock, lockErr := client.Lock(fetch.KindPack, name)
	if lockErr != nil {
		return nil, lockErr
	}
	defer unlock()
	mirror := client.MirrorDir(fetch.KindPack, name)
	if err := installRemoveAll(mirror); err != nil {
		return nil, fetch.FetchFailed(mirror, "cannot replace the old mirror: "+err.Error())
	}
	if err := os.Rename(probe, mirror); err != nil {
		return nil, fetch.FetchFailed(mirror, "cannot move the new mirror into place: "+err.Error())
	}
	status := "ADDED"
	if existing == source {
		status = "UNCHANGED"
	}
	config[route.PackSourceKey(name)] = source
	if err := route.SaveConfig(configPath, config); err != nil {
		return nil, err
	}
	return map[string]string{
		"status": status, "pack": name, "source": source,
		"latest_version": latest.Version, "config_path": configPath,
	}, nil
}

// parsePackSpec splits `name[@version]`.
func parsePackSpec(spec string) (name, version string, ok bool) {
	name, version, hasVersion := strings.Cut(spec, "@")
	if !packNameRe.MatchString(name) || (hasVersion && !route.IsStrictSemver(version)) {
		return "", "", false
	}
	return name, version, true
}

// packInstall implements `pack install <name>[@<ver>]`.
func (a *App) packInstall(args []string) (int, error) {
	f, ok := parseFlagArgs(args, []string{"--releases-root", "--workspace"}, nil)
	if !ok || len(f.pos) != 1 {
		a.usage()
		return 2, nil
	}
	name, version, ok := parsePackSpec(f.pos[0])
	if !ok {
		a.usage()
		return 2, nil
	}
	t, err := a.newTools(f.value("--releases-root"))
	if err != nil {
		return 0, err
	}
	workspace, err := a.absWorkspace(f.value("--workspace"))
	if err != nil {
		return 0, err
	}
	res, err := a.installPack(t, name, version, workspace)
	if err != nil {
		return 0, err
	}
	status := "INSTALLED"
	if res.Already {
		status = "ALREADY_INSTALLED"
	}
	return 0, writeJSON(a.Stdout, map[string]string{
		"status": status, "pack": res.Name, "release": res.Release,
		"revision": res.Revision, "target_path": res.Path,
	})
}

// packList implements `pack list`: registered sources and installed versions.
func (a *App) packList(args []string) (int, error) {
	f, ok := parseFlagArgs(args, []string{"--releases-root"}, nil)
	if !ok || len(f.pos) != 0 {
		a.usage()
		return 2, nil
	}
	_, config, err := a.loadConfig()
	if err != nil {
		return 0, err
	}
	root, _, err := a.releasesRoot(f.value("--releases-root"), config)
	if err != nil {
		return 0, err
	}
	names := route.PackNames(config)
	for _, installed := range packNameDirs(filepath.Join(root, "packs")) {
		found := false
		for _, n := range names {
			found = found || n == installed
		}
		if !found {
			names = append(names, installed)
		}
	}
	packs := []map[string]any{}
	for _, name := range names {
		versions := semverDirs(filepath.Join(root, "packs", name))
		if versions == nil {
			versions = []string{}
		}
		packs = append(packs, map[string]any{"name": name, "source": config[route.PackSourceKey(name)], "installed": versions})
	}
	return 0, writeJSON(a.Stdout, map[string]any{"releases_root": root, "packs": packs})
}

// packNameDirs lists the pack-name directories under <root>/packs.
func packNameDirs(dir string) []string {
	entries, err := os.ReadDir(dir)
	if err != nil {
		return nil
	}
	var names []string
	for _, e := range entries {
		if e.IsDir() && packNameRe.MatchString(e.Name()) {
			names = append(names, e.Name())
		}
	}
	return names
}

// packInstalled is the outcome of installing one rule pack release.
type packInstalled struct {
	Name     string
	Release  string
	Revision string
	Path     string
	Already  bool
}

// installPack makes <releases root>/packs/<name>/<version> exist (version ""
// means the highest tag of the source, which needs the network). A tag that is
// already in the local mirror needs no network. Cloning, tag selection and
// locking happen here; whether the pack is clean, detached, valid for its
// validator core and unchanged is decided by promotion --pack.
func (a *App) installPack(t *tools, name, version, workspace string) (packInstalled, error) {
	return a.installPackAt(t, name, version, workspace, "")
}

// installPackAt is installPack with an optional expected revision: a tag that
// resolves to another commit is refused before anything is installed (sync
// reproduces a workspace pin, so the tag must still point at the pinned commit).
func (a *App) installPackAt(t *tools, name, version, workspace, wantRevision string) (packInstalled, error) {
	source := t.config[route.PackSourceKey(name)]
	if source == "" {
		return packInstalled{}, &route.Error{Code: route.CodePackSourceMissing,
			Message: fmt.Sprintf("rule pack %q has no registered source", name),
			Next:    "idevstd pack add <git url of " + name + ">"}
	}
	unlock, lockErr := t.client.Lock(fetch.KindPack, name)
	if lockErr != nil {
		return packInstalled{}, lockErr
	}
	defer unlock()
	mirror := t.client.MirrorDir(fetch.KindPack, name)
	tag, err := a.resolveSourceTag(t, mirror, source, version, "idevstd pack update")
	if err != nil {
		return packInstalled{}, err
	}
	if wantRevision != "" && tag.Commit != wantRevision {
		return packInstalled{}, revisionMismatch("rule pack "+name+"@"+tag.Version, wantRevision, tag.Commit, source, "idevstd pack update")
	}
	var manifest packManifest
	if raw, showErr := t.client.Show(mirror, tag.Commit, "rule-pack.json"); showErr == nil {
		json.Unmarshal(raw, &manifest) // a bad manifest is promotion's to report
	}
	validator, err := a.pickValidator(t, workspace, manifest.CoreMin)
	if err != nil {
		return packInstalled{}, err
	}
	packRoot := filepath.Join(t.root, "packs", name)
	if err := os.MkdirAll(packRoot, 0o755); err != nil {
		return packInstalled{}, stagingError("cannot create %s: %v", packRoot, err)
	}
	staging, cleanup, err := a.makeStaging(t.root)
	if err != nil {
		return packInstalled{}, err
	}
	defer cleanup()
	repo := filepath.Join(staging, "repo")
	if err := t.client.Stage(mirror, tag.Commit, repo); err != nil {
		return packInstalled{}, stagingError("%v", err)
	}
	script := filepath.Join(route.PluginRoot(filepath.Join(t.root, validator)), "scripts", "runtime_release_promotion.py")
	promotion := append(append([]string{}, t.python[1:]...), script,
		"--source", repo, "--releases-root", packRoot, "--release", tag.Version, "--revision", tag.Commit,
		"--pack", "--validator-release", validator)
	result, err := a.runPromotion(t.python[0], promotion, false)
	if err != nil {
		return packInstalled{}, err
	}
	if result.Exit != 0 {
		return packInstalled{}, a.promotionFailure(result, name+"@"+tag.Version, source)
	}
	return packInstalled{Name: name, Release: tag.Version, Revision: tag.Commit,
		Path: filepath.Join(packRoot, tag.Version), Already: result.Already}, nil
}

// resolveSourceTag finds the tag to install in the mirror. An exact version
// already present is used offline; otherwise (or for "latest") the mirror is
// synced from the source first.
func (a *App) resolveSourceTag(t *tools, mirror, source, version, missingNext string) (fetch.Tag, error) {
	if version != "" {
		if tag, ok, err := t.client.LocalTag(mirror, version); err != nil {
			return fetch.Tag{}, fetch.FetchFailed(mirror, err.Error())
		} else if ok {
			return tag, nil
		}
	}
	if e := t.client.Sync(mirror, source); e != nil {
		return fetch.Tag{}, e
	}
	if version != "" {
		tag, ok, err := t.client.LocalTag(mirror, version)
		if err != nil {
			return fetch.Tag{}, fetch.FetchFailed(mirror, err.Error())
		}
		if !ok {
			return fetch.Tag{}, &route.Error{Code: route.CodePackTagMissing,
				Message: fmt.Sprintf("tag v%s does not exist in %s", version, source), Next: missingNext}
		}
		return tag, nil
	}
	tags, err := t.client.LocalTags(mirror)
	if err != nil {
		return fetch.Tag{}, fetch.FetchFailed(mirror, err.Error())
	}
	tag, found := fetch.Highest(tags)
	if !found {
		return fetch.Tag{}, &route.Error{Code: route.CodePackTagMissing,
			Message: fmt.Sprintf("%s has no SemVer tag (v<major>.<minor>.<patch>)", source),
			Next:    "ask the maintainer to tag a release"}
	}
	return tag, nil
}

// promotionFailure maps the promotion errors that have a recovery command to
// Go errors; everything else is printed untouched with promotion's exit code.
func (a *App) promotionFailure(r promotionResult, what, source string) error {
	switch r.ErrCode {
	case "STANDARDS_RUNTIME_VERSION_CONFLICT":
		return &route.Error{Code: route.CodePackTagMoved,
			Message: fmt.Sprintf("%s is already installed with a different revision than the tag in %s now points to; the installed copy is not replaced", what, source),
			Next:    "contact the maintainer of " + source + " (a published tag must not move)"}
	case "RULE_PACK_CORE_TOO_OLD":
		return &route.Error{Code: route.Code(r.ErrCode),
			Message: fmt.Sprintf("%s needs a newer core than any installed validator", what), Next: "idevstd upgrade"}
	}
	a.Stdout.Write(r.Stdout)
	a.Stderr.Write(r.Stderr)
	if r.Exit == 0 {
		return passthroughExit(route.ExitError)
	}
	return passthroughExit(r.Exit)
}

// pickValidator chooses the installed core that validates a pack: the
// workspace pin's core when it satisfies core_min, else the highest installed
// core that does, else stable. Capabilities beyond core_min are not needed:
// `validate --rule-pack` exists in every release that supports packs at all.
func (a *App) pickValidator(t *tools, workspace, coreMin string) (string, error) {
	satisfies := func(v string) bool { return coreMin == "" || route.CompareSemver(v, coreMin) >= 0 }
	installed := t.installedReleases()
	has := func(v string) bool {
		for _, r := range installed {
			if r == v {
				return true
			}
		}
		return false
	}
	if manifest, err := route.FindManifest(workspace); err == nil {
		if pin, pinErr := route.ReadPin(manifest); pinErr == nil && has(pin) && satisfies(pin) {
			return pin, nil
		}
	}
	for _, v := range installed {
		if satisfies(v) {
			return v, nil
		}
	}
	raw, err := os.ReadFile(filepath.Join(t.root, route.StablePointerFile))
	if v := strings.TrimSpace(string(raw)); err == nil && route.IsStrictSemver(v) && has(v) {
		return v, nil
	}
	return "", &route.Error{Code: route.CodeReleaseDirMissing,
		Message: "no installed core release can validate the rule pack in " + t.root, Next: "idevstd setup"}
}

// ensurePack returns the highest installed version of a pack, installing the
// latest tag when none is installed yet.
func (a *App) ensurePack(t *tools, name, workspace string) (string, error) {
	if installed := t.installedPacks(name); len(installed) > 0 {
		return installed[0], nil
	}
	res, err := a.installPack(t, name, "", workspace)
	if err != nil {
		return "", err
	}
	return res.Release, nil
}

// installCore installs a non-embedded core release from core.source (DV-P1)
// through the same mirror/staging mechanism as packs; the embedded release is
// installed offline instead.
func (a *App) installCore(t *tools, version string) error {
	return a.installCoreAt(t, version, "")
}

// installCoreAt is installCore with an optional expected revision (see
// installPackAt).
func (a *App) installCoreAt(t *tools, version, wantRevision string) error {
	if _, meta, ok := a.embeddedRuntime(); ok && meta.Release == version {
		if wantRevision != "" && meta.Revision != wantRevision {
			return revisionMismatch("core "+version, wantRevision, meta.Revision, "this idevstd binary", "idevstd upgrade")
		}
		_, exit, err := a.installEmbedded(t.root, true)
		if err != nil {
			return err
		}
		if exit != 0 {
			return passthroughExit(exit)
		}
		return nil
	}
	source := t.config[route.CoreSourceKey]
	if source == "" {
		return &route.Error{Code: route.CodeCoreSourceMissing,
			Message: fmt.Sprintf("core %s is not installed and is not the embedded release, and core.source is not set", version)}
	}
	unlock, lockErr := t.client.Lock(fetch.KindCore, fetch.CoreName)
	if lockErr != nil {
		return lockErr
	}
	defer unlock()
	mirror := t.client.MirrorDir(fetch.KindCore, fetch.CoreName)
	tag, err := a.resolveSourceTag(t, mirror, source, version, "git ls-remote --tags "+source)
	if err != nil {
		return err
	}
	if wantRevision != "" && tag.Commit != wantRevision {
		return revisionMismatch("core "+version, wantRevision, tag.Commit, source, "idevstd upgrade")
	}
	staging, cleanup, err := a.makeStaging(t.root)
	if err != nil {
		return err
	}
	defer cleanup()
	repo := filepath.Join(staging, "repo")
	if err := t.client.Stage(mirror, tag.Commit, repo); err != nil {
		return stagingError("%v", err)
	}
	script := filepath.Join(route.PluginRoot(repo), "scripts", "runtime_release_promotion.py")
	promotion := append(append([]string{}, t.python[1:]...), script,
		"--source", repo, "--releases-root", t.root, "--release", version, "--revision", tag.Commit)
	result, err := a.runPromotion(t.python[0], promotion, false)
	if err != nil {
		return err
	}
	if result.Exit != 0 {
		return a.promotionFailure(result, "core "+version, source)
	}
	a.ensureStable(t.root, version)
	return nil
}

// revisionMismatch reports that the revision a source now provides differs
// from the revision the workspace pins; nothing is installed.
func revisionMismatch(what, pinned, got, source, next string) error {
	return &route.Error{Code: route.CodeRevisionMismatch,
		Message: fmt.Sprintf("%s: the workspace pins revision %s but %s provides %s", what, shortRevision(pinned), source, shortRevision(got)),
		Next:    next}
}
