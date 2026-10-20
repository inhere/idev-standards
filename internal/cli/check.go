package cli

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"time"

	"github.com/inhere/idev-standards/internal/route"
)

// Check item statuses.
const (
	checkOK   = "OK"
	checkWarn = "WARN"
	checkFail = "FAIL"
)

// defaultCheckTimeout bounds one pack access check.
const defaultCheckTimeout = 15 * time.Second

// shimAdapters are the user-scope discovery layouts setup installs and check verifies.
var shimAdapters = []string{"universal", "claude"}

// checkItem is one line of the check report: what was looked at, the verdict
// and, unless it is OK, the one command that fixes it.
type checkItem struct {
	Name   string `json:"name"`
	Status string `json:"status"`
	Detail string `json:"detail"`
	Fix    string `json:"fix,omitempty"`
}

type checkReport struct {
	Status string      `json:"status"`
	Items  []checkItem `json:"items"`
}

func (r *checkReport) add(name, status, detail, fix string) {
	r.Items = append(r.Items, checkItem{Name: name, Status: status, Detail: detail, Fix: fix})
	if status == checkFail || (status == checkWarn && r.Status == checkOK) {
		r.Status = status
	}
}

// check implements `idevstd check [--workspace <dir>] [--releases-root <dir>]`:
// stdout is one JSON document, stderr a table for people, and any FAIL makes
// the exit code non-zero. It only reads; it never installs or fixes anything.
func (a *App) check(o options) (int, error) {
	f, ok := parseFlagArgs(o.rest, []string{"--workspace", "--releases-root"}, nil)
	if !ok || len(f.pos) != 0 {
		a.usage()
		return 2, nil
	}
	report := a.runCheck(f.value("--workspace"), f.value("--releases-root"))
	a.printCheck(report)
	if err := writeJSON(a.Stdout, report); err != nil {
		return 0, err
	}
	if report.Status == checkFail {
		return route.ExitError, nil
	}
	return 0, nil
}

func (a *App) printCheck(r checkReport) {
	for _, item := range r.Items {
		fmt.Fprintf(a.Stderr, "[%-4s] %-16s %s\n", item.Status, item.Name, item.Detail)
		if item.Fix != "" {
			fmt.Fprintf(a.Stderr, "       fix: %s\n", item.Fix)
		}
	}
	fmt.Fprintf(a.Stderr, "check: %s\n", r.Status)
}

// errFix is the recovery command of a Go routing error.
func errFix(err error) string {
	if re, ok := err.(*route.Error); ok {
		return re.NextCommand()
	}
	return ""
}

func (a *App) checkTimeout() time.Duration {
	if a.CheckTimeout > 0 {
		return a.CheckTimeout
	}
	return defaultCheckTimeout
}

func (a *App) runCheck(workspaceFlag, rootFlag string) checkReport {
	r := checkReport{Status: checkOK, Items: []checkItem{}}
	r.add("idevstd", checkOK, fmt.Sprintf("idevstd %s (%s) embedded=%s", a.Version, a.Commit, a.embeddedLabel()), "")

	_, gitErr := a.LookPath("git")
	if gitErr != nil {
		r.add("git", checkFail, "git was not found on PATH", "install git and put it on PATH")
	} else {
		r.add("git", checkOK, "git is on PATH", "")
	}

	_, config, cfgErr := a.loadConfig()
	if cfgErr != nil {
		r.add("config", checkFail, cfgErr.Error(), errFix(cfgErr))
		config = map[string]string{}
	}

	python, pyErr := route.FindPython(a.Getenv, a.LookPath, a.GOOS, config)
	if pyErr != nil {
		r.add("python", checkFail, pyErr.Error(), errFix(pyErr))
		python = nil
	} else {
		r.addPythonVersion(a, python)
	}

	a.checkGlobalDir(&r)
	root, rootOK := a.checkRoot(&r, rootFlag, config)
	if rootOK {
		a.checkStable(&r, root)
		a.checkPacks(&r, config, gitErr == nil)
		a.checkWorkspace(&r, root, workspaceFlag)
		release := installedShimRelease(a, root)
		a.checkShims(&r, python, root, release)
		a.checkCodex(&r, release)
	}
	a.checkLegacyConfig(&r)
	return r
}

