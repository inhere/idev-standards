package cli

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strings"

	"github.com/inhere/idev-standards/internal/route"
)

// boundPin is the part of a workspace standards.json that the orchestration
// reads to word summaries and to find the pinned pack. Its validity is the
// target release's `pin` to judge.
type boundPin struct {
	Dir      string
	Release  string
	Revision string
	Profiles []string
	Pack     *pinnedPack
}

// pinnedPack is the workspace's rule_pack pin.
type pinnedPack struct {
	Name     string `json:"name"`
	Release  string `json:"release"`
	Revision string `json:"revision"`
}

// boundWorkspace finds the workspace holding standards.json at or above the
// requested directory; an unbound directory is pointed at `idevstd init`.
func (a *App) boundWorkspace(flag, initHint string) (boundPin, error) {
	start, err := a.absWorkspace(flag)
	if err != nil {
		return boundPin{}, err
	}
	manifest, err := route.FindManifest(start)
	if err != nil {
		if re, ok := err.(*route.Error); ok {
			re.Next = initHint
		}
		return boundPin{}, err
	}
	raw, err := os.ReadFile(manifest)
	if err != nil {
		return boundPin{}, &route.Error{Code: route.CodeManifestNotFound, Message: fmt.Sprintf("cannot read %s: %v", manifest, err)}
	}
	var doc struct {
		Release  string      `json:"standards_release"`
		Revision string      `json:"standards_revision"`
		Profiles []string    `json:"profiles"`
		Pack     *pinnedPack `json:"rule_pack"`
	}
	if err := json.Unmarshal(raw, &doc); err != nil {
		return boundPin{}, &route.Error{Code: route.CodeManifestNotFound, Message: fmt.Sprintf("%s is not valid JSON: %v", manifest, err)}
	}
	return boundPin{Dir: filepath.Dir(manifest), Release: doc.Release, Revision: doc.Revision, Profiles: doc.Profiles, Pack: doc.Pack}, nil
}

// pinStep builds the `pin` preview/apply of the target release. extra holds
// the pack and profile arguments; prefix is text shown before the pin summary.
func pinStep(t *tools, tg *target, ws boundPin, cmd string, rest []string, yes bool, extra []string, prefix string) step {
	args := append([]string{"pin", "--workspace", ws.Dir, "--releases-root", t.root, "--consumer-mode",
		"--release", tg.Release}, extra...)
	return step{
		title:       "pin",
		previewArgs: args,
		revisionKey: "expected_revision",
		summary:     func(r map[string]any) string { return prefix + pinSummary(r) },
		sameCommand: withYes(cmd, rest),
		yes:         yes,
		workspace:   ws.Dir,
	}
}

func pinSummary(r map[string]any) string {
	before, _ := r["before"].(map[string]any)
	after, _ := r["after"].(map[string]any)
	rev, _ := r["expected_revision"].(string)
	var b strings.Builder
	fmt.Fprintf(&b, "pin %s\n", statusWord(r))
	fmt.Fprintf(&b, "  workspace: %v\n", r["workspace_root"])
	fmt.Fprintf(&b, "  runtime:   %v -> %v (revision %s)\n", before["standards_release"], after["standards_release"], shortRevision(rev))
	fmt.Fprintf(&b, "  profiles:  %s -> %s\n", joinAny(before["profiles"]), joinAny(after["profiles"]))
	fmt.Fprintf(&b, "  rule pack: %s -> %s\n", packLabel(before["rule_pack"]), packLabel(after["rule_pack"]))
	fmt.Fprintf(&b, "  files:     %s", fileActions(r))
	return b.String()
}

func packLabel(v any) string {
	pack, ok := v.(map[string]any)
	if !ok {
		return "none"
	}
	return fmt.Sprintf("%v@%v", pack["name"], pack["release"])
}

// packUse implements `pack use <name>:<profile>...`: install the pack when it
// is missing, then let the target release's `pin` replace the pack profiles
// (core profiles are kept).
func (a *App) packUse(args []string) (int, error) {
	f, ok := parseFlagArgs(args, []string{"--workspace", "--releases-root"}, []string{"--yes"})
	if !ok || len(f.pos) == 0 {
		a.usage()
		return 2, nil
	}
	name := ""
	for _, p := range f.pos {
		pname, profile, found := strings.Cut(p, ":")
		if !found || profile == "" || !packNameRe.MatchString(pname) || (name != "" && name != pname) {
			a.usage()
			return 2, nil
		}
		name = pname
	}
	ws, err := a.boundWorkspace(f.value("--workspace"), "idevstd init --profile "+shellQuote(f.pos[0]))
	if err != nil {
		return 0, err
	}
	t, err := a.newTools(f.value("--releases-root"))
	if err != nil {
		return 0, err
	}
	version, err := a.ensurePack(t, name, ws.Dir)
	if err != nil {
		return 0, err
	}
	tg, note, err := a.selectPinTarget(t, ws, pinCapabilities)
	if err != nil {
		return 0, err
	}
	extra := []string{"--rule-pack", name + "@" + version}
	for _, p := range f.pos {
		extra = append(extra, "--profile", p)
	}
	return a.previewAndApply(t, tg, pinStep(t, tg, ws, "pack", append([]string{"use"}, args...), f.bools["--yes"], extra, note))
}

