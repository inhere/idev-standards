package cli

import (
	"fmt"
	"os"
	"strings"

	"github.com/inhere/idev-standards/internal/route"
)

// initCommand implements `idevstd init`: binds a workspace with a versionless
// standards.json by running the single runtime's `standards.py init` directly.
func (a *App) initCommand(o options) (int, error) {
	f, ok := parseFlagArgs(o.rest, []string{"--workspace", "--profile", "--agent", "--runtime-root", "--rule-pack"}, []string{"--yes"})
	var profiles []string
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
	t, err := a.newTools(f.value("--runtime-root"))
	if err != nil {
		return 0, err
	}
	if err := t.requireResolver(); err != nil {
		if _, _, hasEmbedded := a.embeddedRuntime(); hasEmbedded {
			if _, instErr := a.installEmbeddedRuntime(t.runtimeRoot, true); instErr != nil {
				return 0, instErr
			}
		} else {
			return 0, err
		}
	}

	rulePack := f.value("--rule-pack")
	if rulePack != "" {
		rulePack, _, _ = strings.Cut(rulePack, "@")
	}
	if packName := packOfProfiles(profiles); packName != "" && rulePack == "" {
		if _, err := a.ensurePack(t, packName); err != nil {
			return 0, err
		}
		rulePack = packName
	} else if rulePack != "" {
		if _, err := a.ensurePack(t, rulePack); err != nil {
			return 0, err
		}
	}

	args := []string{"init", "--workspace", workspace, "--standards-root", t.pluginRoot, "--consumer-mode"}
	for _, p := range profiles {
		args = append(args, "--profile", p)
	}
	for _, agent := range f.values["--agent"] {
		args = append(args, "--agent", agent)
	}
	if rulePack != "" {
		args = append(args, "--rule-pack", rulePack)
	}
	return a.previewAndApply(t, step{
		title:       "init",
		previewArgs: args,
		revisionKey: "standards_revision",
		summary:     func(r map[string]any) string { return initSummary(r, t.runtimeRoot) },
		conflictNext: map[string]string{
			"INIT_TARGET_CONFLICT": packUseHint(profiles),
		},
		sameCommand: withYes("init", o.rest),
		yes:         f.bools["--yes"],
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

func initSummary(r map[string]any, runtimeRoot string) string {
	var b strings.Builder
	fmt.Fprintf(&b, "init %s\n", statusWord(r))
	fmt.Fprintf(&b, "  workspace: %v\n", r["workspace_root"])
	rev, _ := r["standards_revision"].(string)
	fmt.Fprintf(&b, "  runtime:   %s (revision %s)\n", runtimeRoot, shortRevision(rev))
	fmt.Fprintf(&b, "  profiles:  %s\n", joinAny(r["profiles"]))
	switch pack := r["rule_pack"].(type) {
	case string:
		if pack != "" {
			fmt.Fprintf(&b, "  rule pack: %s\n", pack)
		}
	case map[string]any:
		fmt.Fprintf(&b, "  rule pack: %v\n", pack["name"])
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