var pythonVersionRe = regexp.MustCompile(`^(\d+)\.(\d+)`)

func (r *checkReport) addPythonVersion(a *App, python []string) {
	args := append(append([]string{}, python[1:]...), "-c", "import sys; print('%d.%d.%d' % sys.version_info[:3])")
	res, err := a.Run(python[0], args, nil)
	version := strings.TrimSpace(string(res.Stdout))
	m := pythonVersionRe.FindStringSubmatch(version)
	if err != nil || res.Exit != 0 || m == nil {
		r.add("python", checkFail, fmt.Sprintf("cannot run %s to read its version", strings.Join(python, " ")), "idevstd config set python=<python 3.11+ executable>")
		return
	}
	major, _ := strconv.Atoi(m[1])
	minor, _ := strconv.Atoi(m[2])
	if major < 3 || (major == 3 && minor < 11) {
		r.add("python", checkFail, fmt.Sprintf("Python %s found, 3.11 or newer is required", version), "install Python 3.11+, then: idevstd config set python=<python 3.11+ executable>")
		return
	}
	r.add("python", checkOK, fmt.Sprintf("Python %s (%s)", version, strings.Join(python, " ")), "")
}

// checkGlobalDir verifies the global directory can take files, without
// creating it: a directory that does not exist yet is setup's job.
func (a *App) checkGlobalDir(r *checkReport) {
	dir, err := route.Home(a.Getenv, a.userHome())
	if err != nil {
		r.add("global_dir", checkFail, err.Error(), errFix(err))
		return
	}
	info, statErr := os.Stat(dir)
	switch {
	case statErr != nil && os.IsNotExist(statErr):
		r.add("global_dir", checkWarn, dir+" does not exist yet", "idevstd setup")
	case statErr != nil || !info.IsDir():
		r.add("global_dir", checkFail, dir+" is not a usable directory", "remove it or set IDEV_STD_HOME to another absolute directory")
	default:
		f, err := os.CreateTemp(dir, ".write-check-*")
		if err != nil {
			r.add("global_dir", checkFail, dir+" is not writable: "+err.Error(), "make it writable or set IDEV_STD_HOME to another absolute directory")
			return
		}
		f.Close()
		os.Remove(f.Name())
		r.add("global_dir", checkOK, dir+" is writable", "")
	}
}

func (a *App) checkRoot(r *checkReport, flag string, config map[string]string) (string, bool) {
	root, source, err := a.releasesRoot(flag, config)
	if err != nil {
		r.add("releases_root", checkFail, err.Error(), errFix(err))
		return "", false
	}
	detail := fmt.Sprintf("%s (from %s)", root, source)
	if info, err := os.Stat(root); err != nil || !info.IsDir() {
		r.add("releases_root", checkWarn, detail+"; the directory does not exist yet", "idevstd setup")
		return root, true
	}
	r.add("releases_root", checkOK, detail, "")
	return root, true
}

func (a *App) checkStable(r *checkReport, root string) {
	raw, err := os.ReadFile(filepath.Join(root, route.StablePointerFile))
	release := strings.TrimSpace(string(raw))
	switch {
	case err != nil:
		r.add("stable", checkWarn, "no stable pointer; a directory without a workspace pin cannot reach a core", "idevstd setup")
	case !route.IsStrictSemver(release):
		r.add("stable", checkWarn, fmt.Sprintf("the stable pointer holds %q, not a SemVer", release), "idevstd setup")
	default:
		if _, err := route.ReleaseDir(root, release); err != nil {
			r.add("stable", checkWarn, fmt.Sprintf("stable points at %s, which is not installed", release), "idevstd sync")
			return
		}
		r.add("stable", checkOK, "stable -> "+release, "")
	}
}

