package cli

import (
	"bytes"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strings"

	"github.com/inhere/idev-standards/internal/route"
)

// Continuation hook installation (`idevstd hooks install|check|uninstall`).
// It only edits the Stop hook registration of each agent; the hook script
// itself is the tracked Plugin script `continuation_hook`.

const (
	hooksErrCode       = "IDEV_STD_HOOKS_FILE_INVALID"
	supmodeDirRel      = ".idevstd/supmode"
	supmodeStateRel    = ".idevstd/supmode/state.json"
	supmodeCooldownRel = ".idevstd/supmode/continuation.json"
	sugaNote           = "run these in a terminal outside suga: suga refuses changes to protected keys from inside a suga session or without a TTY"
	sugaSetCommand     = `suga config set hooks.command '["idevstd","script","continuation_hook","--agent","suga"]'`
	sugaSetTimeout     = "suga config set hooks.timeout_ms 10000"
	sugaUnsetCommand   = "suga config unset hooks.command"
)

var hookAgents = []string{"claude", "codex", "suga"}

// hookCommand is the exact command string registered for an agent.
func hookCommand(agent string) string {
	return "idevstd script continuation_hook --agent " + agent
}

func (a *App) hooks(o options) (int, error) {
	if len(o.rest) == 0 {
		a.usage()
		return 2, nil
	}
	sub, rest := o.rest[0], o.rest[1:]
	bools := []string{}
	switch sub {
	case "install", "uninstall":
		bools = []string{"--yes", "--project"}
	case "check":
	default:
		a.usage()
		return 2, nil
	}
	f, ok := parseFlagArgs(rest, []string{"--agent", "--workspace"}, bools)
	if !ok || len(f.pos) != 0 {
		a.usage()
		return 2, nil
	}
	agent := f.value("--agent")
	if agent != "" && !containsStr(hookAgents, agent) {
		a.usage()
		return 2, nil
	}
	if agent == "" && sub != "check" {
		a.usage()
		return 2, nil
	}
	ws, err := a.absWorkspace(f.value("--workspace"))
	if err != nil {
		return 0, err
	}
	switch sub {
	case "install":
		return a.hooksInstall(agent, ws, f.bools["--project"], f.bools["--yes"], o.rest)
	case "uninstall":
		return a.hooksUninstall(agent, ws, f.bools["--project"], f.bools["--yes"], o.rest)
	}
	return a.hooksCheck(agent, ws)
}

func containsStr(list []string, s string) bool {
	for _, x := range list {
		if x == s {
			return true
		}
	}
	return false
}

// hookFile is the workspace file that carries an agent's Stop hook; empty for
// agents that have none (suga, codex without --project).
func hookFile(agent, ws string, project bool) string {
	switch {
	case agent == "claude":
		return filepath.Join(ws, ".claude", "settings.json")
	case agent == "codex" && project:
		return filepath.Join(ws, ".codex", "hooks.json")
	}
	return ""
}

func (a *App) hooksInstall(agent, ws string, project, yes bool, argv []string) (int, error) {
	out := map[string]any{"command": "hooks install", "agent": agent, "workspace": ws}
	switch {
	case agent == "suga":
		return a.sugaReport("install", out)
	case agent == "codex" && !project:
		out["status"] = "plugin-provided"
		out["note"] = "the IDEV-STD Codex plugin already carries the Stop hook (installed via release refresh-cache); nothing written"
		out["trust"] = "confirm hook trust once inside an interactive Codex session"
		fmt.Fprintln(a.Stderr, "codex: "+out["note"].(string))
		fmt.Fprintln(a.Stderr, "codex: "+out["trust"].(string))
		fmt.Fprintln(a.Stderr, "codex: use --project to also write <workspace>/.codex/hooks.json")
		return 0, writeJSON(a.Stdout, out)
	}
	path := hookFile(agent, ws, project)
	doc, err := readHookDoc(path)
	if err != nil {
		return 0, err
	}
	out["path"] = path
	if !doc.add(hookCommand(agent)) {
		out["status"] = "unchanged"
		fmt.Fprintf(a.Stderr, "hooks install: already installed in %s\n", path)
		return 0, writeJSON(a.Stdout, out)
	}
	fmt.Fprintf(a.Stderr, "hooks install (preview)\n  file:    %s\n  add:     Stop hook `%s`\n", path, hookCommand(agent))
	if !yes {
		if !a.interactive() || !a.confirm("apply? [y/N] ") {
			out["status"] = "preview"
			out["next"] = "idevstd hooks " + strings.Join(append(append([]string{}, argv...), "--yes"), " ")
			if a.interactive() {
				fmt.Fprintln(a.Stderr, "not applied")
			} else {
				fmt.Fprintln(a.Stderr, "no terminal: not applied; run again with --yes")
			}
			return 0, writeJSON(a.Stdout, out)
		}
	}
	if err := doc.save(path); err != nil {
		return 0, err
	}
	out["status"] = "installed"
	fmt.Fprintf(a.Stderr, "hooks install: installed in %s\n", path)
	return 0, writeJSON(a.Stdout, out)
}

