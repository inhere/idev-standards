package route

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func env(m map[string]string) func(string) string {
	return func(k string) string { return m[k] }
}

func codeOf(t *testing.T, err error) Code {
	t.Helper()
	var re *Error
	if !errors.As(err, &re) {
		t.Fatalf("expected *route.Error, got %v", err)
	}
	return re.Code
}

func TestRuntimeRoot(t *testing.T) {
	if _, _, err := RuntimeRoot("", env(nil), nil, ""); codeOf(t, err) != CodeRuntimeMissing {
		t.Fatal("no source and no global dir must be IDEV_STD_RUNTIME_MISSING")
	}
	if _, _, err := RuntimeRoot("relative/dir", env(nil), nil, ""); codeOf(t, err) != CodeConfigInvalid {
		t.Fatal("relative runtime root must be rejected")
	}
	if _, _, err := RuntimeRoot("", env(map[string]string{RuntimeRootEnv: "relative"}), nil, ""); codeOf(t, err) != CodeConfigInvalid {
		t.Fatal("relative env runtime root must be rejected")
	}
	root := t.TempDir()
	got, source, err := RuntimeRoot("", env(map[string]string{RuntimeRootEnv: root}), nil, "")
	if err != nil || got != filepath.Clean(root) || source != "env" {
		t.Fatalf("env root: %v %q %s", err, got, source)
	}
	other := t.TempDir()
	if got, source, _ := RuntimeRoot(other, env(map[string]string{RuntimeRootEnv: root}), nil, ""); got != filepath.Clean(other) || source != "flag" {
		t.Fatal("explicit root must win over the environment")
	}
	fromConfig := t.TempDir()
	if got, source, _ := RuntimeRoot("", env(nil), map[string]string{"runtime_root": fromConfig}, ""); got != filepath.Clean(fromConfig) || source != "config" {
		t.Fatal("config must supply the root when flag and env are absent")
	}
	if _, _, err := RuntimeRoot("", env(nil), map[string]string{"runtime_root": "relative"}, ""); codeOf(t, err) != CodeConfigInvalid {
		t.Fatal("relative config runtime_root must be rejected")
	}
	if got, source, _ := RuntimeRoot("", env(map[string]string{RuntimeRootEnv: root}), map[string]string{"runtime_root": fromConfig}, ""); got != filepath.Clean(root) || source != "env" {
		t.Fatal("environment must win over the config file")
	}
	global := t.TempDir()
	if got, source, _ := RuntimeRoot("", env(nil), map[string]string{"runtime_root": fromConfig}, global); got != filepath.Clean(fromConfig) || source != "config" {
		t.Fatal("config must win over the global-directory default")
	}
	if got, source, err := RuntimeRoot("", env(nil), nil, global); err != nil || got != filepath.Join(global, DefaultRuntimeDir) || source != "default" {
		t.Fatalf("global-directory default: %v %q %s", err, got, source)
	}
}

func TestPacksRoot(t *testing.T) {
	global := t.TempDir()
	got, source, err := PacksRoot(env(nil), global)
	if err != nil || got != filepath.Join(global, DefaultPacksDir) || source != "default" {
		t.Fatalf("global-directory default: %v %q %s", err, got, source)
	}
	if _, _, err := PacksRoot(env(nil), ""); codeOf(t, err) != CodeConfigInvalid {
		t.Fatal("no env and no global dir must be IDEV_STD_CONFIG_INVALID")
	}
	explicit := t.TempDir()
	got, source, err = PacksRoot(env(map[string]string{PacksRootEnv: explicit}), global)
	if err != nil || got != filepath.Clean(explicit) || source != "env" {
		t.Fatalf("env packs root must win: %v %q %s", err, got, source)
	}
	if _, _, err := PacksRoot(env(map[string]string{PacksRootEnv: "relative"}), global); codeOf(t, err) != CodeConfigInvalid {
		t.Fatal("relative packs root must be rejected")
	}
}

