package cli

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"

	"github.com/inhere/idev-standards/internal/fetch"
	"github.com/inhere/idev-standards/internal/route"
)

var packNameRe = regexp.MustCompile(`^[a-z][a-z0-9-]*$`)

// packManifest is the part of rule-pack.json that registration and listing read.
type packManifest struct {
	Name    string `json:"name"`
	Version string `json:"version"`
	CoreMin string `json:"core_min"`
}

// pack dispatches `idevstd pack add|install|update|list|use`.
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
	case "update":
		return a.packUpdate(args)
	case "list":
		return a.packList(args)
	case "use":
		return a.packUse(args)
	default:
		a.usage()
		return 2, nil
	}
}

// packAdd registers a rule pack source: `pack add <url> [--replace]`. The pack
// name comes from rule-pack.json at the highest SemVer tag.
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

// registerPack validates a pack source, keeps its bare mirror, and records it
// in config.json; the pack name comes from rule-pack.json at the highest SemVer tag.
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
		return nil, &route.Error{
			Code:    route.CodePackTagMissing,
			Message: fmt.Sprintf("%s has no SemVer tag (v<major>.<minor>.<patch>)", source),
			Next:    "ask the pack maintainer to tag a release, then run: idevstd pack add " + source,
		}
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
		return nil, &route.Error{
			Code:    route.CodePackTagMissing,
			Message: fmt.Sprintf("tag %s of %s has no rule-pack.json: %v", tag.Name, source, err),
			Next:    "ask the pack maintainer for a tag that contains rule-pack.json",
		}
	}
	var manifest packManifest
	if json.Unmarshal(raw, &manifest) != nil || !packNameRe.MatchString(manifest.Name) {
		return nil, &route.Error{
			Code:    route.CodePackTagMissing,
			Message: fmt.Sprintf("rule-pack.json at tag %s of %s has no valid name", tag.Name, source),
			Next:    "ask the pack maintainer to fix rule-pack.json",
		}
	}
	name := manifest.Name
	existing := config[route.PackSourceKey(name)]
	if existing != "" && existing != source && !replace {
		return nil, &route.Error{
			Code:    route.CodePackSourceConflict,
			Message: fmt.Sprintf("pack %s is already registered with source %s", name, existing),
			Next:    "idevstd pack add " + shellQuote(source) + " --replace",
		}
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

// packInstall implements `pack install <name> [--runtime-root <dir>]`.
func (a *App) packInstall(args []string) (int, error) {
	f, ok := parseFlagArgs(args, []string{"--runtime-root"}, nil)
	if !ok || len(f.pos) != 1 || !packNameRe.MatchString(f.pos[0]) {
		a.usage()
		return 2, nil
	}
	t, err := a.newTools(f.value("--runtime-root"))
	if err != nil {
		return 0, err
	}
	if err := t.requireResolver(); err != nil {
		return 0, err
	}
	res, err := a.installPackLatest(t, f.pos[0])
	if err != nil {
		return 0, err
	}
	return 0, writeJSON(a.Stdout, res)
}

// packUpdate implements `pack update [name] [--runtime-root <dir>]`.
// With no name it updates every registered rule pack.
func (a *App) packUpdate(args []string) (int, error) {
	f, ok := parseFlagArgs(args, []string{"--runtime-root"}, nil)
	if !ok || len(f.pos) > 1 {
		a.usage()
		return 2, nil
	}
	t, err := a.newTools(f.value("--runtime-root"))
	if err != nil {
		return 0, err
	}
	if err := t.requireResolver(); err != nil {
		return 0, err
	}
	var names []string
	if len(f.pos) == 1 {
		if !packNameRe.MatchString(f.pos[0]) {
			a.usage()
			return 2, nil
		}
		names = []string{f.pos[0]}
	} else {
		names = route.PackNames(t.config)
	}
	results := make([]packInstalled, 0, len(names))
	overall := "UP_TO_DATE"
	for _, name := range names {
		res, err := a.installPackLatest(t, name)
		if err != nil {
			return 0, err
		}
		if res.Status == "INSTALLED" || res.Status == "UPDATED" {
			overall = "UPDATED"
		}
		results = append(results, res)
	}
	return 0, writeJSON(a.Stdout, map[string]any{"status": overall, "packs": results})
}

// packList implements `pack list`: registered sources and installed single-version packs.
func (a *App) packList(args []string) (int, error) {
	f, ok := parseFlagArgs(args, nil, nil)
	if !ok || len(f.pos) != 0 {
		a.usage()
		return 2, nil
	}
	_, config, err := a.loadConfig()
	if err != nil {
		return 0, err
	}
	packsRoot, _, err := route.PacksRoot(a.Getenv, a.globalDir())
	if err != nil {
		return 0, err
	}
	nameSet := map[string]bool{}
	for _, n := range route.PackNames(config) {
		nameSet[n] = true
	}
	for _, n := range packNameDirs(packsRoot) {
		nameSet[n] = true
	}
	names := sortedKeys(nameSet)
	packs := make([]map[string]any, 0, len(names))
	for _, name := range names {
		dir := filepath.Join(packsRoot, name)
		entry := map[string]any{
			"name":      name,
			"source":    config[route.PackSourceKey(name)],
			"installed": false,
			"version":   "",
			"revision":  "",
			"path":      dir,
		}
		if info, statErr := os.Stat(dir); statErr == nil && info.IsDir() {
			entry["installed"] = true
			if m := readPackManifest(dir); m != nil {
				entry["version"] = m.Version
			}
			if head, hErr := a.gitHead(dir); hErr == nil {
				entry["revision"] = head
			}
		}
		packs = append(packs, entry)
	}
	return 0, writeJSON(a.Stdout, map[string]any{"packs_root": packsRoot, "packs": packs})
}

// packUse implements `pack use <name>:<profile>... [--workspace <dir>] [--rule-pack <name>] [--runtime-root <dir>] [--yes]`.
func (a *App) packUse(args []string) (int, error) {
	f, ok := parseFlagArgs(args, []string{"--workspace", "--rule-pack", "--runtime-root"}, []string{"--yes"})
	if !ok || (len(f.pos) == 0 && f.value("--rule-pack") == "") {
		a.usage()
		return 2, nil
	}
	workspace, err := a.absWorkspace(f.value("--workspace"))
	if err != nil {
		return 0, err
	}
	t, err := a.newTools(f.value("--runtime-root"))
	if err != nil {
		return 0, err
	}
	if err := t.requireResolver(); err != nil {
		return 0, err
	}
	packName := f.value("--rule-pack")
	if packName != "" {
		packName, _, _ = strings.Cut(packName, "@")
	} else {
		packName = packOfProfiles(f.pos)
	}
	if packName == "" || !packNameRe.MatchString(packName) {
		a.usage()
		return 2, nil
	}
	if _, err := a.ensurePack(t, packName); err != nil {
		return 0, err
	}
	cmdArgs := []string{"pack-use", "--workspace", workspace, "--standards-root", t.pluginRoot, "--consumer-mode", "--rule-pack", packName}
	for _, p := range f.pos {
		cmdArgs = append(cmdArgs, "--profile", p)
	}
	return a.previewAndApply(t, step{
		title:       "pack-use",
		previewArgs: cmdArgs,
		summary:     packUseSummary,
		sameCommand: withYes("pack", append([]string{"use"}, args...)),
		yes:         f.bools["--yes"],
	})
}

func packUseSummary(r map[string]any) string {
	var b strings.Builder
	fmt.Fprintf(&b, "pack-use %s\n", statusWord(r))
	fmt.Fprintf(&b, "  workspace: %v\n", r["workspace_root"])
	if pack, ok := r["rule_pack"].(string); ok && pack != "" {
		fmt.Fprintf(&b, "  rule pack: %s\n", pack)
	}
	if after, ok := r["after"].(map[string]any); ok {
		fmt.Fprintf(&b, "  profiles:  %s\n", joinAny(after["profiles"]))
	}
	fmt.Fprintf(&b, "  files:     %s", fileActions(r))
	return b.String()
}

// packNameDirs lists the valid pack-name directories under packsRoot.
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
	sort.Strings(names)
	return names
}