func (a *App) hooksUninstall(agent, ws string, project, yes bool, argv []string) (int, error) {
	out := map[string]any{"command": "hooks uninstall", "agent": agent, "workspace": ws}
	switch {
	case agent == "suga":
		return a.sugaReport("uninstall", out)
	case agent == "codex" && !project:
		out["status"] = "plugin-provided"
		out["note"] = "the Codex plugin hook is removed by uninstalling the plugin; use --project to remove <workspace>/.codex/hooks.json entry"
		fmt.Fprintln(a.Stderr, "codex: "+out["note"].(string))
		return 0, writeJSON(a.Stdout, out)
	}
	path := hookFile(agent, ws, project)
	out["path"] = path
	if _, err := os.Stat(path); err != nil {
		out["status"] = "unchanged"
		fmt.Fprintf(a.Stderr, "hooks uninstall: %s does not exist\n", path)
		return 0, writeJSON(a.Stdout, out)
	}
	doc, err := readHookDoc(path)
	if err != nil {
		return 0, err
	}
	if !doc.remove(hookCommand(agent)) {
		out["status"] = "unchanged"
		fmt.Fprintf(a.Stderr, "hooks uninstall: no entry `%s` in %s\n", hookCommand(agent), path)
		return 0, writeJSON(a.Stdout, out)
	}
	fmt.Fprintf(a.Stderr, "hooks uninstall (preview)\n  file:    %s\n  remove:  Stop hook `%s`\n", path, hookCommand(agent))
	if !yes {
		if !a.interactive() || !a.confirm("apply? [y/N] ") {
			out["status"] = "preview"
			out["next"] = "idevstd hooks " + strings.Join(append(append([]string{}, argv...), "--yes"), " ")
			fmt.Fprintln(a.Stderr, "not applied; run again with --yes")
			return 0, writeJSON(a.Stdout, out)
		}
	}
	if err := doc.save(path); err != nil {
		return 0, err
	}
	out["status"] = "removed"
	fmt.Fprintf(a.Stderr, "hooks uninstall: removed from %s\n", path)
	return 0, writeJSON(a.Stdout, out)
}

// ---- suga (read-only) ------------------------------------------------------

type sugaState struct {
	path   string
	exists bool
	set    bool
	value  string   // display form of the configured command
	tokens []string // the command as an argument list
}

func (s sugaState) ours() bool {
	return s.set && strings.Join(s.tokens, " ") == hookCommand("suga")
}

func (a *App) sugaConfigPath() string {
	if p := a.Getenv("SUGA_CONFIG"); p != "" {
		return p
	}
	// suga reads config.yaml from SUGA_HOME, which defaults to ~/.suga.
	if p := a.Getenv("SUGA_HOME"); p != "" {
		return filepath.Join(p, "config.yaml")
	}
	if home, err := a.UserHome(); err == nil {
		return filepath.Join(home, ".suga", "config.yaml")
	}
	return ""
}

func (a *App) readSuga() sugaState {
	st := sugaState{path: a.sugaConfigPath()}
	if st.path == "" {
		return st
	}
	data, err := os.ReadFile(st.path)
	if err != nil {
		return st
	}
	st.exists = true
	st.set, st.value, st.tokens = parseSugaHooksCommand(string(data))
	return st
}

