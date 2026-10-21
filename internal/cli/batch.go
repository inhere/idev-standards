package cli

import (
	"bytes"
	"encoding/json"
	"fmt"
	"path/filepath"
	"strings"

	"github.com/inhere/idev-standards/internal/route"
)

// pinFiles are the only files a batch command may touch or commit.
var pinFiles = []string{"standards.json", "AGENTS.md", "CLAUDE.md"}

// Batch result statuses (one per registered workspace).
const (
	batchPending       = "PENDING"
	batchUpgraded      = "UPGRADED"
	batchUpToDate      = "UP_TO_DATE"
	batchSkippedDirty  = "SKIPPED_DIRTY"
	batchSkippedGone   = "SKIPPED_MISSING"
	batchSkippedUnbnd  = "SKIPPED_UNBOUND"
	batchSkippedNoPack = "SKIPPED_NO_PACK"
	batchFailed        = "FAILED"
)

// batchResult is the outcome for one workspace in the summary JSON.
type batchResult struct {
	Path    string `json:"path"`
	Status  string `json:"status"`
	From    string `json:"from,omitempty"`
	To      string `json:"to,omitempty"`
	Commit  string `json:"commit,omitempty"`
	Message string `json:"message,omitempty"`

	plan    *batchPlan
	preview map[string]any
}

// batchPlan is the pin step prepared for one workspace.
type batchPlan struct {
	tg *target
	st step
}

// batchPlanner prepares one workspace. It returns a plan to preview, or a
// final status (UP_TO_DATE, SKIPPED_NO_PACK) with a message, or an error.
type batchPlanner func(ws boundPin) (plan *batchPlan, status, message string, err error)

// batchSpec describes one batch command.
type batchSpec struct {
	command string   // idevstd subcommand for the `next` line
	rest    []string // its arguments as typed
	yes     bool
	commit  bool
	plan    batchPlanner
	label   func(preview map[string]any) (from, to string)
	message func(preview map[string]any) string // commit message for --commit
}

// quiet runs fn with stdout captured, so planning helpers that print on
// failure cannot break the single JSON document a batch command writes.
func (a *App) quiet(fn func()) string {
	saved := a.Stdout
	var buf bytes.Buffer
	a.Stdout = &buf
	defer func() { a.Stdout = saved }()
	fn()
	return strings.TrimSpace(buf.String())
}

// errorText is the message recorded for a failed workspace.
func errorText(err error, captured string) string {
	if re, ok := err.(*route.Error); ok {
		return re.Message
	}
	if _, ok := err.(passthroughExit); ok && captured != "" {
		return clip(captured, 300)
	}
	return err.Error()
}

// batchResolve parses a captured Resolver result without printing anything.
func batchResolve(res route.CommandResult, err error) (map[string]any, string) {
	if err != nil {
		return nil, errorText(err, "")
	}
	var doc map[string]any
	parsed := json.Unmarshal(res.Stdout, &doc) == nil
	if res.Exit == 0 && parsed {
		return doc, ""
	}
	if parsed {
		if msg, _ := doc["message"].(string); msg != "" {
			return nil, msg
		}
	}
	text := strings.TrimSpace(string(res.Stderr))
	if text == "" {
		text = strings.TrimSpace(string(res.Stdout))
	}
	return nil, fmt.Sprintf("the Resolver exited %d: %s", res.Exit, clip(text, 300))
}

// runBatch previews every registered workspace, then (after --yes or an
// interactive y) applies each one: pin files with uncommitted changes are
// skipped, one failure never stops the others, and --commit commits only the
// pin files this run changed.
func (a *App) runBatch(t *tools, spec batchSpec) (int, error) {
	store, err := a.registryStore()
	if err != nil {
		return 0, err
	}
	tab, err := store.Load()
	if err != nil {
		return 0, err
	}
	if len(tab.Workspaces) == 0 {
		return 0, writeJSON(a.Stdout, map[string]any{"status": "NO_WORKSPACES", "workspaces": []batchResult{},
			"next": "idevstd workspaces scan <dir> --yes"})
	}
	results := make([]*batchResult, 0, len(tab.Workspaces))
	for _, e := range tab.Workspaces {
		results = append(results, a.previewOne(t, spec, workspaceStatusAt(t.root, e.Path)))
	}
	pending := 0
	for _, r := range results {
		if r.Status == batchPending {
			pending++
		}
	}
	if pending > 0 && !spec.yes {
		if !a.interactive() || !a.confirm("Apply these changes to all workspaces above? [y/N] ") {
			return a.batchExit(results, "PREVIEW", withYes(spec.command, spec.rest))
		}
	}
	for _, r := range results {
		if r.Status == batchPending {
			a.applyOne(t, spec, r)
		}
	}
	status := "DONE"
	for _, r := range results {
		if r.Status == batchFailed || r.Status == batchSkippedDirty {
			status = "PARTIAL"
		}
	}
	return a.batchExit(results, status, "")
}

