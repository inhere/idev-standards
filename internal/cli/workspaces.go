package cli

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"text/tabwriter"

	"github.com/inhere/idev-standards/internal/registry"
	"github.com/inhere/idev-standards/internal/route"
)

// Workspace statuses, computed from the local releases root only.
const (
	wsOK           = "OK"
	wsOutdated     = "OUTDATED"
	wsNotInstalled = "NOT_INSTALLED"
	wsUnbound      = "UNBOUND"
	wsMissing      = "MISSING"
)

// scanDefaultDepth is how many directory levels below a scan root are visited.
const scanDefaultDepth = 3

// scanSkipDirs are never entered by `workspaces scan`.
var scanSkipDirs = map[string]bool{".git": true, "node_modules": true, "tmp": true, ".worktrees": true, "vendor": true}

// workspaceInfo is one row of `idevstd workspaces`; the pin is read live from
// the workspace's standards.json, never from the registry.
type workspaceInfo struct {
	Path     string      `json:"path"`
	Status   string      `json:"status"`
	Core     string      `json:"core,omitempty"`
	Pack     *pinnedPack `json:"rule_pack,omitempty"`
	Profiles []string    `json:"profiles,omitempty"`
	Detail   string      `json:"detail,omitempty"`
	Fix      string      `json:"fix,omitempty"`
	LastUsed string      `json:"last_used_at,omitempty"`
}

// workspaces implements `idevstd workspaces [--json] | add | remove | prune | scan`.
func (a *App) workspaces(o options) (int, error) {
	if len(o.rest) > 0 {
		args := o.rest[1:]
		switch o.rest[0] {
		case "add":
			return a.workspacesAdd(args)
		case "remove":
			return a.workspacesRemove(args)
		case "prune":
			return a.workspacesPrune(args)
		case "scan":
			return a.workspacesScan(args)
		}
	}
	return a.workspacesList(o.rest)
}

// workspaceStatus judges one registered path against the installed releases
// (core versions under root, pack versions under root/packs/<name>).
func (t *tools) workspaceStatus(path string) workspaceInfo {
	return workspaceStatusAt(t.root, path)
}

func workspaceStatusAt(root, path string) workspaceInfo {
	info := workspaceInfo{Path: path}
	if st, err := os.Stat(path); err != nil || !st.IsDir() {
		info.Status, info.Fix = wsMissing, "idevstd workspaces prune"
		return info
	}
	raw, err := os.ReadFile(filepath.Join(path, route.ManifestName))
	if err != nil {
		info.Status, info.Fix = wsUnbound, "idevstd workspaces prune"
		return info
	}
	var doc struct {
		Release  string      `json:"standards_release"`
		Profiles []string    `json:"profiles"`
		Pack     *pinnedPack `json:"rule_pack"`
	}
	if err := json.Unmarshal(raw, &doc); err != nil {
		info.Status, info.Detail, info.Fix = wsUnbound, route.ManifestName+" is not valid JSON", "idevstd workspaces prune"
		return info
	}
	info.Core, info.Pack, info.Profiles = doc.Release, doc.Pack, doc.Profiles
	syncFix := "idevstd sync --workspace " + shellQuote(path)
	installed := semverDirs(root)
	if !route.IsStrictSemver(doc.Release) || !hasString(installed, doc.Release) {
		info.Status, info.Detail, info.Fix = wsNotInstalled, "core "+doc.Release+" is not installed", syncFix
		return info
	}
	var packInstalled []string
	if doc.Pack != nil {
		packInstalled = semverDirs(filepath.Join(root, "packs", doc.Pack.Name))
		if !route.IsStrictSemver(doc.Pack.Release) || !hasString(packInstalled, doc.Pack.Release) {
			info.Status, info.Detail, info.Fix = wsNotInstalled, "rule pack "+doc.Pack.Name+"@"+doc.Pack.Release+" is not installed", syncFix
			return info
		}
	}
	info.Status = wsOK
	if route.CompareSemver(installed[0], doc.Release) > 0 {
		info.Status, info.Detail = wsOutdated, "core "+installed[0]+" is installed"
	} else if doc.Pack != nil && route.CompareSemver(packInstalled[0], doc.Pack.Release) > 0 {
		info.Status, info.Detail = wsOutdated, "rule pack "+doc.Pack.Name+"@"+packInstalled[0]+" is installed"
	}
	if info.Status == wsOutdated {
		info.Fix = "idevstd upgrade --all"
	}
	return info
}

