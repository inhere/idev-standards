package cli

import (
	"fmt"
	"os"
	"path/filepath"
	"strings"

	"github.com/inhere/idev-standards/internal/route"
)

// sync implements `idevstd sync`: install whatever the current workspace pin
// needs (its core release and rule pack) and nothing else. A core or pack that
// is already installed is left alone; a source whose tag now points at another
// commit than the pin is refused. Identity is checked by promotion and by the
// Loader at load time, not here.
func (a *App) sync(o options) (int, error) {
	f, ok := parseFlagArgs(o.rest, []string{"--workspace", "--releases-root"}, nil)
	if !ok || len(f.pos) != 0 {
		a.usage()
		return 2, nil
	}
	ws, err := a.boundWorkspace(f.value("--workspace"), "idevstd init --profile <profile>")
	if err != nil {
		return 0, err
	}
	if !route.IsStrictSemver(ws.Release) {
		return 0, &route.Error{Code: route.CodeManifestNotFound,
			Message: fmt.Sprintf("%s pins no strict SemVer standards_release", ws.Dir)}
	}
	t, err := a.newTools(f.value("--releases-root"))
	if err != nil {
		return 0, err
	}
	changed := false
	core := map[string]string{"release": ws.Release, "status": "PRESENT"}
	if _, err := route.ReleaseDir(t.root, ws.Release); err != nil {
		if err := a.installCoreAt(t, ws.Release, ws.Revision); err != nil {
			return 0, err
		}
		core["status"] = "INSTALLED"
		changed = true
	}
	fmt.Fprintf(a.Stderr, "core %s: %s\n", ws.Release, strings.ToLower(core["status"]))
	report := map[string]any{"workspace": ws.Dir, "core": core}
	if ws.Pack != nil {
		pack, packChanged, err := a.syncPack(t, ws)
		if err != nil {
			return 0, err
		}
		report["rule_pack"] = pack
		changed = changed || packChanged
		fmt.Fprintf(a.Stderr, "rule pack %s@%s: %s\n", ws.Pack.Name, ws.Pack.Release, strings.ToLower(pack["status"]))
	}
	report["status"] = "UP_TO_DATE"
	if changed {
		report["status"] = "SYNCED"
	}
	if err := writeJSON(a.Stdout, report); err != nil {
		return 0, err
	}
	a.registerWorkspace(ws.Dir)
	return 0, nil
}

// syncPack makes the pinned pack release exist. An installed copy is compared
// with the pin offline (git rev-parse); a missing one is fetched at the pinned
// tag and refused when the tag no longer points at the pinned revision.
func (a *App) syncPack(t *tools, ws boundPin) (map[string]string, bool, error) {
	pin := ws.Pack
	out := map[string]string{"name": pin.Name, "release": pin.Release, "status": "PRESENT"}
	if !route.IsStrictSemver(pin.Release) {
		return nil, false, &route.Error{Code: route.CodeManifestNotFound,
			Message: fmt.Sprintf("%s pins rule pack %q with no strict SemVer release", ws.Dir, pin.Name)}
	}
	dir := filepath.Join(t.root, "packs", pin.Name, pin.Release)
	if info, err := os.Stat(dir); err == nil && info.IsDir() {
		res, runErr := a.Run("git", []string{"-C", dir, "rev-parse", "HEAD"}, t.client.GitEnv())
		if head := strings.TrimSpace(string(res.Stdout)); runErr == nil && res.Exit == 0 && pin.Revision != "" && head != pin.Revision {
			return nil, false, revisionMismatch("rule pack "+pin.Name+"@"+pin.Release, pin.Revision, head, "the installed copy "+dir, "idevstd pack update")
		}
		return out, false, nil
	}
	res, err := a.installPackAt(t, pin.Name, pin.Release, ws.Dir, pin.Revision)
	if err != nil {
		return nil, false, err
	}
	out["status"], out["revision"] = "INSTALLED", res.Revision
	if res.Already {
		out["status"] = "ALREADY_INSTALLED"
	}
	return out, !res.Already, nil
}