// parseSugaHooksCommand is a minimal line-based reader for `hooks.command`
// (no YAML parser is available): a top-level `hooks:` block with a `command:`
// key holding a flow list, a scalar, or a block list.
func parseSugaHooksCommand(text string) (set bool, value string, tokens []string) {
	lines := strings.Split(strings.ReplaceAll(text, "\r\n", "\n"), "\n")
	indentOf := func(s string) int { return len(s) - len(strings.TrimLeft(s, " \t")) }
	inHooks := false
	for i := 0; i < len(lines); i++ {
		line := lines[i]
		trim := strings.TrimSpace(line)
		if trim == "" || strings.HasPrefix(trim, "#") {
			continue
		}
		if indentOf(line) == 0 {
			inHooks = trim == "hooks:"
			continue
		}
		if !inHooks || !strings.HasPrefix(trim, "command:") {
			continue
		}
		val := strings.TrimSpace(strings.TrimPrefix(trim, "command:"))
		if j := strings.Index(val, " #"); j >= 0 {
			val = strings.TrimSpace(val[:j])
		}
		if val == "" {
			var items []string
			for _, next := range lines[i+1:] {
				nt := strings.TrimSpace(next)
				if !strings.HasPrefix(nt, "- ") && nt != "-" {
					break
				}
				items = append(items, unquoteYAML(strings.TrimSpace(strings.TrimPrefix(nt, "-"))))
			}
			if len(items) == 0 {
				return false, "", nil
			}
			return true, "[" + strings.Join(items, ", ") + "]", items
		}
		if strings.HasPrefix(val, "[") && strings.HasSuffix(val, "]") {
			for _, p := range strings.Split(val[1:len(val)-1], ",") {
				if p = strings.TrimSpace(p); p != "" {
					tokens = append(tokens, unquoteYAML(p))
				}
			}
			return true, val, tokens
		}
		return true, val, strings.Fields(unquoteYAML(val))
	}
	return false, "", nil
}

func unquoteYAML(s string) string {
	if len(s) >= 2 && (s[0] == '"' && s[len(s)-1] == '"' || s[0] == '\'' && s[len(s)-1] == '\'') {
		return s[1 : len(s)-1]
	}
	return s
}

func (a *App) sugaReport(action string, out map[string]any) (int, error) {
	st := a.readSuga()
	out["config"] = st.path
	switch {
	case action == "uninstall":
		switch {
		case st.ours():
			out["status"] = "installed"
			out["commands"] = []string{sugaUnsetCommand}
			out["note"] = sugaNote
			fmt.Fprintf(a.Stderr, "suga: hooks.command is ours in %s\n  %s\n  note: %s\n", st.path, sugaUnsetCommand, sugaNote)
		case st.set:
			out["status"] = "conflict"
			out["existing"] = st.value
			fmt.Fprintf(a.Stderr, "suga: hooks.command is set to %s, not ours; nothing to unset\n", st.value)
		default:
			out["status"] = "not installed"
			fmt.Fprintln(a.Stderr, "suga: hooks.command is not set; nothing to unset")
		}
	case st.ours():
		out["status"] = "installed"
		fmt.Fprintf(a.Stderr, "suga: installed (hooks.command in %s)\n", st.path)
	case st.set:
		out["status"] = "conflict"
		out["existing"] = st.value
		fmt.Fprintf(a.Stderr, "suga: WARNING hooks.command is already set to %s in %s\n", st.value, st.path)
		fmt.Fprintln(a.Stderr, "  suga supports a single hooks.command today; multi-command support is tracked on the suga side; no overwrite command is given")
	default:
		out["status"] = "not installed"
		out["commands"] = []string{sugaSetCommand, sugaSetTimeout}
		out["note"] = sugaNote
		fmt.Fprintf(a.Stderr, "suga: hooks.command is not set; nothing was written. Run:\n  %s\n  %s\n  note: %s\n", sugaSetCommand, sugaSetTimeout, sugaNote)
	}
	return 0, writeJSON(a.Stdout, out)
}

// ---- check -----------------------------------------------------------------

