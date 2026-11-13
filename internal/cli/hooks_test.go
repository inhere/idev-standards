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

const (
	sugaOursFlow  = "hooks:\n  commands: [{command: [idevstd, script, continuation_hook, --agent, suga], timeout_ms: 10000}]\n"
	sugaOursBlock = "hooks:\n  command: [gofer, hook, generic, --agent, suga]\n  commands:\n    - command: [gofer, other]\n    - command:\n        - idevstd\n        - script\n        - continuation_hook\n        - --agent\n        - suga\n      timeout_ms: 10000\n"
)

// sugaCase writes content (nil = no file) to a config, runs `hooks <action>
// --agent suga` and asserts the file bytes never change.
func sugaCase(t *testing.T, content *string, action string) (map[string]any, string) {
	t.Helper()
	h, ws := hooksHarness(t)
	cfg := filepath.Join(t.TempDir(), "suga.yaml")
	if content != nil {
		os.WriteFile(cfg, []byte(*content), 0o644)
	}
	h.app.Getenv = func(k string) string {
		if k == "SUGA_CONFIG" {
			return cfg
		}
		return ""
	}
	if code := h.app.Main([]string{"hooks", action, "--agent", "suga", "--workspace", ws}); code != 0 {
		t.Fatalf("%s exit %d: %s", action, code, h.stderr.String())
	}
	data, err := os.ReadFile(cfg)
	if content == nil {
		if err == nil {
			t.Fatalf("config was created: %s", data)
		}
	} else if string(data) != *content {
		t.Fatalf("config changed: %q", data)
	}
	var out map[string]any
	if err := json.Unmarshal(h.stdout.Bytes(), &out); err != nil {
		t.Fatalf("stdout %s: %v", h.stdout.String(), err)
	}
	if out["requires"] != "suga >= 0.56.0" {
		t.Fatalf("requires: %v", out)
	}
	return out, h.stderr.String()
}

func sugaCmds(out map[string]any) []string {
	var r []string
	if l, ok := out["commands"].([]any); ok {
		for _, c := range l {
			r = append(r, c.(string))
		}
	}
	return r
}

func strp(s string) *string { return &s }

func TestHooksSugaInstallCases(t *testing.T) {
	wantSet := "suga config set hooks.commands '[{command: [idevstd, script, continuation_hook, --agent, suga], timeout_ms: 10000}]'"
	for name, content := range map[string]*string{
		"unset":      nil,
		"empty":      strp("model: x\n"),
		"legacy":     strp("model: x\nhooks:\n  command: [\"gofer\", \"hook\", \"generic\", \"--agent\", \"suga\"]\n  timeout_ms: 5\n"),
		"empty list": strp("hooks:\n  commands: []\n"),
	} {
		out, stderr := sugaCase(t, content, "install")
		cmds := sugaCmds(out)
		if out["status"] != "not installed" || len(cmds) != 1 || cmds[0] != wantSet || out["note"] == nil || !strings.Contains(stderr, "outside suga") {
			t.Fatalf("%s: %v / %s", name, out, stderr)
		}
		if strings.Contains(wantSet, "hooks.command ") || out["snippet"] != nil {
			t.Fatalf("%s: %v", name, out)
		}
	}
	if _, stderr := sugaCase(t, strp("hooks:\n  command: [gofer, hook]\n"), "install"); strings.Contains(stderr, "conflict") {
		t.Fatalf("conflict reported: %s", stderr)
	}
}

func TestHooksSugaInstallOtherEntriesGivesSnippetOnly(t *testing.T) {
	for name, content := range map[string]string{
		"flow":  "hooks:\n  commands: [{command: [gofer, other], timeout_ms: 5}]\n",
		"block": "hooks:\n  commands:\n    - command: [gofer, other]\n",
		"weird": "hooks:\n  commands: !!custom [x]\n",
		"bad":   "hooks:\n  commands:\n    - just a string: [\n    - [x]\n",
	} {
		out, stderr := sugaCase(t, strp(content), "install")
		if out["status"] != "not installed" || len(sugaCmds(out)) != 0 || out["snippet"] == nil || out["note"] == nil {
			t.Fatalf("%s: %v", name, out)
		}
		if strings.Contains(stderr, "suga config set") || !strings.Contains(stderr, "continuation_hook") {
			t.Fatalf("%s: %s", name, stderr)
		}
	}
}

