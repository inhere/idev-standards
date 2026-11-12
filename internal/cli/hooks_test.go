package cli

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/inhere/idev-standards/internal/route"
)

const claudeCmd = "idevstd script continuation_hook --agent claude"

func hooksHarness(t *testing.T) (*harness, string) {
	h := newHarness(t)
	ws := t.TempDir()
	h.app.Run = func(string, []string, []string) (route.CommandResult, error) { return route.CommandResult{}, nil }
	return h, ws
}

func stopCommands(t *testing.T, path string) []string {
	t.Helper()
	data, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	var doc struct {
		Hooks struct {
			Stop []struct {
				Hooks []struct{ Command string } `json:"hooks"`
			}
		} `json:"hooks"`
	}
	if err := json.Unmarshal(data, &doc); err != nil {
		t.Fatalf("%v: %s", err, data)
	}
	var out []string
	for _, e := range doc.Hooks.Stop {
		for _, h := range e.Hooks {
			out = append(out, h.Command)
		}
	}
	return out
}

// Goes through App.Main, the entry the binary uses.
func TestHooksDispatchInstallClaudeMergesAndIsIdempotent(t *testing.T) {
	h, ws := hooksHarness(t)
	path := filepath.Join(ws, ".claude", "settings.json")
	os.MkdirAll(filepath.Dir(path), 0o755)
	os.WriteFile(path, []byte(`{"zeta":1,"permissions":{"allow":["Bash"]},"hooks":{"Stop":[{"hooks":[{"type":"command","command":"other"}]}],"PreToolUse":[]}}`), 0o644)
	for i := 0; i < 2; i++ {
		if code := h.app.Main([]string{"hooks", "install", "--agent", "claude", "--workspace", ws, "--yes"}); code != 0 {
			t.Fatalf("install: %d %s", code, h.stderr.String())
		}
	}
	got := stopCommands(t, path)
	if len(got) != 2 || got[0] != "other" || got[1] != claudeCmd {
		t.Fatalf("stop commands %v", got)
	}
	data, _ := os.ReadFile(path)
	if !strings.Contains(string(data), `"PreToolUse"`) || strings.Index(string(data), `"zeta"`) > strings.Index(string(data), `"permissions"`) {
		t.Fatalf("keys or order lost: %s", data)
	}
	// uninstall removes only ours
	if code := h.app.Main([]string{"hooks", "uninstall", "--agent", "claude", "--workspace", ws, "--yes"}); code != 0 {
		t.Fatalf("uninstall: %d", code)
	}
	if got := stopCommands(t, path); len(got) != 1 || got[0] != "other" {
		t.Fatalf("after uninstall %v", got)
	}
}

func TestHooksInstallCreatesFileAndNeedsConfirmation(t *testing.T) {
	h, ws := hooksHarness(t)
	path := filepath.Join(ws, ".claude", "settings.json")
	if code := h.app.Main([]string{"hooks", "install", "--agent", "claude", "--workspace", ws}); code != 0 {
		t.Fatalf("preview: %d", code)
	}
	if _, err := os.Stat(path); err == nil {
		t.Fatal("no terminal and no --yes must not write")
	}
	if !strings.Contains(h.stdout.String(), `"status":"preview"`) {
		t.Fatalf("stdout %s", h.stdout.String())
	}
	h.stdout.Reset()
	h.app.Main([]string{"hooks", "install", "--agent", "claude", "--workspace", ws, "--yes"})
	if got := stopCommands(t, path); len(got) != 1 || got[0] != claudeCmd {
		t.Fatalf("created %v", got)
	}
}

func TestHooksInstallMalformedJSONFailsWithoutOverwrite(t *testing.T) {
	h, ws := hooksHarness(t)
	path := filepath.Join(ws, ".claude", "settings.json")
	os.MkdirAll(filepath.Dir(path), 0o755)
	os.WriteFile(path, []byte(`{"hooks": `), 0o644)
	if code := h.app.Main([]string{"hooks", "install", "--agent", "claude", "--workspace", ws, "--yes"}); code != route.ExitError {
		t.Fatalf("exit %d", code)
	}
	if h.errorCode(t) != hooksErrCode {
		t.Fatalf("stdout %s", h.stdout.String())
	}
	if data, _ := os.ReadFile(path); string(data) != `{"hooks": ` {
		t.Fatalf("overwritten: %s", data)
	}
}

func TestHooksCodexDefaultWritesNothingAndProjectMerges(t *testing.T) {
	h, ws := hooksHarness(t)
	if code := h.app.Main([]string{"hooks", "install", "--agent", "codex", "--workspace", ws, "--yes"}); code != 0 {
		t.Fatalf("exit %d", code)
	}
	if !strings.Contains(h.stderr.String(), "trust") {
		t.Fatalf("stderr %s", h.stderr.String())
	}
	if entries, _ := os.ReadDir(ws); len(entries) != 0 {
		t.Fatalf("wrote %v", entries)
	}
	if code := h.app.Main([]string{"hooks", "install", "--agent", "codex", "--project", "--workspace", ws, "--yes"}); code != 0 {
		t.Fatalf("project exit %d", code)
	}
	got := stopCommands(t, filepath.Join(ws, ".codex", "hooks.json"))
	if len(got) != 1 || got[0] != "idevstd script continuation_hook --agent codex" {
		t.Fatalf("codex %v", got)
	}
}