func hasString(list []string, want string) bool {
	for _, s := range list {
		if s == want {
			return true
		}
	}
	return false
}

// readRoot resolves the releases root for the read-only commands: no write
// probe, no Python or Git lookup, nothing is created.
func (a *App) readRoot(flag string) (string, error) {
	_, config, err := a.loadConfig()
	if err != nil {
		return "", err
	}
	root, _, err := a.releasesRoot(flag, config)
	return root, err
}

// workspaceRows loads the registry and judges every entry.
func (a *App) workspaceRows(store *registry.Store, root string) ([]workspaceInfo, error) {
	tab, err := store.Load()
	if err != nil {
		return nil, err
	}
	rows := make([]workspaceInfo, 0, len(tab.Workspaces))
	for _, e := range tab.Workspaces {
		row := workspaceStatusAt(root, e.Path)
		row.LastUsed = e.LastUsedAt
		rows = append(rows, row)
	}
	return rows, nil
}

func (a *App) workspacesList(args []string) (int, error) {
	f, ok := parseFlagArgs(args, []string{"--releases-root"}, []string{"--json"})
	if !ok || len(f.pos) != 0 {
		a.usage()
		return 2, nil
	}
	store, err := a.registryStore()
	if err != nil {
		return 0, err
	}
	root, err := a.readRoot(f.value("--releases-root"))
	if err != nil {
		return 0, err
	}
	rows, err := a.workspaceRows(store, root)
	if err != nil {
		return 0, err
	}
	if f.bools["--json"] {
		return 0, writeJSON(a.Stdout, map[string]any{"registry": store.FilePath(), "releases_root": root, "workspaces": rows})
	}
	if len(rows) == 0 {
		fmt.Fprintln(a.Stdout, "no workspaces registered; run `idevstd workspaces scan <dir> --yes` or `idevstd workspaces add [dir]`")
		return 0, nil
	}
	tw := tabwriter.NewWriter(a.Stdout, 0, 4, 2, ' ', 0)
	fmt.Fprintln(tw, "STATUS\tPATH\tCORE\tRULE PACK\tPROFILES\tFIX")
	for _, r := range rows {
		pack := "-"
		if r.Pack != nil {
			pack = r.Pack.Name + "@" + r.Pack.Release
		}
		core, fix := r.Core, r.Fix
		if core == "" {
			core = "-"
		}
		if fix == "" {
			fix = "-"
		}
		fmt.Fprintf(tw, "%s\t%s\t%s\t%s\t%s\t%s\n", r.Status, r.Path, core, pack, joinStrings(r.Profiles), fix)
	}
	return 0, tw.Flush()
}

func joinStrings(items []string) string {
	if len(items) == 0 {
		return "-"
	}
	return strings.Join(items, ",")
}

func (a *App) workspacesAdd(args []string) (int, error) {
	f, ok := parseFlagArgs(args, nil, nil)
	if !ok || len(f.pos) > 1 {
		a.usage()
		return 2, nil
	}
	dir := ""
	if len(f.pos) == 1 {
		dir = f.pos[0]
	}
	ws, err := a.boundWorkspace(dir, "idevstd init --profile <profile>")
	if err != nil {
		return 0, err
	}
	store, err := a.registryStore()
	if err != nil {
		return 0, err
	}
	added, err := store.Add(ws.Dir)
	if err != nil {
		return 0, err
	}
	status := "UPDATED"
	if len(added) > 0 {
		status = "ADDED"
	}
	norm, _ := store.Normalize(ws.Dir)
	return 0, writeJSON(a.Stdout, map[string]any{"status": status, "path": norm})
}

func (a *App) workspacesRemove(args []string) (int, error) {
	f, ok := parseFlagArgs(args, nil, nil)
	if !ok || len(f.pos) != 1 {
		a.usage()
		return 2, nil
	}
	store, err := a.registryStore()
	if err != nil {
		return 0, err
	}
	removed, err := store.Remove(f.pos[0])
	if err != nil {
		return 0, err
	}
	if len(removed) == 0 {
		norm, _ := store.Normalize(f.pos[0])
		if werr := writeJSON(a.Stdout, map[string]any{"status": "NOT_REGISTERED", "path": norm}); werr != nil {
			return 0, werr
		}
		return 1, nil
	}
	return 0, writeJSON(a.Stdout, map[string]any{"status": "REMOVED", "removed": removed})
}