func TestHome(t *testing.T) {
	home := t.TempDir()
	hook := func() (string, error) { return home, nil }
	if got, err := Home(env(nil), hook); err != nil || got != filepath.Join(home, HomeDirName) {
		t.Fatalf("default home: %v %q", err, got)
	}
	explicit := t.TempDir()
	if got, err := Home(env(map[string]string{HomeEnv: explicit}), hook); err != nil || got != filepath.Clean(explicit) {
		t.Fatalf("IDEV_STD_HOME: %v %q", err, got)
	}
	if _, err := Home(env(map[string]string{HomeEnv: "relative"}), hook); codeOf(t, err) != CodeConfigInvalid {
		t.Fatal("relative IDEV_STD_HOME must be rejected")
	}
}

func TestFindManifestWalksUp(t *testing.T) {
	ws := t.TempDir()
	deep := filepath.Join(ws, "a", "b")
	if err := os.MkdirAll(deep, 0o755); err != nil {
		t.Fatal(err)
	}
	if _, err := FindManifest(deep); codeOf(t, err) != CodeManifestNotFound {
		t.Fatal("absent manifest must be WORKSPACE_MANIFEST_NOT_FOUND")
	}
	manifest := filepath.Join(ws, ManifestName)
	os.WriteFile(manifest, []byte(`{"profiles":["go-tools"],"rule_pack":"inhere"}`), 0o644)
	got, err := FindManifest(deep)
	if err != nil || got != manifest {
		t.Fatalf("walk-up: %v %q", err, got)
	}
}

func TestFindPythonOrder(t *testing.T) {
	available := func(names ...string) func(string) (string, error) {
		set := map[string]bool{}
		for _, n := range names {
			set[n] = true
		}
		return func(n string) (string, error) {
			if set[n] {
				return "/bin/" + n, nil
			}
			return "", errors.New("not found")
		}
	}
	if got, _ := FindPython(env(nil), available("python3", "python"), "linux", nil); got[0] != "python3" {
		t.Fatalf("python3 must win: %v", got)
	}
	if got, _ := FindPython(env(nil), available("python"), "linux", nil); got[0] != "python" {
		t.Fatalf("python fallback: %v", got)
	}
	if got, _ := FindPython(env(nil), available("py"), "windows", nil); len(got) != 2 || got[0] != "py" || got[1] != "-3" {
		t.Fatalf("windows py launcher: %v", got)
	}
	if _, err := FindPython(env(nil), available("py"), "linux", nil); codeOf(t, err) != CodePythonNotFound {
		t.Fatal("py is windows-only")
	}
	if got, _ := FindPython(env(map[string]string{PythonEnv: "/opt/py/bin/python3.12"}), available("/opt/py/bin/python3.12", "python3"), "linux", nil); got[0] != "/opt/py/bin/python3.12" {
		t.Fatalf("explicit interpreter must win: %v", got)
	}
	if _, err := FindPython(env(map[string]string{PythonEnv: "ghost"}), available("python3"), "linux", nil); codeOf(t, err) != CodePythonNotFound {
		t.Fatal("explicit but missing interpreter must be PYTHON_NOT_FOUND, not a fallback")
	}
	if got, _ := FindPython(env(nil), available("/opt/cfg/python", "python3"), "linux", map[string]string{"python": "/opt/cfg/python"}); got[0] != "/opt/cfg/python" {
		t.Fatalf("config python must be used when the env is unset: %v", got)
	}
	if got, _ := FindPython(env(map[string]string{PythonEnv: "python3"}), available("/opt/cfg/python", "python3"), "linux", map[string]string{"python": "/opt/cfg/python"}); got[0] != "python3" {
		t.Fatalf("env python must win over config: %v", got)
	}
}