// checkPacks tests that every registered source answers `git ls-remote`
// within the timeout. A failure is only a warning: load never needs the network.
func (a *App) checkPacks(r *checkReport, config map[string]string, haveGit bool) {
	names := route.PackNames(config)
	if len(names) == 0 {
		r.add("packs", checkOK, "no rule pack source is registered", "")
		return
	}
	client, err := a.newClient()
	for _, name := range names {
		source := config[route.PackSourceKey(name)]
		item := "pack:" + name
		if !haveGit || err != nil {
			r.add(item, checkWarn, "access not tested ("+source+")", "")
			continue
		}
		done := make(chan error, 1)
		go func() {
			_, fetchErr := client.RemoteTags(source)
			if fetchErr != nil {
				done <- fetchErr
				return
			}
			done <- nil
		}()
		select {
		case e := <-done:
			if e != nil {
				re, _ := e.(*route.Error)
				fix := ""
				if re != nil {
					fix = re.Next
				}
				r.add(item, checkWarn, e.Error(), fix)
			} else {
				r.add(item, checkOK, source+" is reachable", "")
			}
		case <-time.After(a.checkTimeout()):
			r.add(item, checkWarn, fmt.Sprintf("%s did not answer within %s", source, a.checkTimeout()), "")
		}
	}
}

// checkWorkspace reports whether the core and rule pack the current
// workspace pins are installed. Outside a bound workspace there is nothing to check.
func (a *App) checkWorkspace(r *checkReport, root, flag string) {
	ws, err := a.boundWorkspace(flag, "")
	if err != nil {
		r.add("workspace", checkOK, "not inside a bound workspace; nothing to check", "")
		return
	}
	if !route.IsStrictSemver(ws.Release) {
		r.add("workspace", checkFail, ws.Dir+" has no strict SemVer standards_release", "idevstd upgrade")
		return
	}
	if _, err := route.ReleaseDir(root, ws.Release); err != nil {
		r.add("workspace_core", checkFail, fmt.Sprintf("core %s pinned by %s is not installed", ws.Release, ws.Dir), "idevstd sync")
	} else {
		r.add("workspace_core", checkOK, fmt.Sprintf("core %s is installed", ws.Release), "")
	}
	if ws.Pack == nil {
		return
	}
	dir := filepath.Join(root, "packs", ws.Pack.Name, ws.Pack.Release)
	if info, err := os.Stat(dir); err != nil || !info.IsDir() {
		r.add("workspace_pack", checkFail, fmt.Sprintf("rule pack %s@%s pinned by %s is not installed", ws.Pack.Name, ws.Pack.Release, ws.Dir), "idevstd sync")
		return
	}
	r.add("workspace_pack", checkOK, fmt.Sprintf("rule pack %s@%s is installed", ws.Pack.Name, ws.Pack.Release), "")
}

// installedShimRelease is the core whose shim content the user-scope shims
// should match: the embedded release when installed, else the highest installed.
func installedShimRelease(a *App, root string) string {
	if _, meta, ok := a.embeddedRuntime(); ok {
		if _, err := route.ReleaseDir(root, meta.Release); err == nil {
			return meta.Release
		}
	}
	if versions := semverDirs(root); len(versions) > 0 {
		return versions[0]
	}
	return ""
}

// shimResolver selects release through its own Locator and returns the Resolver to run.
func (a *App) shimResolver(python []string, root, release string) (*route.Selection, error) {
	pluginRoot := route.PluginRoot(filepath.Join(root, release))
	dir, err := route.Home(a.Getenv, a.userHome())
	if err != nil {
		return nil, err
	}
	args := []string{"--workspace", dir, "--entry", "universal", "--command-mode", "skill-shims", "--user-scope", "--releases-root", root, "--release", release}
	out, err := route.Locate(a.Run, python, pluginRoot, args, a.rootEnv(root))
	if err != nil {
		return nil, err
	}
	if out.Passthru {
		return nil, fmt.Errorf("the Locator of %s refused the selection: %s", release, strings.TrimSpace(string(out.Result.Stdout)))
	}
	return out.Selection, nil
}

// rootEnv exports the resolved releases root when the environment lacks it.
func (a *App) rootEnv(root string) []string {
	if a.Getenv(route.ReleasesRootEnv) != root {
		return []string{route.ReleasesRootEnv + "=" + root}
	}
	return nil
}