// batchExit writes the summary and returns exit 1 when a workspace failed or
// was skipped because its pin files have uncommitted changes.
func (a *App) batchExit(results []*batchResult, status, next string) (int, error) {
	out := map[string]any{"status": status, "workspaces": results}
	if next != "" {
		out["next"] = next
	}
	if err := writeJSON(a.Stdout, out); err != nil {
		return 0, err
	}
	for _, r := range results {
		if r.Status == batchFailed || r.Status == batchSkippedDirty {
			return 1, nil
		}
	}
	return 0, nil
}

// previewOne judges one registered workspace and runs its pin preview.
func (a *App) previewOne(t *tools, spec batchSpec, info workspaceInfo) *batchResult {
	r := &batchResult{Path: info.Path}
	switch info.Status {
	case wsMissing:
		r.Status, r.Message = batchSkippedGone, "the directory does not exist here; run `idevstd workspaces prune`"
		return r
	case wsUnbound:
		r.Status, r.Message = batchSkippedUnbnd, "the directory has no standards.json; run `idevstd workspaces prune`"
		return r
	}
	ws, err := a.boundWorkspace(info.Path, "")
	if err != nil {
		r.Status, r.Message = batchFailed, errorText(err, "")
		return r
	}
	var (
		plan    *batchPlan
		status  string
		message string
	)
	captured := a.quiet(func() { plan, status, message, err = spec.plan(ws) })
	if err != nil {
		r.Status, r.Message = batchFailed, errorText(err, captured)
		return r
	}
	if plan == nil {
		r.Status, r.Message = status, message
		return r
	}
	res, runErr := a.runResolver(t, plan.tg, plan.st.previewArgs)
	preview, msg := batchResolve(res, runErr)
	if preview == nil {
		r.Status, r.Message = batchFailed, msg
		return r
	}
	if changed, _ := preview["changed_paths"].([]any); len(changed) == 0 {
		r.Status = batchUpToDate
		return r
	}
	fmt.Fprintf(a.Stderr, "%s\n", plan.st.summary(preview))
	r.Status, r.plan, r.preview = batchPending, plan, preview
	r.From, r.To = spec.label(preview)
	return r
}

// applyOne applies a previewed change and optionally commits the pin files.
func (a *App) applyOne(t *tools, spec batchSpec, r *batchResult) {
	git := a.isGitWorkTree(t, r.Path)
	if git {
		dirty, err := a.gitOutput(t, r.Path, append([]string{"status", "--porcelain", "--"}, pinFiles...)...)
		if err != nil {
			r.Status, r.Message = batchFailed, "cannot read the git status: "+err.Error()
			return
		}
		if dirty != "" {
			r.Status, r.Message = batchSkippedDirty, "standards.json, AGENTS.md or CLAUDE.md has uncommitted changes"
			return
		}
	}
	revision, _ := r.preview[r.plan.st.revisionKey].(string)
	args := append(append([]string{}, r.plan.st.previewArgs...), "--apply", "--expected-revision", revision)
	res, runErr := a.runResolver(t, r.plan.tg, args)
	applied, msg := batchResolve(res, runErr)
	if applied == nil {
		r.Status, r.Message = batchFailed, msg
		return
	}
	r.Status = batchUpgraded
	if !spec.commit || !git {
		return
	}
	files := changedPinFiles(r.Path, applied, r.preview)
	if len(files) == 0 {
		return
	}
	// add makes new (untracked) pin files known; commit with pathspecs takes
	// only these paths, never other staged or modified files.
	if _, err := a.gitOutput(t, r.Path, append([]string{"add", "--"}, files...)...); err != nil {
		r.Status, r.Message = batchFailed, "applied, but git add failed: "+err.Error()
		return
	}
	commitArgs := append([]string{"commit", "-q", "-m", spec.message(r.preview), "--"}, files...)
	if _, err := a.gitOutput(t, r.Path, commitArgs...); err != nil {
		r.Status, r.Message = batchFailed, "applied, but git commit failed: "+err.Error()
		return
	}
	if head, err := a.gitOutput(t, r.Path, "rev-parse", "HEAD"); err == nil {
		r.Commit = head
	}
}

// changedPinFiles lists the pin files named by the apply (or preview)
// changed_paths, relative to the workspace.
func changedPinFiles(dir string, docs ...map[string]any) []string {
	var files []string
	seen := map[string]bool{}
	for _, doc := range docs {
		paths, _ := doc["changed_paths"].([]any)
		for _, p := range paths {
			text, _ := p.(string)
			if filepath.IsAbs(text) {
				if rel, err := filepath.Rel(dir, text); err == nil {
					text = rel
				}
			}
			text = filepath.ToSlash(text)
			if hasString(pinFiles, text) && !seen[text] {
				seen[text] = true
				files = append(files, text)
			}
		}
		if len(files) > 0 {
			break
		}
	}
	return files
}