func TestConfigFile(t *testing.T) {
	home := t.TempDir()
	hook := func() (string, error) { return home, nil }
	loc, err := LocateConfig(env(nil), hook)
	if err != nil || loc.Path != filepath.Join(home, HomeDirName, ConfigFileName) || loc.ReadFrom != "" {
		t.Fatalf("config location: %v %+v", err, loc)
	}
	if loc.Legacy != filepath.Join(home, ".config", "idev-std", "config.json") {
		t.Fatalf("legacy location: %q", loc.Legacy)
	}
	if l, _ := LocateConfig(env(map[string]string{ConfigEnv: "/x/cfg.json"}), hook); l.Path != filepath.Clean("/x/cfg.json") || l.Legacy != "" {
		t.Fatal("IDEV_STD_CONFIG must override the config path and disable the legacy read")
	}
	path := loc.Path
	values, err := LoadConfig(loc.ReadFrom)
	if err != nil || len(values) != 0 {
		t.Fatalf("missing config must be empty: %v %v", err, values)
	}
	want := map[string]string{
		"runtime_root":           "/r",
		"python":                 "/opt/py/python3",
		CoreSourceKey:            "https://example.invalid/core.git",
		PackSourceKey("company"): "git@example.invalid:g/rules.git",
		SkillsTargetsKey:         "agents,claude,codex",
	}
	if err := SaveConfig(path, want); err != nil {
		t.Fatal(err)
	}
	raw, _ := os.ReadFile(path)
	var doc struct {
		Core   map[string]string `json:"core"`
		Packs  map[string]any    `json:"packs"`
		Skills struct {
			Targets []string `json:"targets"`
		} `json:"skills"`
		RuntimeRoot string `json:"runtime_root"`
	}
	if err := json.Unmarshal(raw, &doc); err != nil || doc.Packs == nil || doc.Core == nil || doc.RuntimeRoot != "/r" {
		t.Fatalf("config must be nested JSON: %v %s", err, raw)
	}
	if strings.Join(doc.Skills.Targets, ",") != "agents,claude,codex" {
		t.Fatalf("skills.targets must be a JSON array: %s", raw)
	}
	values, err = LoadConfig(path)
	if err != nil || len(values) != len(want) {
		t.Fatalf("round trip: %v %v", err, values)
	}
	for k, v := range want {
		if values[k] != v {
			t.Fatalf("round trip %s: %q", k, values[k])
		}
	}
	if targets := SkillTargets(values); strings.Join(targets, ",") != "agents,claude,codex" {
		t.Fatalf("skill targets: %v", targets)
	}
	if names := PackNames(values); len(names) != 1 || names[0] != "company" {
		t.Fatalf("pack names: %v", names)
	}
	// SaveConfig trims, drops empty entries and de-duplicates skills.targets.
	values[SkillsTargetsKey] = " agents , claude ,, agents "
	if err := SaveConfig(path, values); err != nil {
		t.Fatal(err)
	}
	if got := SkillTargets(values); strings.Join(got, ",") != "agents,claude" {
		t.Fatalf("normalized skill targets: %v", got)
	}
	values, err = LoadConfig(path)
	if err != nil || values[SkillsTargetsKey] != "agents,claude" {
		t.Fatalf("normalized round trip: %v %q", err, values[SkillsTargetsKey])
	}
	for name, body := range map[string]string{
		"unknown key":             `{"bogus": "x"}`,
		"not json":                `not json`,
		"non-string value":        `{"python": 3}`,
		"unknown core key":        `{"core": {"url": "x"}}`,
		"unknown pack key":        `{"packs": {"company": {"url": "x"}}}`,
		"bad pack name":           `{"packs": {"Company": {"source": "x"}}}`,
		"skills not an object":    `{"skills": []}`,
		"unknown skills key":      `{"skills": {"targets": ["agents"], "extra": []}}`,
		"skills targets not list": `{"skills": {"targets": "agents"}}`,
		"skills targets empty":    `{"skills": {"targets": []}}`,
		"skills targets blank":    `{"skills": {"targets": ["agents", " "]}}`,
		"skills non-string entry": `{"skills": {"targets": ["agents", 1]}}`,
	} {
		os.WriteFile(path, []byte(body), 0o644)
		if _, err := LoadConfig(path); codeOf(t, err) != CodeConfigInvalid {
			t.Fatalf("%s must be IDEV_STD_CONFIG_INVALID", name)
		}
	}
	if err := ValidateConfigValue("releases_root", "/r"); codeOf(t, err) != CodeConfigInvalid {
		t.Fatal("legacy releases_root must not be writable")
	}
	if err := ValidateConfigValue("default_release", "stable"); codeOf(t, err) != CodeConfigInvalid {
		t.Fatal("legacy default_release must not be writable")
	}
	if err := ValidateConfigValue("runtime_root", "relative"); codeOf(t, err) != CodeConfigInvalid {
		t.Fatal("relative runtime_root must be rejected")
	}
	if err := ValidateConfigValue("runtime_root", filepath.Join(t.TempDir(), "runtime")); err != nil {
		t.Fatalf("absolute runtime_root must be accepted: %v", err)
	}
	if err := ValidateConfigValue("python", ""); codeOf(t, err) != CodeConfigInvalid {
		t.Fatal("empty python must be rejected")
	}
	if err := ValidateConfigValue(SkillsTargetsKey, "agents,,claude"); codeOf(t, err) != CodeConfigInvalid {
		t.Fatal("skills.targets with an empty entry must be rejected")
	}
	if err := ValidateConfigValue(SkillsTargetsKey, " agents , claude "); err != nil {
		t.Fatalf("skills.targets list must be accepted: %v", err)
	}
	if err := ValidateConfigValue("nope", "/x"); codeOf(t, err) != CodeConfigInvalid {
		t.Fatal("unknown key must be rejected")
	}
	if err := ValidateConfigValue(PackSourceKey("company"), "git@x:y.git"); err != nil {
		t.Fatalf("pack source key must be accepted: %v", err)
	}
	if err := ValidateConfigValue(CoreSourceKey, "https://example.invalid/core.git"); err != nil {
		t.Fatalf("core.source key must be accepted: %v", err)
	}
}

