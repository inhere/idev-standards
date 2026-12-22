package route

import (
	"path/filepath"
	"strings"
)

// Fixed, tracked script locations inside the Plugin root. These are path
// conventions only; the runtime itself is verified elsewhere.
const (
	PluginRootRel    = "plugins/inhere-dev-standards"
	LoaderScriptsRel = "skills/inhere-load-standards/scripts"
	ResolverFile     = "standards.py"
	PluginScriptsRel = "scripts"
)

// PluginRoot returns the Plugin root inside the single runtime directory.
func PluginRoot(runtimeRoot string) string { return filepath.Join(runtimeRoot, PluginRootRel) }

// ResolverPath returns the expected canonical Loader.
func ResolverPath(pluginRoot string) string {
	return filepath.Join(pluginRoot, LoaderScriptsRel, ResolverFile)
}

// ScriptPaths maps each whitelisted `script <name>` to its tracked location
// relative to the Plugin root. Most live under scripts/; a Skill's own script
// keeps its Skill-relative path.
var ScriptPaths = map[string]string{
	"continuation_check":         "scripts/continuation_check.py",
	"continuation_hook":          "scripts/continuation_hook.py",
	"codex_continuation_wrapper": "scripts/codex_continuation_wrapper.py",
	"git_candidate_revision":     "scripts/git_candidate_revision.py",
	"validate_project":           "scripts/validate_project.py",
	"release_flow":               "scripts/release_flow.py",
	"rule_lint":                  "scripts/rule_lint.py",
	"validate_document":          "skills/inhere-doc-workflow/scripts/validate_document.py",
	"validate_preflight":         "skills/inhere-run-supmode/scripts/validate_preflight.py",
	"validate_handoff":           "skills/inhere-create-handoff/scripts/validate_handoff.py",
}

// PluginScriptPath returns <plugin-root>/<ScriptPaths[name]>, falling back to
// <plugin-root>/scripts/<name>.py for names outside the map.
func PluginScriptPath(pluginRoot, name string) string {
	if rel, ok := ScriptPaths[name]; ok {
		return filepath.Join(pluginRoot, filepath.FromSlash(rel))
	}
	return filepath.Join(pluginRoot, PluginScriptsRel, name+".py")
}

// CommandResult is what a CommandRunner returns for a captured subprocess.
type CommandResult struct {
	Stdout []byte
	Stderr []byte
	Exit   int
}

// CommandRunner runs a program with arguments and captures its output.
// extraEnv entries (KEY=VALUE) are appended to the inherited environment.
// A non-nil error means the process could not be started at all.
type CommandRunner func(name string, args []string, extraEnv []string) (CommandResult, error)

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
