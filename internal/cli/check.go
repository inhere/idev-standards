package cli

import (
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

// check implements minimal single-runtime diagnostics for C2.
// C4 will rewrite check.go to include Agent skills verification and workspace checks.
func (a *App) check(o options) (int, error) {
	f, ok := parseFlagArgs(o.rest, []string{"--workspace", "--runtime-root"}, nil)
	if !ok || len(f.pos) != 0 {
		a.usage()
		return 2, nil
	}
	report := a.runCheck(f.value("--runtime-root"))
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

func (a *App) runCheck(runtimeRootFlag string) checkReport {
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
	} else {
		r.addPythonVersion(a, python)
	}

	a.checkGlobalDir(&r)
	a.checkRuntime(&r, runtimeRootFlag, config)
	a.checkPacks(&r, config, gitErr == nil)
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

func (a *App) checkRuntime(r *checkReport, flag string, config map[string]string) {
	root, source, err := a.runtimeRoot(flag, config)
	if err != nil {
		r.add("runtime", checkFail, err.Error(), errFix(err))
		return
	}
	resolver := route.ResolverPath(route.PluginRoot(root))
	detail := fmt.Sprintf("%s (from %s)", root, source)
	if info, sErr := os.Stat(resolver); sErr != nil || info.IsDir() {
		r.add("runtime", checkWarn, detail+"; runtime is not installed yet", "idevstd setup")
		return
	}
	r.add("runtime", checkOK, detail, "")
}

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
			if _, fetchErr := client.RemoteTags(source); fetchErr != nil {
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

func (a *App) checkLegacyConfig(r *checkReport) {
	loc, err := route.LocateConfig(a.Getenv, a.userHome())
	if err != nil {
		return
	}
	if legacyKeys, err := route.LegacyConfigKeys(loc.ReadFrom); err == nil && len(legacyKeys) > 0 {
		r.add("legacy_config_keys", checkWarn, "removed pre-2.0 keys present: "+strings.Join(legacyKeys, ", "), "idevstd config unset "+legacyKeys[0])
	}
	if legacyEnv := a.Getenv(route.ReleasesRootEnv); legacyEnv != "" {
		r.add("legacy_env", checkWarn, route.ReleasesRootEnv+" is still set ("+legacyEnv+")", "unset "+route.ReleasesRootEnv)
	}
	if loc.Legacy == "" || a.Getenv(route.ConfigEnv) != "" {
		return
	}
	if info, statErr := os.Stat(loc.Legacy); statErr != nil || info.IsDir() {
		return
	}
	if loc.ReadFrom == loc.Legacy {
		r.add("legacy_config", checkWarn, loc.Legacy+" is still the file being read; the next `config set` moves its values to "+loc.Path, "idevstd config list")
		return
	}
	r.add("legacy_config", checkWarn, filepath.Clean(loc.Legacy)+" is no longer read", "delete "+loc.Legacy)
}