func TestLegacyConfigKeysAreIgnoredOnLoadAndReported(t *testing.T) {
	dir := t.TempDir()
	path := filepath.Join(dir, ConfigFileName)
	if keys, err := LegacyConfigKeys(path); err != nil || len(keys) != 0 {
		t.Fatalf("missing config has no legacy keys: %v %v", err, keys)
	}
	body := `{"releases_root":"/legacy","default_release":"stable","runtime_root":"/runtime","python":"/p"}`
	if err := os.WriteFile(path, []byte(body), 0o644); err != nil {
		t.Fatal(err)
	}
	values, err := LoadConfig(path)
	if err != nil {
		t.Fatalf("legacy keys must be ignored on load: %v", err)
	}
	if len(values) != 2 || values["runtime_root"] != "/runtime" || values["python"] != "/p" {
		t.Fatalf("legacy keys must not enter the values map: %v", values)
	}
	for _, k := range []string{"releases_root", "default_release"} {
		if _, ok := values[k]; ok {
			t.Fatalf("legacy key %s leaked into values", k)
		}
	}
	keys, err := LegacyConfigKeys(path)
	if err != nil || strings.Join(keys, ",") != "default_release,releases_root" {
		t.Fatalf("legacy keys: %v %v", err, keys)
	}
	// A save drops the legacy keys from the file.
	if err := SaveConfig(path, values); err != nil {
		t.Fatal(err)
	}
	if keys, err := LegacyConfigKeys(path); err != nil || len(keys) != 0 {
		t.Fatalf("legacy keys must be gone after save: %v %v", err, keys)
	}
	// Legacy keys in the map are never written back.
	if err := SaveConfig(path, map[string]string{"releases_root": "/legacy"}); err != nil {
		t.Fatal(err)
	}
	if keys, err := LegacyConfigKeys(path); err != nil || len(keys) != 0 {
		t.Fatalf("SaveConfig must not write legacy keys: %v %v", err, keys)
	}
	os.WriteFile(path, []byte(`not json`), 0o644)
	if _, err := LegacyConfigKeys(path); codeOf(t, err) != CodeConfigInvalid {
		t.Fatal("malformed config must be IDEV_STD_CONFIG_INVALID")
	}
}

