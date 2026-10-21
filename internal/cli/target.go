package cli

import (
	"bufio"
	"encoding/json"
	"fmt"
	"path/filepath"
	"strings"

	"github.com/inhere/idev-standards/internal/route"
)

// withYes is the same command line plus --yes (the `next` of a preview).
func withYes(cmd string, rest []string) string {
	parts := []string{"idevstd", cmd}
	for _, arg := range rest {
		parts = append(parts, shellQuote(arg))
	}
	return strings.Join(append(parts, "--yes"), " ")
}

// target is a runtime release chosen to run init or pin, as selected by that
// release's own Locator in migration-target mode.
type target struct {
	Release   string
	Selection *route.Selection
}

// locateTarget asks release's own Locator to select it as a migration target.
// A Locator that does not know the mode (a 1.0.0 release) or refuses the
// release yields nil and the Locator's output.
func (a *App) locateTarget(t *tools, release, mode, workspace string) (*target, *route.CommandResult, error) {
	pluginRoot := route.PluginRoot(filepath.Join(t.root, release))
	args := []string{"--workspace", workspace, "--entry", "universal", "--releases-root", t.root,
		"--release", release, "--migration-target", "--command-mode", mode}
	out, err := route.Locate(a.Run, t.python, pluginRoot, args, t.extraEnv)
	if err != nil {
		return nil, nil, err
	}
	if out.Passthru {
		return nil, &out.Result, nil
	}
	return &target{Release: release, Selection: out.Selection}, nil, nil
}

func hasCapabilities(sel *route.Selection, caps []string) bool {
	have := map[string]bool{}
	for _, c := range sel.Capabilities {
		have[c] = true
	}
	for _, c := range caps {
		if !have[c] {
			return false
		}
	}
	return true
}

// selectTarget picks the release that runs init or pin: only (--to) when
// given, else the highest installed release declaring every capability in
// caps. When nothing qualifies the embedded runtime is installed offline
// (never touching an existing stable pointer) and tried once more.
func (a *App) selectTarget(t *tools, mode, workspace string, caps []string, only string) (*target, error) {
	if only != "" {
		return a.selectExact(t, mode, workspace, caps, only)
	}
	try := func() (*target, error) {
		for _, release := range t.installedReleases() {
			tg, _, err := a.locateTarget(t, release, mode, workspace)
			if err != nil {
				return nil, err
			}
			if tg != nil && hasCapabilities(tg.Selection, caps) {
				return tg, nil
			}
		}
		return nil, nil
	}
	tg, err := try()
	if err != nil || tg != nil {
		return tg, err
	}
	meta, exit, err := a.installEmbedded(t.root, true)
	if err != nil {
		return nil, err
	}
	if exit != 0 {
		return nil, passthroughExit(exit)
	}
	tg, _, err = a.locateTarget(t, meta.Release, mode, workspace)
	if err != nil {
		return nil, err
	}
	if tg == nil || !hasCapabilities(tg.Selection, caps) {
		return nil, &route.Error{Code: route.CodeCoreCapability,
			Message: fmt.Sprintf("no installed core release provides %s", strings.Join(caps, ", "))}
	}
	return tg, nil
}

// selectPinTarget picks the release that runs `pin` for pack use and pack
// update: the workspace's current core when it is installed and declares every
// capability in caps (the core is not upgraded as a side effect), otherwise
// the usual target selection. The note is non-empty when the core changes.
func (a *App) selectPinTarget(t *tools, ws boundPin, caps []string) (*target, string, error) {
	if ws.Release != "" {
		if _, err := route.ReleaseDir(t.root, ws.Release); err == nil {
			tg, _, err := a.locateTarget(t, ws.Release, "pin", ws.Dir)
			if err != nil {
				return nil, "", err
			}
			if tg != nil && hasCapabilities(tg.Selection, caps) {
				return tg, "", nil
			}
		}
	}
	tg, err := a.selectTarget(t, "pin", ws.Dir, caps, "")
	if err != nil {
		return nil, "", err
	}
	note := ""
	if tg.Release != ws.Release {
		note = fmt.Sprintf("note: the workspace core will be upgraded from %s to %s (the pinned core cannot run this change)\n", ws.Release, tg.Release)
	}
	return tg, note, nil
}

// selectExact selects an explicitly requested release, installing it first
// when it is missing (the embedded one offline, others from core.source).
func (a *App) selectExact(t *tools, mode, workspace string, caps []string, release string) (*target, error) {
	if !route.IsStrictSemver(release) {
		return nil, &route.Error{Code: route.CodeReleaseDirMissing, Message: fmt.Sprintf("--to %q is not a strict SemVer", release)}
	}
	if _, err := route.ReleaseDir(t.root, release); err != nil {
		if err := a.installCore(t, release); err != nil {
			return nil, err
		}
	}
	tg, refusal, err := a.locateTarget(t, release, mode, workspace)
	if err != nil {
		return nil, err
	}
	if tg == nil {
		// The release's Locator refused (or predates the mode): show why.
		a.Stdout.Write(refusal.Stdout)
		a.Stderr.Write(refusal.Stderr)
		if refusal.Exit == 0 {
			return nil, passthroughExit(route.ExitError)
		}
		return nil, passthroughExit(refusal.Exit)
	}
	if !hasCapabilities(tg.Selection, caps) {
		return nil, &route.Error{Code: route.CodeCoreCapability,
			Message: fmt.Sprintf("core %s does not provide %s", release, strings.Join(caps, ", "))}
	}
	return tg, nil
}