// gitOutput runs git in dir non-interactively and returns trimmed stdout.
func (a *App) gitOutput(t *tools, dir string, args ...string) (string, error) {
	res, err := a.Run("git", append([]string{"-C", dir}, args...), t.client.GitEnv())
	if err != nil {
		return "", err
	}
	if res.Exit != 0 {
		return "", fmt.Errorf("git %s exited %d: %s", args[0], res.Exit, clip(strings.TrimSpace(string(res.Stderr)), 200))
	}
	return strings.TrimSpace(string(res.Stdout)), nil
}

func (a *App) isGitWorkTree(t *tools, dir string) bool {
	out, err := a.gitOutput(t, dir, "rev-parse", "--is-inside-work-tree")
	return err == nil && out == "true"
}

// upgradeAll implements `upgrade --all [--to <ver>] [--yes] [--commit]`.
func (a *App) upgradeAll(rest []string, f *flagSet) (int, error) {
	to := f.value("--to")
	if !f.bools["--all"] || len(f.pos) != 0 || f.value("--workspace") != "" || (to != "" && !route.IsStrictSemver(to)) {
		a.usage()
		return 2, nil
	}
	t, err := a.newTools(f.value("--releases-root"))
	if err != nil {
		return 0, err
	}
	if _, _, ok := a.embeddedRuntime(); ok && to == "" {
		// The embedded core is what this binary ships: install it once for all.
		if _, exit, err := a.installEmbedded(t.root, true); err != nil {
			return 0, err
		} else if exit != 0 {
			return exit, nil
		}
	}
	yes := f.bools["--yes"]
	return a.runBatch(t, batchSpec{
		command: "upgrade", rest: rest, yes: yes, commit: f.bools["--commit"],
		plan: func(ws boundPin) (*batchPlan, string, string, error) {
			tg, err := a.selectTarget(t, "pin", ws.Dir, pinCapabilities, to)
			if err != nil {
				return nil, "", "", err
			}
			return &batchPlan{tg: tg, st: pinStep(t, tg, ws, "upgrade", rest, yes, nil, "")}, "", "", nil
		},
		label: func(p map[string]any) (string, string) {
			before, _ := p["before"].(map[string]any)
			after, _ := p["after"].(map[string]any)
			return fmt.Sprint(before["standards_release"]), fmt.Sprint(after["standards_release"])
		},
		message: func(p map[string]any) string {
			after, _ := p["after"].(map[string]any)
			return fmt.Sprintf("release: pin standards workspace to %v", after["standards_release"])
		},
	})
}

// packUpdateAll implements `pack update --all [--yes] [--commit]`.
func (a *App) packUpdateAll(rest []string, f *flagSet) (int, error) {
	if !f.bools["--all"] || len(f.pos) != 0 || f.value("--workspace") != "" || f.value("--to") != "" {
		a.usage()
		return 2, nil
	}
	t, err := a.newTools(f.value("--releases-root"))
	if err != nil {
		return 0, err
	}
	yes := f.bools["--yes"]
	full := append([]string{"update"}, rest...)
	type fetched struct {
		pack packInstalled
		err  error
	}
	newest := map[string]fetched{} // each pack is fetched once
	return a.runBatch(t, batchSpec{
		command: "pack", rest: full, yes: yes, commit: f.bools["--commit"],
		plan: func(ws boundPin) (*batchPlan, string, string, error) {
			if ws.Pack == nil {
				return nil, batchSkippedNoPack, "the workspace pins no rule pack", nil
			}
			name, pinned := ws.Pack.Name, ws.Pack.Release
			got, ok := newest[name]
			if !ok {
				got.pack, got.err = a.installPack(t, name, "", ws.Dir)
				newest[name] = got
			}
			if got.err != nil {
				return nil, "", "", got.err
			}
			if route.CompareSemver(got.pack.Release, pinned) <= 0 {
				return nil, batchUpToDate, "the newest tag is already pinned", nil
			}
			tg, note, err := a.selectPinTarget(t, ws, append(append([]string{}, pinCapabilities...), "pack-diff"))
			if err != nil {
				return nil, "", "", err
			}
			diffText, changed, err := a.packDiff(t, tg, name, pinned, got.pack.Release)
			if err != nil {
				return nil, "", "", err
			}
			if !changed {
				return nil, batchUpToDate, "no rule differences", nil
			}
			extra := []string{"--rule-pack", name + "@" + got.pack.Release}
			return &batchPlan{tg: tg, st: pinStep(t, tg, ws, "pack", full, yes, extra, note+diffText+"\n")}, "", "", nil
		},
		label: func(p map[string]any) (string, string) {
			before, _ := p["before"].(map[string]any)
			after, _ := p["after"].(map[string]any)
			return packLabel(before["rule_pack"]), packLabel(after["rule_pack"])
		},
		message: func(p map[string]any) string {
			after, _ := p["after"].(map[string]any)
			return "release: pin rule pack " + packLabel(after["rule_pack"])
		},
	})
}