func readPackManifest(dir string) *packManifest {
	raw, err := os.ReadFile(filepath.Join(dir, "rule-pack.json"))
	if err != nil {
		return nil
	}
	var m packManifest
	if json.Unmarshal(raw, &m) != nil {
		return nil
	}
	return &m
}

// packInstalled is the outcome of installing or updating one single-version rule pack.
type packInstalled struct {
	Status   string `json:"status"`
	Name     string `json:"pack"`
	Version  string `json:"version"`
	Revision string `json:"revision"`
	Path     string `json:"target_path"`
}

// installPackLatest fetches the latest SemVer tag of name from packs.<name>.source,
// validates it against the current runtime via `standards.py validate --rule-pack`,
// and atomically swaps it into <packsRoot>/<name> via replaceDir.
func (a *App) installPackLatest(t *tools, name string) (packInstalled, error) {
	source := t.config[route.PackSourceKey(name)]
	if source == "" {
		return packInstalled{}, &route.Error{
			Code:    route.CodePackSourceMissing,
			Message: fmt.Sprintf("rule pack %q has no registered source", name),
			Next:    "idevstd pack add <git url of " + name + ">",
		}
	}
	unlock, lockErr := t.client.Lock(fetch.KindPack, name)
	if lockErr != nil {
		return packInstalled{}, lockErr
	}
	defer unlock()
	mirror := t.client.MirrorDir(fetch.KindPack, name)
	tag, err := a.resolveLatestTag(t, mirror, source)
	if err != nil {
		return packInstalled{}, err
	}
	target := filepath.Join(t.packsRoot, name)
	existed := false
	if info, statErr := os.Stat(target); statErr == nil && info.IsDir() {
		existed = true
		if head, hErr := a.gitHead(target); hErr == nil && head == tag.Commit {
			return packInstalled{Status: "UP_TO_DATE", Name: name, Version: tag.Version, Revision: tag.Commit, Path: target}, nil
		}
	}
	staging, cleanup, err := a.makeStaging(t.packsRoot, "."+name+"-new-")
	if err != nil {
		return packInstalled{}, err
	}
	defer cleanup()
	repo := filepath.Join(staging, "repo")
	if err := t.client.Stage(mirror, tag.Commit, repo); err != nil {
		return packInstalled{}, stagingError("%v", err)
	}
	if err := a.validateRulePack(t, repo, name+"@"+tag.Version); err != nil {
		return packInstalled{}, err
	}
	if err := replaceDir(t.packsRoot, name, repo); err != nil {
		return packInstalled{}, stagingError("cannot install rule pack %s into %s: %v", name, target, err)
	}
	status := "INSTALLED"
	if existed {
		status = "UPDATED"
	}
	return packInstalled{Status: status, Name: name, Version: tag.Version, Revision: tag.Commit, Path: target}, nil
}