func (a *App) workspacesPrune(args []string) (int, error) {
	f, ok := parseFlagArgs(args, []string{"--releases-root"}, []string{"--yes", "--rebuild"})
	if !ok || len(f.pos) != 0 {
		a.usage()
		return 2, nil
	}
	store, err := a.registryStore()
	if err != nil {
		return 0, err
	}
	if f.bools["--rebuild"] {
		backup, err := store.Rebuild()
		if errors.Is(err, registry.ErrNotCorrupt) {
			fmt.Fprintln(a.Stderr, "--rebuild is only for a corrupt registry; "+store.FilePath()+" is valid or missing")
			a.usage()
			return 2, nil
		}
		if err != nil {
			return 0, err
		}
		return 0, writeJSON(a.Stdout, map[string]any{"status": "REBUILT", "registry": store.FilePath(), "backup": backup})
	}
	root, err := a.readRoot(f.value("--releases-root"))
	if err != nil {
		return 0, err
	}
	rows, err := a.workspaceRows(store, root)
	if err != nil {
		return 0, err
	}
	var stale []string
	for _, r := range rows {
		if r.Status == wsMissing || r.Status == wsUnbound {
			stale = append(stale, r.Path)
		}
	}
	report := map[string]any{"stale": stale}
	if len(stale) == 0 {
		report["status"] = "NOTHING_TO_PRUNE"
		return 0, writeJSON(a.Stdout, report)
	}
	if !f.bools["--yes"] {
		report["status"], report["next"] = "PREVIEW", "idevstd workspaces prune --yes"
		return 0, writeJSON(a.Stdout, report)
	}
	removed, err := store.RemoveStored(stale...)
	if err != nil {
		return 0, err
	}
	return 0, writeJSON(a.Stdout, map[string]any{"status": "PRUNED", "removed": removed})
}

func (a *App) workspacesScan(args []string) (int, error) {
	f, ok := parseFlagArgs(args, []string{"--depth"}, []string{"--yes"})
	if !ok || len(f.pos) == 0 {
		a.usage()
		return 2, nil
	}
	depth := scanDefaultDepth
	if v := f.value("--depth"); v != "" {
		n, err := strconv.Atoi(v)
		if err != nil || n < 0 {
			a.usage()
			return 2, nil
		}
		depth = n
	}
	store, err := a.registryStore()
	if err != nil {
		return 0, err
	}
	var found []string
	for _, dir := range f.pos {
		abs, err := store.Normalize(dir)
		if err != nil {
			return 0, &route.Error{Code: route.CodeManifestNotFound, Message: err.Error()}
		}
		if st, err := os.Stat(abs); err != nil || !st.IsDir() {
			return 0, &route.Error{Code: route.CodeManifestNotFound, Message: "scan directory does not exist: " + abs}
		}
		scanForWorkspaces(abs, depth, &found)
	}
	tab, err := store.Load()
	if err != nil {
		return 0, err
	}
	var fresh []string
	seen := map[string]bool{}
	for _, raw := range found {
		p, err := store.Normalize(raw)
		if err != nil {
			return 0, err
		}
		if seen[store.Key(p)] {
			continue
		}
		seen[store.Key(p)] = true
		if !store.Has(tab, p) {
			fresh = append(fresh, p)
		}
	}
	report := map[string]any{"found": len(seen), "new": fresh}
	if len(fresh) == 0 {
		report["status"] = "NOTHING_NEW"
		return 0, writeJSON(a.Stdout, report)
	}
	if !f.bools["--yes"] {
		report["status"], report["next"] = "PREVIEW", withYes("workspaces", append([]string{"scan"}, args...))
		return 0, writeJSON(a.Stdout, report)
	}
	added, err := store.Add(fresh...)
	if err != nil {
		return 0, err
	}
	return 0, writeJSON(a.Stdout, map[string]any{"status": "ADDED", "found": len(seen), "added": added})
}

// scanForWorkspaces appends every directory holding a pinned standards.json at
// or below dir (down to depth more levels), skipping scanSkipDirs. Symbolic
// links are not followed.
func scanForWorkspaces(dir string, depth int, found *[]string) {
	if _, err := route.ReadPin(filepath.Join(dir, route.ManifestName)); err == nil {
		// only a manifest with a strict SemVer standards_release is a real pin
		*found = append(*found, dir)
	}
	if depth == 0 {
		return
	}
	entries, err := os.ReadDir(dir)
	if err != nil {
		return
	}
	for _, e := range entries {
		if !e.IsDir() || scanSkipDirs[e.Name()] {
			continue
		}
		scanForWorkspaces(filepath.Join(dir, e.Name()), depth-1, found)
	}
}
