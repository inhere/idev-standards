package route

import (
	"encoding/json"
	"path/filepath"
	"strings"
)

// Fixed, tracked script locations inside one release's Plugin root. These are
// path conventions only; the Locator verifies the release identity.
const (
	PluginRootRel       = "plugins/inhere-dev-standards"
	LoaderScriptsRel    = "skills/inhere-load-standards/scripts"
	LocatorFile         = "runtime_locator.py"
	ResolverFile        = "standards.py"
	TrustedLauncherFile = "trusted_launcher.py"
	PluginScriptsRel    = "scripts"
)

// PluginRoot returns the Plugin root inside a release directory.
func PluginRoot(releaseDir string) string { return filepath.Join(releaseDir, PluginRootRel) }

// LocatorPath returns the release's own Bootstrap Adapter.
func LocatorPath(pluginRoot string) string {
	return filepath.Join(pluginRoot, LoaderScriptsRel, LocatorFile)
}

// ResolverPath returns the expected canonical Loader (used by `which` only;
// real runs take the path from the Locator's selection).
func ResolverPath(pluginRoot string) string {
	return filepath.Join(pluginRoot, LoaderScriptsRel, ResolverFile)
}

// TrustedLauncherPath returns the expected tracked Trusted Launcher.
func TrustedLauncherPath(pluginRoot string) string {
	return filepath.Join(pluginRoot, LoaderScriptsRel, TrustedLauncherFile)
}

// ScriptPaths maps each whitelisted `script <name>` to its tracked location
// relative to the Plugin root (GW-D05). Most live under scripts/; a Skill's
// own script keeps its Skill-relative path.
var ScriptPaths = map[string]string{
	"continuation_check":         "scripts/continuation_check.py",
	"continuation_hook":          "scripts/continuation_hook.py",
	"codex_continuation_wrapper": "scripts/codex_continuation_wrapper.py",
	"runtime_release_promotion":  "scripts/runtime_release_promotion.py",
	"git_candidate_revision":     "scripts/git_candidate_revision.py",
	"validate_project":           "scripts/validate_project.py",
	"release_flow":               "scripts/release_flow.py",
	"rule_lint":                  "scripts/rule_lint.py",
	"validate_document":          "skills/inhere-doc-workflow/scripts/validate_document.py",
}

// PluginScriptPath returns <plugin-root>/<ScriptPaths[name]>, falling back to
// <plugin-root>/scripts/<name>.py for names outside the map.
func PluginScriptPath(pluginRoot, name string) string {
	if rel, ok := ScriptPaths[name]; ok {
		return filepath.Join(pluginRoot, filepath.FromSlash(rel))
	}
	return filepath.Join(pluginRoot, PluginScriptsRel, name+".py")
}

// Selection is the subset of the Locator's runtime-selection/v1 payload that
// the binary consumes. Raw keeps the full document for pass-through output.
type Selection struct {
	Status              string   `json:"status"`
	PluginRoot          string   `json:"plugin_root"`
	ResolverPath        string   `json:"resolver_path"`
	TrustedLauncherPath string   `json:"trusted_launcher_path"`
	StandardsRelease    string   `json:"standards_release"`
	Capabilities        []string `json:"capabilities"`
	Raw                 []byte   `json:"-"`
}

// CommandResult is what a CommandRunner returns for a captured subprocess.
type CommandResult struct {
	Stdout []byte
	Stderr []byte
	Exit   int
}

// CommandRunner runs a program with arguments and captures its output.
// extraEnv entries (KEY=VALUE) are appended to the inherited environment so
// the resolved releases root reaches the Python scripts even when it only
// came from the config file. A non-nil error means the process could not be
// started at all.
type CommandRunner func(name string, args []string, extraEnv []string) (CommandResult, error)

// LocateOutcome distinguishes a usable selection from a Locator refusal that
// must be passed through verbatim (its stdout, stderr and exit code).
type LocateOutcome struct {
	Selection *Selection
	Result    CommandResult
	Passthru  bool
}

// Locate runs `<python> <locator> select <args>` and validates that the chosen
// resolver lives under pluginRoot. Any Locator refusal is passed through.
func Locate(run CommandRunner, python []string, pluginRoot string, selectArgs []string, extraEnv []string) (*LocateOutcome, error) {
	args := append(append([]string{}, python[1:]...), LocatorPath(pluginRoot), "select")
	args = append(args, selectArgs...)
	res, err := run(python[0], args, extraEnv)
	if err != nil {
		return nil, newError(CodeLocatorDispatchFailed, "cannot start Locator %s: %v", LocatorPath(pluginRoot), err)
	}
	if res.Exit != 0 {
		return &LocateOutcome{Result: res, Passthru: true}, nil
	}
	var sel Selection
	if err := json.Unmarshal(res.Stdout, &sel); err != nil {
		return nil, newError(CodeLocatorDispatchFailed, "Locator select did not return JSON: %v", err)
	}
	sel.Raw = res.Stdout
	if sel.Status != "SELECTED" {
		return &LocateOutcome{Result: res, Passthru: true}, nil
	}
	if !Contains(pluginRoot, sel.ResolverPath) || !Contains(pluginRoot, sel.PluginRoot) {
		return nil, newError(CodeLocatorDispatchFailed,
			"Locator selected %s outside the routed Plugin root %s", sel.ResolverPath, pluginRoot)
	}
	return &LocateOutcome{Selection: &sel, Result: res}, nil
}

// Contains reports whether path is base itself or lies beneath it.
func Contains(base, path string) bool {
	if path == "" {
		return false
	}
	rel, err := filepath.Rel(filepath.Clean(base), filepath.Clean(path))
	if err != nil {
		return false
	}
	return rel == "." || (rel != ".." && !strings.HasPrefix(rel, ".."+string(filepath.Separator)))
}