func (a *App) hooksCheck(agent, ws string) (int, error) {
	report := checkReport{Status: checkOK, Items: []checkItem{}}
	agents := hookAgents
	if agent != "" {
		agents = []string{agent}
	}
	missingStatus := checkWarn
	if agent != "" {
		missingStatus = checkFail
	}
	for _, ag := range agents {
		name := "hook " + ag
		switch ag {
		case "claude", "codex":
			path := hookFile(ag, ws, true)
			if ag == "claude" {
				path = hookFile(ag, ws, false)
			}
			doc, err := readHookDoc(path)
			switch {
			case err != nil:
				report.add(name, checkFail, err.Error(), "fix or remove "+path)
			case doc.has(hookCommand(ag)):
				report.add(name, checkOK, "installed in "+path, "")
			case ag == "codex":
				report.add(name, checkOK, "plugin-provided; hook trust must be confirmed in Codex (project file "+path+" has no entry)", "")
			default:
				report.add(name, missingStatus, "not installed ("+path+")", "idevstd hooks install --agent claude --workspace "+shellQuote(ws))
			}
		case "suga":
			st := a.readSuga()
			switch {
			case st.ours():
				report.add(name, checkOK, "installed (hooks.command in "+st.path+")", "")
			case st.set:
				report.add(name, checkWarn, "hooks.command is set to "+st.value+" (conflict; single command supported)", "")
			default:
				report.add(name, missingStatus, "not installed", "idevstd hooks install --agent suga")
			}
		}
	}
	for _, rel := range []string{supmodeStateRel, supmodeCooldownRel} {
		report.add("path "+filepath.Base(rel), checkOK, filepath.Join(ws, filepath.FromSlash(rel)), "")
	}
	if ok, why := dirWritable(filepath.Join(ws, filepath.FromSlash(supmodeDirRel))); ok {
		report.add("supmode dir", checkOK, "writable: "+filepath.Join(ws, filepath.FromSlash(supmodeDirRel)), "")
	} else {
		report.add("supmode dir", checkWarn, "not writable: "+why, "")
	}
	if tracked := a.trackedSupmodeFiles(ws); len(tracked) > 0 {
		report.add("supmode tracked", checkWarn, "tracked by git: "+strings.Join(tracked, ", "),
			"git rm --cached "+strings.Join(tracked, " ")+" (and ignore "+supmodeDirRel+"/ yourself; .gitignore is not edited)")
	}
	a.printCheck(report)
	if err := writeJSON(a.Stdout, report); err != nil {
		return 0, err
	}
	if report.Status == checkFail {
		return route.ExitError, nil
	}
	return 0, nil
}

// dirWritable checks the directory, or its nearest existing parent when the
// directory has not been created yet (the hook creates it on first write).
func dirWritable(dir string) (bool, string) {
	probe := dir
	for {
		info, err := os.Stat(probe)
		if err == nil {
			if !info.IsDir() {
				return false, probe + " is not a directory"
			}
			break
		}
		parent := filepath.Dir(probe)
		if parent == probe {
			return false, "no existing parent"
		}
		probe = parent
	}
	f, err := os.CreateTemp(probe, ".idevstd-probe-*")
	if err != nil {
		return false, err.Error()
	}
	name := f.Name()
	f.Close()
	os.Remove(name)
	return true, ""
}

func (a *App) trackedSupmodeFiles(ws string) []string {
	if a.Run == nil {
		return nil
	}
	res, err := a.Run("git", []string{"-C", ws, "ls-files", "--", supmodeDirRel}, nil)
	if err != nil {
		return nil
	}
	var files []string
	for _, l := range strings.Split(string(res.Stdout), "\n") {
		if l = strings.TrimSpace(l); l != "" {
			files = append(files, l)
		}
	}
	return files
}

// ---- JSON settings merge ---------------------------------------------------

// orderedObj keeps the key order of a JSON object while leaving values raw.
type orderedObj struct {
	keys []string
	vals map[string]json.RawMessage
}

func parseOrdered(data []byte) (*orderedObj, error) {
	var probe map[string]json.RawMessage
	if err := json.Unmarshal(data, &probe); err != nil {
		return nil, err
	}
	o := &orderedObj{vals: probe}
	dec := json.NewDecoder(bytes.NewReader(data))
	if _, err := dec.Token(); err != nil {
		return nil, err
	}
	for dec.More() {
		t, err := dec.Token()
		if err != nil {
			return nil, err
		}
		key := t.(string)
		var skip json.RawMessage
		if err := dec.Decode(&skip); err != nil {
			return nil, err
		}
		if !containsStr(o.keys, key) {
			o.keys = append(o.keys, key)
		}
	}
	return o, nil
}

func (o *orderedObj) set(key string, v json.RawMessage) {
	if _, ok := o.vals[key]; !ok {
		o.keys = append(o.keys, key)
	}
	o.vals[key] = v
}

func (o *orderedObj) del(key string) {
	delete(o.vals, key)
	for i, k := range o.keys {
		if k == key {
			o.keys = append(o.keys[:i], o.keys[i+1:]...)
			break
		}
	}
}

func (o *orderedObj) marshal() []byte {
	var b bytes.Buffer
	b.WriteByte('{')
	for i, k := range o.keys {
		if i > 0 {
			b.WriteByte(',')
		}
		kb, _ := json.Marshal(k)
		b.Write(kb)
		b.WriteByte(':')
		b.Write(o.vals[k])
	}
	b.WriteByte('}')
	return b.Bytes()
}

// hookDoc is a settings.json / hooks.json document: only hooks.Stop is edited.
type hookDoc struct {
	root  *orderedObj
	hooks *orderedObj
	stop  []json.RawMessage
}