// packUpdate implements `pack update [--to <ver>]`: install the target pack
// version, summarize the rule differences with the target release's
// `pack-diff`, and pin it after confirmation. No differences: already current.
func (a *App) packUpdate(args []string) (int, error) {
	f, ok := parseFlagArgs(args, []string{"--workspace", "--releases-root", "--to"}, []string{"--yes", "--all", "--commit"})
	to := ""
	if ok {
		to = f.value("--to")
	}
	if ok && (f.bools["--all"] || f.bools["--commit"]) {
		return a.packUpdateAll(args, f)
	}
	if !ok || len(f.pos) != 0 || (to != "" && !route.IsStrictSemver(to)) {
		a.usage()
		return 2, nil
	}
	ws, err := a.boundWorkspace(f.value("--workspace"), "idevstd init --profile <pack>:<profile>")
	if err != nil {
		return 0, err
	}
	if ws.Pack == nil {
		return 0, &route.Error{Code: route.CodePackNotPinned, Message: "the workspace " + ws.Dir + " pins no rule pack"}
	}
	t, err := a.newTools(f.value("--releases-root"))
	if err != nil {
		return 0, err
	}
	name, pinned := ws.Pack.Name, ws.Pack.Release
	installed, err := a.installPack(t, name, to, ws.Dir)
	if err != nil {
		return 0, err
	}
	if to == "" && route.CompareSemver(installed.Release, pinned) <= 0 {
		return a.upToDateResult(ws.Dir, f.bools["--yes"], upToDate(name, pinned, installed.Release, "the newest tag is already pinned"))
	}
	tg, note, err := a.selectPinTarget(t, ws, append(append([]string{}, pinCapabilities...), "pack-diff"))
	if err != nil {
		return 0, err
	}
	diffText, changed, err := a.packDiff(t, tg, name, pinned, installed.Release)
	if err != nil {
		return 0, err
	}
	if !changed {
		return a.upToDateResult(ws.Dir, f.bools["--yes"], upToDate(name, pinned, installed.Release, "no rule differences"))
	}
	extra := []string{"--rule-pack", name + "@" + installed.Release}
	return a.previewAndApply(t, tg, pinStep(t, tg, ws, "pack", append([]string{"update"}, args...), f.bools["--yes"], extra, note+diffText+"\n"))
}

// upToDateResult reports an UP_TO_DATE pack update; with --yes the confirmed
// binding is registered like an applied change.
func (a *App) upToDateResult(dir string, yes bool, doc map[string]string) (int, error) {
	if err := writeJSON(a.Stdout, doc); err != nil {
		return 0, err
	}
	if yes {
		a.registerWorkspace(dir)
	}
	return 0, nil
}

func upToDate(name, pinned, installed, note string) map[string]string {
	return map[string]string{"status": "UP_TO_DATE", "pack": name, "pinned": pinned, "installed": installed, "note": note}
}

// packDiff asks the target release to compare two installed pack versions and
// renders the result. An old version that is no longer installed counts as a
// change without details.
func (a *App) packDiff(t *tools, tg *target, name, from, to string) (string, bool, error) {
	fromDir := filepath.Join(t.root, "packs", name, from)
	if info, err := os.Stat(fromDir); err != nil || !info.IsDir() {
		return fmt.Sprintf("rule pack %s: %s -> %s (the old version is not installed; no rule comparison)", name, from, to), true, nil
	}
	res, err := a.runResolver(t, tg, []string{"pack-diff", "--from", fromDir,
		"--to", filepath.Join(t.root, "packs", name, to), "--standards-root", tg.Selection.PluginRoot})
	if err != nil {
		return "", false, err
	}
	doc, fail := a.resolverResult(res, nil)
	if fail != nil {
		return "", false, fail
	}
	var b strings.Builder
	fmt.Fprintf(&b, "rule pack %s: %s -> %s", name, from, to)
	changed := false
	for _, key := range []string{"added", "removed", "changed", "profiles_changed"} {
		if items, _ := doc[key].([]any); len(items) > 0 {
			changed = true
			fmt.Fprintf(&b, "\n  %s (%d): %s", key, len(items), clip(joinAny(doc[key]), 200))
		}
	}
	return b.String(), changed, nil
}

func clip(s string, limit int) string {
	if len(s) <= limit {
		return s
	}
	return s[:limit] + "..."
}

// upgrade implements `upgrade [--to <ver>]`: move the workspace's core pin to
// the embedded runtime (installed offline), to the highest installed core
// that can pin, or to --to (installed first when missing).
func (a *App) upgrade(o options) (int, error) {
	f, ok := parseFlagArgs(o.rest, []string{"--workspace", "--releases-root", "--to"}, []string{"--yes", "--all", "--commit"})
	to := ""
	if ok {
		to = f.value("--to")
	}
	if ok && (f.bools["--all"] || f.bools["--commit"]) {
		return a.upgradeAll(o.rest, f)
	}
	if !ok || len(f.pos) != 0 || (to != "" && !route.IsStrictSemver(to)) {
		a.usage()
		return 2, nil
	}
	ws, err := a.boundWorkspace(f.value("--workspace"), "idevstd init --profile <profile>")
	if err != nil {
		return 0, err
	}
	t, err := a.newTools(f.value("--releases-root"))
	if err != nil {
		return 0, err
	}
	if _, _, ok := a.embeddedRuntime(); ok && to == "" {
		// The embedded core is what this binary ships: make sure it is there.
		if _, exit, err := a.installEmbedded(t.root, true); err != nil {
			return 0, err
		} else if exit != 0 {
			return exit, nil
		}
	}
	tg, err := a.selectTarget(t, "pin", ws.Dir, pinCapabilities, to)
	if err != nil {
		return 0, err
	}
	return a.previewAndApply(t, tg, pinStep(t, tg, ws, "upgrade", o.rest, f.bools["--yes"], nil, ""))
}