// runResolver runs the target release's own Resolver, captured.
func (a *App) runResolver(t *tools, tg *target, args []string) (route.CommandResult, error) {
	full := append(append([]string{}, t.python[1:]...), tg.Selection.ResolverPath)
	full = append(full, args...)
	if a.Getenv(TraceEnv) == "1" {
		fmt.Fprintf(a.Stderr, "idevstd exec: %s %s\n", t.python[0], strings.Join(full, " "))
	}
	res, err := a.Run(t.python[0], full, t.extraEnv)
	if err != nil {
		return res, &route.Error{Code: route.CodeLocatorDispatchFailed, Message: "cannot start " + tg.Selection.ResolverPath + ": " + err.Error()}
	}
	return res, nil
}

// step describes one preview -> summary -> confirm -> apply command run by a
// target release's Resolver (init or pin).
type step struct {
	title        string
	previewArgs  []string
	revisionKey  string                      // JSON key of the revision the preview selected
	summary      func(map[string]any) string // human summary for stderr
	conflictNext map[string]string           // resolver error code -> next command
	sameCommand  string                      // this command plus --yes
	yes          bool
	workspace    string // registered in the workspace registry after a successful apply
}

// previewAndApply runs the preview, prints a human summary on stderr, then
// applies when confirmed (--yes or an interactive "y"). Without a terminal and
// without --yes it stops after the preview with exit 0 and a `next` field.
// stdout always carries exactly one JSON document: the Resolver's result.
func (a *App) previewAndApply(t *tools, tg *target, st step) (int, error) {
	res, err := a.runResolver(t, tg, st.previewArgs)
	if err != nil {
		return 0, err
	}
	preview, fail := a.resolverResult(res, st.conflictNext)
	if fail != nil {
		return 0, fail
	}
	fmt.Fprintln(a.Stderr, st.summary(preview))
	revision, _ := preview[st.revisionKey].(string)
	if revision == "" {
		return 0, &route.Error{Code: route.CodeLocatorDispatchFailed,
			Message: fmt.Sprintf("%s preview did not report %s", st.title, st.revisionKey)}
	}
	if changed, _ := preview["changed_paths"].([]any); len(changed) == 0 {
		if err := writeJSON(a.Stdout, preview); err != nil { // nothing to write: no confirmation needed
			return 0, err
		}
		if st.yes {
			a.registerWorkspace(st.workspace) // the confirmed binding is already current
		}
		return 0, nil
	}
	if !st.yes {
		if !a.interactive() {
			preview["next"] = st.sameCommand
			return 0, writeJSON(a.Stdout, preview)
		}
		if !a.confirm("Apply these changes? [y/N] ") {
			preview["next"] = st.sameCommand
			return 0, writeJSON(a.Stdout, preview)
		}
	}
	applyArgs := append(append([]string{}, st.previewArgs...), "--apply", "--expected-revision", revision)
	res, err = a.runResolver(t, tg, applyArgs)
	if err != nil {
		return 0, err
	}
	applied, fail := a.resolverResult(res, st.conflictNext)
	if fail != nil {
		return 0, fail
	}
	if err := writeJSON(a.Stdout, applied); err != nil {
		return 0, err
	}
	a.registerWorkspace(st.workspace)
	return 0, nil
}

// resolverResult parses a Resolver's stdout JSON. A failing Resolver is
// reported as a Go error when its code has a recovery command, otherwise its
// output and exit code pass through untouched.
func (a *App) resolverResult(res route.CommandResult, conflictNextt map[string]string) (map[string]any, error) {
	var doc map[string]any
	parsed := json.Unmarshal(res.Stdout, &doc) == nil
	if res.Exit == 0 && parsed {
		return doc, nil
	}
	if parsed {
		code, _ := doc["code"].(string)
		if next, ok := conflictNextt[code]; ok {
			message, _ := doc["message"].(string)
			return nil, &route.Error{Code: route.Code(code), Message: message, Next: next}
		}
	}
	a.Stdout.Write(res.Stdout)
	a.Stderr.Write(res.Stderr)
	exit := res.Exit
	if exit == 0 {
		exit = route.ExitError
	}
	return nil, passthroughExit(exit)
}

// interactive reports whether a person can answer a confirmation prompt.
func (a *App) interactive() bool { return a.Stdin != nil && a.IsTerminal != nil && a.IsTerminal() }

func (a *App) confirm(prompt string) bool {
	fmt.Fprint(a.Stderr, prompt)
	line, _ := bufio.NewReader(a.Stdin).ReadString('\n')
	answer := strings.ToLower(strings.TrimSpace(line))
	return answer == "y" || answer == "yes"
}

// shortRevision abbreviates a 40-hex revision for the summaries.
func shortRevision(rev string) string {
	if len(rev) > 12 {
		return rev[:12]
	}
	return rev
}