func readHookDoc(path string) (*hookDoc, error) {
	bad := func(msg string) error {
		return &route.Error{Code: hooksErrCode, Message: fmt.Sprintf("%s: %s; fix the file by hand, idevstd never overwrites it", path, msg)}
	}
	data, err := os.ReadFile(path)
	d := &hookDoc{}
	if err != nil {
		if os.IsNotExist(err) {
			d.root = &orderedObj{vals: map[string]json.RawMessage{}}
			d.hooks = &orderedObj{vals: map[string]json.RawMessage{}}
			return d, nil
		}
		return nil, bad(err.Error())
	}
	if len(bytes.TrimSpace(data)) == 0 {
		d.root = &orderedObj{vals: map[string]json.RawMessage{}}
		d.hooks = &orderedObj{vals: map[string]json.RawMessage{}}
		return d, nil
	}
	if d.root, err = parseOrdered(data); err != nil {
		return nil, bad("not a valid JSON object (" + err.Error() + ")")
	}
	d.hooks = &orderedObj{vals: map[string]json.RawMessage{}}
	if raw, ok := d.root.vals["hooks"]; ok {
		if d.hooks, err = parseOrdered(raw); err != nil {
			return nil, bad(`"hooks" is not an object`)
		}
	}
	if raw, ok := d.hooks.vals["Stop"]; ok {
		if err := json.Unmarshal(raw, &d.stop); err != nil {
			return nil, bad(`"hooks.Stop" is not an array`)
		}
	}
	return d, nil
}

type stopEntry struct {
	Hooks []map[string]any `json:"hooks"`
}

func entryHas(raw json.RawMessage, command string) bool {
	var e stopEntry
	if json.Unmarshal(raw, &e) != nil {
		return false
	}
	for _, h := range e.Hooks {
		if c, _ := h["command"].(string); c == command {
			return true
		}
	}
	return false
}

func (d *hookDoc) has(command string) bool {
	for _, raw := range d.stop {
		if entryHas(raw, command) {
			return true
		}
	}
	return false
}

// add appends our entry unless it exists; it reports whether it changed.
func (d *hookDoc) add(command string) bool {
	if d.has(command) {
		return false
	}
	entry, _ := json.Marshal(map[string]any{"hooks": []map[string]any{{"type": "command", "command": command}}})
	d.stop = append(d.stop, entry)
	return true
}

// remove drops our command from every Stop entry (dropping entries that
// become empty); it reports whether anything changed.
func (d *hookDoc) remove(command string) bool {
	if !d.has(command) {
		return false
	}
	var kept []json.RawMessage
	for _, raw := range d.stop {
		if !entryHas(raw, command) {
			kept = append(kept, raw)
			continue
		}
		e, err := parseOrdered(raw)
		if err != nil {
			kept = append(kept, raw)
			continue
		}
		var hs []json.RawMessage
		_ = json.Unmarshal(e.vals["hooks"], &hs)
		var left []json.RawMessage
		for _, h := range hs {
			var m map[string]any
			if json.Unmarshal(h, &m) == nil {
				if c, _ := m["command"].(string); c == command {
					continue
				}
			}
			left = append(left, h)
		}
		if len(left) == 0 {
			continue
		}
		nb, _ := json.Marshal(left)
		e.set("hooks", nb)
		kept = append(kept, e.marshal())
	}
	d.stop = kept
	return true
}

func (d *hookDoc) save(path string) error {
	if len(d.stop) == 0 {
		d.hooks.del("Stop")
	} else {
		b, _ := json.Marshal(d.stop)
		d.hooks.set("Stop", b)
	}
	if len(d.hooks.keys) == 0 {
		d.root.del("hooks")
	} else {
		d.root.set("hooks", d.hooks.marshal())
	}
	var out bytes.Buffer
	if err := json.Indent(&out, d.root.marshal(), "", "  "); err != nil {
		return err
	}
	out.WriteByte('\n')
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		return err
	}
	tmp, err := os.CreateTemp(filepath.Dir(path), ".hooks-*.tmp")
	if err != nil {
		return err
	}
	name := tmp.Name()
	if _, err := tmp.Write(out.Bytes()); err != nil {
		tmp.Close()
		os.Remove(name)
		return err
	}
	if err := tmp.Close(); err != nil {
		os.Remove(name)
		return err
	}
	if err := os.Rename(name, path); err != nil {
		os.Remove(name)
		return err
	}
	return nil
}