// runShim runs `skill-shims <op>` of the selected release at user scope.
func (a *App) runShim(python []string, sel *route.Selection, root, op, adapter string, apply bool) (map[string]any, string, error) {
	args := append(append([]string{}, python[1:]...), sel.ResolverPath, "skill-shims", op,
		"--scope", "user", "--adapter", adapter, "--standards-root", sel.PluginRoot)
	if apply {
		args = append(args, "--apply")
	}
	res, err := a.Run(python[0], args, a.rootEnv(root))
	if err != nil {
		return nil, "", err
	}
	doc := map[string]any{}
	parsed := json.Unmarshal(res.Stdout, &doc) == nil
	code, _ := doc["code"].(string)
	if res.Exit != 0 || !parsed {
		if code == "" {
			code = "SKILL_SHIM_FAILED"
		}
		return doc, code, nil
	}
	return doc, "", nil
}

func (a *App) checkShims(r *checkReport, python []string, root, release string) {
	if python == nil || release == "" {
		r.add("shims", checkWarn, "not verified: no usable Python or installed core", "idevstd setup")
		return
	}
	sel, err := a.shimResolver(python, root, release)
	if err != nil {
		r.add("shims", checkWarn, "not verified: "+err.Error(), "idevstd setup")
		return
	}
	for _, adapter := range shimAdapters {
		doc, code, err := a.runShim(python, sel, root, "verify", adapter, false)
		item := "shim:" + adapter
		switch {
		case err != nil:
			r.add(item, checkWarn, "not verified: "+err.Error(), "idevstd setup")
		case code == "":
			r.add(item, checkOK, fmt.Sprintf("user-scope shim verified against %s (%v)", release, doc["target"]), "")
		default:
			r.add(item, checkWarn, fmt.Sprintf("user-scope shim is not in place (%s)", code), "idevstd setup")
		}
	}
}

const pluginName = "inhere-dev-standards"

var cellSplitRe = regexp.MustCompile(`\s{2,}`)

// checkCodex reports the Codex plugin cache; it never fixes it (the official
// Codex flow does).
func (a *App) checkCodex(r *checkReport, release string) {
	if _, err := a.LookPath("codex"); err != nil {
		r.add("codex_cache", checkOK, "the codex CLI is not on PATH; nothing to report", "")
		return
	}
	res, err := a.Run("codex", []string{"plugin", "list"}, nil)
	if err != nil || res.Exit != 0 {
		r.add("codex_cache", checkWarn, "cannot read `codex plugin list`", "")
		return
	}
	for _, line := range strings.Split(string(res.Stdout), "\n") {
		line = strings.TrimSpace(line)
		if !strings.HasPrefix(line, pluginName+"@") {
			continue
		}
		cells := cellSplitRe.Split(line, -1)
		if len(cells) < 3 {
			continue
		}
		switch {
		case !strings.Contains(cells[1], "installed"):
			r.add("codex_cache", checkWarn, fmt.Sprintf("the Codex plugin is %q", cells[1]), "refresh it through the official Codex plugin flow (report only)")
		case release != "" && cells[2] != release:
			r.add("codex_cache", checkWarn, fmt.Sprintf("the Codex plugin cache is %s but the newest installed core is %s", cells[2], release), "refresh it through the official Codex plugin flow (report only)")
		default:
			r.add("codex_cache", checkOK, "Codex plugin version "+cells[2], "")
		}
		return
	}
	r.add("codex_cache", checkWarn, "the plugin is not installed in Codex", "install it through the official Codex plugin flow (report only)")
}

func (a *App) checkLegacyConfig(r *checkReport) {
	loc, err := route.LocateConfig(a.Getenv, a.userHome())
	if err != nil || loc.Legacy == "" || a.Getenv(route.ConfigEnv) != "" {
		return
	}
	if info, statErr := os.Stat(loc.Legacy); statErr != nil || info.IsDir() {
		return
	}
	if loc.ReadFrom == loc.Legacy {
		r.add("legacy_config", checkWarn, loc.Legacy+" is still the file being read; the next `config set` moves its values to "+loc.Path, "idevstd config set default_release=stable")
		return
	}
	r.add("legacy_config", checkWarn, loc.Legacy+" is no longer read", "delete "+loc.Legacy)
}