func TestLegacyConfigIsReadUntilTheNewFileExists(t *testing.T) {
	home := t.TempDir()
	hook := func() (string, error) { return home, nil }
	legacy := filepath.Join(home, ".config", "idev-std", "config.json")
	os.MkdirAll(filepath.Dir(legacy), 0o755)
	os.WriteFile(legacy, []byte(`{"releases_root": "/legacy"}`), 0o644)
	loc, _ := LocateConfig(env(nil), hook)
	if loc.ReadFrom != legacy {
		t.Fatalf("legacy file must be read while the new one is absent: %+v", loc)
	}
	if values, err := LoadConfig(loc.ReadFrom); err != nil || len(values) != 0 {
		t.Fatalf("legacy file must load without the removed key: %v %v", err, values)
	}
	os.MkdirAll(filepath.Dir(loc.Path), 0o755)
	os.WriteFile(loc.Path, []byte(`{"python": "/p"}`), 0o644)
	if loc, _ = LocateConfig(env(nil), hook); loc.ReadFrom != loc.Path {
		t.Fatalf("new file must win once it exists: %+v", loc)
	}
}

func TestContains(t *testing.T) {
	base := filepath.Join("/", "root", "runtime", "plugins", "p")
	if !Contains(base, filepath.Join(base, "scripts", "x.py")) || !Contains(base, base) {
		t.Fatal("inside paths must be contained")
	}
	if Contains(base, filepath.Join("/", "root", "other", "plugins", "p", "x.py")) || Contains(base, "") ||
		Contains(base, filepath.Join(base, "..", "p2", "x.py")) || Contains(base, base+"-other") {
		t.Fatal("outside paths must be rejected")
	}
}

func TestScriptPaths(t *testing.T) {
	pluginRoot := filepath.Join(t.TempDir(), "runtime", PluginRootRel)
	if got := ResolverPath(pluginRoot); got != filepath.Join(pluginRoot, LoaderScriptsRel, ResolverFile) {
		t.Fatalf("resolver path: %s", got)
	}
	if PluginRoot("/x/runtime") != filepath.Join("/x/runtime", PluginRootRel) {
		t.Fatalf("plugin root: %s", PluginRoot("/x/runtime"))
	}
	want := map[string]string{
		"validate_preflight": "skills/inhere-run-supmode/scripts/validate_preflight.py",
		"validate_handoff":   "skills/inhere-create-handoff/scripts/validate_handoff.py",
	}
	for name, rel := range want {
		if got := PluginScriptPath(pluginRoot, name); got != filepath.Join(pluginRoot, filepath.FromSlash(rel)) {
			t.Fatalf("script %s: %s want %s", name, got, rel)
		}
	}
	if _, ok := ScriptPaths["runtime_release_promotion"]; ok {
		t.Fatal("runtime_release_promotion must no longer be a whitelisted script")
	}
	if got := PluginScriptPath(pluginRoot, "custom"); got != filepath.Join(pluginRoot, PluginScriptsRel, "custom.py") {
		t.Fatalf("fallback script path: %s", got)
	}
}

func TestCompareAndSortSemverAreNumeric(t *testing.T) {
	if IsStrictSemver("v1.0.0") || IsStrictSemver("1.0") || IsStrictSemver("01.2.3") || !IsStrictSemver("1.10.0") {
		t.Fatal("strict semver acceptance is wrong")
	}
	if CompareSemver("1.10.0", "1.9.0") != 1 || CompareSemver("1.0.0", "1.0.0") != 0 || CompareSemver("0.9.9", "1.0.0") != -1 {
		t.Fatal("versions must compare numerically, not lexically")
	}
	versions := []string{"1.0.0", "1.10.0", "1.9.0", "2.0.0"}
	SortSemverDesc(versions)
	if strings.Join(versions, ",") != "2.0.0,1.10.0,1.9.0,1.0.0" {
		t.Fatalf("sorted %v", versions)
	}
}