func TestHooksSugaInstallDetectsOursInEitherPlace(t *testing.T) {
	for name, content := range map[string]string{"flow": sugaOursFlow, "block": sugaOursBlock} {
		out, _ := sugaCase(t, strp(content), "install")
		if out["status"] != "installed" || out["location"] != "commands" || out["snippet"] != nil || len(sugaCmds(out)) != 0 {
			t.Fatalf("%s: %v", name, out)
		}
	}
	legacy := "hooks:\n  command:\n    - idevstd\n    - script\n    - continuation_hook\n    - --agent\n    - suga\n"
	out, _ := sugaCase(t, &legacy, "install")
	if out["status"] != "installed" || out["location"] != "command" || !strings.Contains(out["note"].(string), "migrate") {
		t.Fatalf("legacy: %v", out)
	}
}

func TestHooksSugaUninstallCases(t *testing.T) {
	// only entry in commands
	out, _ := sugaCase(t, strp(sugaOursFlow), "uninstall")
	if out["status"] != "installed" || strings.Join(sugaCmds(out), "|") != sugaUnsetCommands {
		t.Fatalf("sole: %v", out)
	}
	// other entries present (and a legacy gofer hook that must stay)
	out, _ = sugaCase(t, strp(sugaOursBlock), "uninstall")
	if out["status"] != "installed" || len(sugaCmds(out)) != 0 || out["snippet"] == nil || out["note"] == nil {
		t.Fatalf("shared: %v", out)
	}
	// legacy location
	out, _ = sugaCase(t, strp("hooks:\n  command: [idevstd, script, continuation_hook, --agent, suga]\n"), "uninstall")
	if strings.Join(sugaCmds(out), "|") != sugaUnsetCommand {
		t.Fatalf("legacy: %v", out)
	}
	// nothing ours
	out, stderr := sugaCase(t, strp("hooks:\n  command: [gofer, hook]\n"), "uninstall")
	if out["status"] != "not installed" || len(sugaCmds(out)) != 0 || strings.Contains(stderr, "config unset") {
		t.Fatalf("none: %v %s", out, stderr)
	}
}

func TestHooksSugaCheckOKWarnFail(t *testing.T) {
	check := func(content *string, agent string) (int, string) {
		h, ws := hooksHarness(t)
		cfg := filepath.Join(t.TempDir(), "suga.yaml")
		if content != nil {
			os.WriteFile(cfg, []byte(*content), 0o644)
		}
		h.app.Getenv = func(k string) string {
			if k == "SUGA_CONFIG" {
				return cfg
			}
			return ""
		}
		args := []string{"hooks", "check", "--workspace", ws}
		if agent != "" {
			args = append(args, "--agent", agent)
		}
		code := h.app.Main(args)
		if content != nil {
			if data, _ := os.ReadFile(cfg); string(data) != *content {
				t.Fatalf("config changed")
			}
		}
		return code, h.stderr.String()
	}
	for name, content := range map[string]string{
		"commands": sugaOursFlow,
		"legacy":   "hooks:\n  command: [idevstd, script, continuation_hook, --agent, suga]\n",
	} {
		if code, stderr := check(&content, "suga"); code != 0 || !strings.Contains(stderr, "installed") {
			t.Fatalf("%s: %d %s", name, code, stderr)
		}
	}
	if code, stderr := check(strp("hooks:\n  command: [gofer, hook]\n"), "suga"); code != route.ExitError || !strings.Contains(stderr, "not installed") {
		t.Fatalf("FAIL: %d %s", code, stderr)
	}
	if code, stderr := check(nil, ""); code != 0 || !strings.Contains(stderr, "WARN") || !strings.Contains(stderr, "hook suga") {
		t.Fatalf("WARN: %d %s", code, stderr)
	}
}

func TestParseSugaHooksCommandsShapes(t *testing.T) {
	es, bad := parseSugaHooksCommands("hooks:\n  commands: [{command: [a, b], timeout_ms: 7}, {command: [\"c\"]}]\n")
	if bad || len(es) != 2 || strings.Join(es[0].tokens, " ") != "a b" || es[0].timeoutMS != 7 || es[1].tokens[0] != "c" {
		t.Fatalf("flow: %v %v", es, bad)
	}
	es, bad = parseSugaHooksCommands("hooks:\n  commands:\n    - timeout_ms: 3\n      command: [x]\n    - command: [y]\n")
	if bad || len(es) != 2 || es[0].timeoutMS != 3 || es[0].tokens[0] != "x" || es[1].tokens[0] != "y" {
		t.Fatalf("block: %v %v", es, bad)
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