func TestHooksSugaPrintsCommandsDetectsConflictAndWritesNothing(t *testing.T) {
	h, ws := hooksHarness(t)
	cfg := filepath.Join(t.TempDir(), "suga.yaml")
	h.app.Getenv = func(k string) string {
		if k == "SUGA_CONFIG" {
			return cfg
		}
		return ""
	}
	run := func(args ...string) int {
		h.stderr.Reset()
		return h.app.Main(append([]string{"hooks"}, append(args, "--agent", "suga", "--workspace", ws)...))
	}
	if run("install") != 0 || !strings.Contains(h.stderr.String(), sugaSetCommand) || !strings.Contains(h.stderr.String(), "outside suga") {
		t.Fatalf("unset: %s", h.stderr.String())
	}
	os.WriteFile(cfg, []byte("model: x\nhooks:\n  command: [\"gofer\", \"hook\"]\n  timeout_ms: 5\n"), 0o644)
	run("install")
	if !strings.Contains(h.stderr.String(), `["gofer", "hook"]`) || strings.Contains(h.stderr.String(), "suga config set") {
		t.Fatalf("conflict: %s", h.stderr.String())
	}
	run("uninstall")
	if strings.Contains(h.stderr.String(), "config unset") {
		t.Fatalf("not ours: %s", h.stderr.String())
	}
	os.WriteFile(cfg, []byte("hooks:\n  command:\n    - idevstd\n    - script\n    - continuation_hook\n    - --agent\n    - suga\n"), 0o644)
	run("install")
	if !strings.Contains(h.stderr.String(), "installed") {
		t.Fatalf("ours: %s", h.stderr.String())
	}
	run("uninstall")
	if !strings.Contains(h.stderr.String(), sugaUnsetCommand) {
		t.Fatalf("uninstall ours: %s", h.stderr.String())
	}
}

func TestHooksCheckExitCodesAndTrackedWarning(t *testing.T) {
	h, ws := hooksHarness(t)
	if code := h.app.Main([]string{"hooks", "check", "--agent", "claude", "--workspace", ws}); code != route.ExitError {
		t.Fatalf("missing requested agent: %d", code)
	}
	h.stdout.Reset()
	if code := h.app.Main([]string{"hooks", "check", "--workspace", ws}); code != 0 {
		t.Fatalf("no agent requested: %d", code)
	}
	h.app.Main([]string{"hooks", "install", "--agent", "claude", "--workspace", ws, "--yes"})
	h.app.Run = func(name string, args []string, _ []string) (route.CommandResult, error) {
		return route.CommandResult{Stdout: []byte(".idevstd/supmode/state.json\n")}, nil
	}
	h.stdout.Reset()
	h.stderr.Reset()
	if code := h.app.Main([]string{"hooks", "check", "--agent", "claude", "--workspace", ws}); code != 0 {
		t.Fatalf("installed: %d %s", code, h.stderr.String())
	}
	if !strings.Contains(h.stderr.String(), "tracked by git") || !strings.Contains(h.stderr.String(), "state.json") {
		t.Fatalf("stderr %s", h.stderr.String())
	}
}

func TestHooksUsageErrorsAndScriptWhitelist(t *testing.T) {
	h, ws := hooksHarness(t)
	for _, args := range [][]string{{"hooks"}, {"hooks", "bogus"}, {"hooks", "install", "--workspace", ws}, {"hooks", "install", "--agent", "x"}} {
		if code := h.app.Main(args); code != 2 {
			t.Fatalf("%v: %d", args, code)
		}
	}
	if _, ok := scriptWhitelist["continuation_hook"]; !ok {
		t.Fatal("continuation_hook not whitelisted")
	}
}

func TestHooksSugaConfigPathFollowsSugaHome(t *testing.T) {
	h, _ := hooksHarness(t)
	home := t.TempDir()
	env := map[string]string{"SUGA_HOME": home}
	h.app.Getenv = func(k string) string { return env[k] }
	if got := h.app.sugaConfigPath(); got != filepath.Join(home, "config.yaml") {
		t.Fatalf("SUGA_HOME: %s", got)
	}
	env["SUGA_CONFIG"] = filepath.Join(home, "other.yaml")
	if got := h.app.sugaConfigPath(); got != env["SUGA_CONFIG"] {
		t.Fatalf("SUGA_CONFIG wins: %s", got)
	}
}

func TestHooksPreviewNextIncludesHooksSubcommand(t *testing.T) {
	h, ws := hooksHarness(t)
	check := func(sub string) {
		t.Helper()
		var out map[string]any
		if err := json.Unmarshal(h.stdout.Bytes(), &out); err != nil {
			t.Fatalf("%s stdout %s: %v", sub, h.stdout.String(), err)
		}
		next, _ := out["next"].(string)
		if out["status"] != "preview" || !strings.HasPrefix(next, "idevstd hooks "+sub+" ") || !strings.HasSuffix(next, " --yes") {
			t.Fatalf("%s next %q (stdout %s)", sub, next, h.stdout.String())
		}
	}
	h.app.Main([]string{"hooks", "install", "--agent", "claude", "--workspace", ws})
	check("install")
	h.stdout.Reset()
	h.app.Main([]string{"hooks", "install", "--agent", "claude", "--workspace", ws, "--yes"})
	h.stdout.Reset()
	h.app.Main([]string{"hooks", "uninstall", "--agent", "claude", "--workspace", ws})
	check("uninstall")
}