func (a *App) validateRulePack(t *tools, stagedPackDir, label string) error {
	args := []string{"validate", "--rule-pack", stagedPackDir, "--standards-root", t.pluginRoot, "--consumer-mode"}
	res, err := a.runResolver(t, args)
	if err != nil {
		return err
	}
	if res.Exit == 0 {
		return nil
	}
	var doc struct {
		Errors []struct {
			Code    string `json:"code"`
			Message string `json:"message"`
		} `json:"errors"`
	}
	if json.Unmarshal(res.Stdout, &doc) == nil {
		for _, e := range doc.Errors {
			if e.Code == "RULE_PACK_CORE_TOO_OLD" {
				return &route.Error{
					Code:    route.Code(e.Code),
					Message: fmt.Sprintf("%s needs a newer runtime than %s", label, t.runtimeRoot),
					Next:    "idevstd update",
				}
			}
		}
	}
	a.Stdout.Write(res.Stdout)
	a.Stderr.Write(res.Stderr)
	return passthroughExit(res.Exit)
}

func (a *App) resolveLatestTag(t *tools, mirror, source string) (fetch.Tag, error) {
	if e := t.client.Sync(mirror, source); e != nil {
		return fetch.Tag{}, e
	}
	tags, err := t.client.LocalTags(mirror)
	if err != nil {
		return fetch.Tag{}, fetch.FetchFailed(mirror, err.Error())
	}
	tag, found := fetch.Highest(tags)
	if !found {
		return fetch.Tag{}, &route.Error{
			Code:    route.CodePackTagMissing,
			Message: fmt.Sprintf("%s has no SemVer tag (v<major>.<minor>.<patch>)", source),
			Next:    "ask the maintainer to tag a release",
		}
	}
	return tag, nil
}

// ensurePack returns the installed pack directory, installing the latest tag
// when <packsRoot>/<name> does not exist yet.
func (a *App) ensurePack(t *tools, name string) (string, error) {
	dir := filepath.Join(t.packsRoot, name)
	if info, err := os.Stat(dir); err == nil && info.IsDir() {
		return dir, nil
	}
	res, err := a.installPackLatest(t, name)
	if err != nil {
		return "", err
	}
	return res.Path, nil
}
