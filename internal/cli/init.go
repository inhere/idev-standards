package cli

import (
	"fmt"
	"os"
	"strings"

	"github.com/inhere/idev-standards/internal/route"
)

// Capabilities a target release must declare (standards-catalog.json).
var (
	initCapabilities = []string{"init-rule-pack"}
	pinCapabilities  = []string{"pin"}
)

// initCommand implements `idevstd init`. Orchestration only: the target
// release (the highest installed one that can init rule packs, or the embedded
// core installed offline) runs its own `init` in migration-target mode, so its
// Resolver checks that it is a clean, detached, self-contained runtime.
func (a *App) initCommand(o options) (int, error) {
	f, ok := parseFlagArgs(o.rest, []string{"--workspace", "--profile", "--agent", "--releases-root", "--rule-pack"}, []string{"--yes"})
	profiles := []string(nil)
	if ok {
		profiles = f.values["--profile"]
	}
	if !ok || len(f.pos) != 0 || len(profiles) == 0 {
		a.usage()
		return 2, nil
	}
	workspace, err := a.absWorkspace(f.value("--workspace"))
	if err != nil {
		return 0, err
	}
	if info, statErr := os.Stat(workspace); statErr != nil || !info.IsDir() {
		return 0, &route.Error{Code: route.CodeManifestNotFound, Message: "workspace does not exist: " + workspace}
	}
	t, err := a.newTools(f.value("--releases-root"))
	if err != nil {
		return 0, err
	}
	tg, err := a.selectTarget(t, "init", workspace, initCapabilities, "")
	if err != nil {
		return 0, err
	}
	rulePack := f.value("--rule-pack")
	if packName := packOfProfiles(profiles); packName != "" && rulePack == "" {
		version, err := a.ensurePack(t, packName, workspace)
		if err != nil {
			return 0, err
		}
		rulePack = packName + "@" + version
	}
	args := []string{"init", "--workspace", workspace, "--release", tg.Release, "--releases-root", t.root,
		"--migration-target", "--consumer-mode", "--pin-current-revision"}
	for _, p := range profiles {
		args = append(args, "--profile", p)
	}
	for _, agent := range f.values["--agent"] {
		args = append(args, "--agent", agent)
	}
	if rulePack != "" {
		args = append(args, "--rule-pack", rulePack)
	}
	return a.previewAndApply(t, tg, step{
		title:       "init",
		previewArgs: args,
		revisionKey: "standards_revision",
		summary:     func(r map[string]any) string { return initSummary(r, tg.Release) },
		conflictNext: map[string]string{
			// The workspace already has a different binding: change it with pack use.
			"INIT_TARGET_CONFLICT": packUseHint(profiles),
		},
		sameCommand: withYes("init", o.rest),
		yes:         f.bools["--yes"],
		workspace:   workspace,
	})
}

// packOfProfiles returns the pack name of the first <pack>:<profile> entry.
func packOfProfiles(profiles []string) string {
	for _, p := range profiles {
		if name, _, found := strings.Cut(p, ":"); found {
			return name
		}
	}
	return ""
}

// packUseHint is the `next` that points an already bound workspace at pack use.
func packUseHint(profiles []string) string {
	var packed []string
	for _, p := range profiles {
		if strings.Contains(p, ":") {
			packed = append(packed, shellQuote(p))
		}
	}
	if len(packed) == 0 {
		return "idevstd pack use <pack>:<profile>"
	}
	return "idevstd pack use " + strings.Join(packed, " ")
}

func initSummary(r map[string]any, release string) string {
	var b strings.Builder
	fmt.Fprintf(&b, "init %s\n", statusWord(r))
	fmt.Fprintf(&b, "  workspace: %v\n", r["workspace_root"])
	rev, _ := r["standards_revision"].(string)
	fmt.Fprintf(&b, "  runtime:   %s (revision %s)\n", release, shortRevision(rev))
	fmt.Fprintf(&b, "  profiles:  %s\n", joinAny(r["profiles"]))
	if pack, ok := r["rule_pack"].(map[string]any); ok {
		fmt.Fprintf(&b, "  rule pack: %v@%v\n", pack["name"], pack["release"])
	}
	fmt.Fprintf(&b, "  files:     %s", fileActions(r))
	return b.String()
}

func statusWord(r map[string]any) string {
	if s, _ := r["status"].(string); s != "" {
		return strings.ToLower(s)
	}
	return "preview"
}

func joinAny(v any) string {
	items, _ := v.([]any)
	parts := make([]string, 0, len(items))
	for _, item := range items {
		parts = append(parts, fmt.Sprint(item))
	}
	if len(parts) == 0 {
		return "-"
	}
	return strings.Join(parts, ", ")
}

// fileActions renders the actions that are not "unchanged".
func fileActions(r map[string]any) string {
	actions, _ := r["actions"].([]any)
	var parts []string
	for _, item := range actions {
		entry, _ := item.(map[string]any)
		if action, _ := entry["action"].(string); action != "" && action != "unchanged" {
			parts = append(parts, fmt.Sprintf("%s %v", action, entry["path"]))
		}
	}
	if len(parts) == 0 {
		return "no changes"
	}
	return strings.Join(parts, ", ")
}
