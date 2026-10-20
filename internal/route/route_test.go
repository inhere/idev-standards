package route

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"regexp"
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

func TestReleasesRoot(t *testing.T) {
	if _, _, err := ReleasesRoot("", env(nil), nil, ""); codeOf(t, err) != CodeReleasesRootMissing {
		t.Fatal("no source and no global dir must be IDEV_STD_RELEASES_ROOT_MISSING")
	}
	if _, _, err := ReleasesRoot("relative/dir", env(nil), nil, ""); codeOf(t, err) != CodeReleasesRootMissing {
		t.Fatal("relative root must be rejected")
	}
	root := t.TempDir()
	got, source, err := ReleasesRoot("", env(map[string]string{ReleasesRootEnv: root}), nil, "")
	if err != nil || got != filepath.Clean(root) || source != "env" {
		t.Fatalf("env root: %v %q %s", err, got, source)
	}
	other := t.TempDir()
	if got, source, _ := ReleasesRoot(other, env(map[string]string{ReleasesRootEnv: root}), nil, ""); got != filepath.Clean(other) || source != "flag" {
		t.Fatal("explicit root must win over the environment")
	}
	fromConfig := t.TempDir()
	if got, source, _ := ReleasesRoot("", env(nil), map[string]string{"releases_root": fromConfig}, ""); got != filepath.Clean(fromConfig) || source != "config" {
		t.Fatal("config must supply the root when flag and env are absent")
	}
	if got, source, _ := ReleasesRoot("", env(map[string]string{ReleasesRootEnv: root}), map[string]string{"releases_root": fromConfig}, ""); got != filepath.Clean(root) || source != "env" {
		t.Fatal("environment must win over the config file")
	}
	global := t.TempDir()
	if got, source, _ := ReleasesRoot("", env(nil), map[string]string{"releases_root": fromConfig}, global); got != filepath.Clean(fromConfig) || source != "config" {
		t.Fatal("config must win over the global-directory default")
	}
	if got, source, err := ReleasesRoot("", env(nil), nil, global); err != nil || got != filepath.Join(global, DefaultReleasesDir) || source != "default" {
		t.Fatalf("global-directory default: %v %q %s", err, got, source)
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
	os.WriteFile(manifest, []byte(`{"standards_release":"0.19.0"}`), 0o644)
	got, err := FindManifest(deep)
	if err != nil || got != manifest {
		t.Fatalf("walk-up: %v %q", err, got)
	}
}

func TestReadPin(t *testing.T) {
	dir := t.TempDir()
	write := func(body string) string {
		p := filepath.Join(dir, ManifestName)
		os.WriteFile(p, []byte(body), 0o644)
		return p
	}
	cases := map[string]string{
		`not json`:                        "invalid json",
		`{"standards_release":"v0.19.0"}`: "v-prefixed",
		`{"standards_release":"0.19"}`:    "two components",
		`{"profiles":[]}`:                 "missing pin",
	}
	for body, name := range cases {
		if _, err := ReadPin(write(body)); codeOf(t, err) != CodeManifestNotFound {
			t.Fatalf("%s must be WORKSPACE_MANIFEST_NOT_FOUND", name)
		}
	}
	if pin, err := ReadPin(write(`{"standards_release":"0.19.0","x":1}`)); err != nil || pin != "0.19.0" {
		t.Fatalf("valid pin: %v %q", err, pin)
	}
	if _, err := ReadPin(filepath.Join(dir, "missing.json")); codeOf(t, err) != CodeManifestNotFound {
		t.Fatal("unreadable manifest must be WORKSPACE_MANIFEST_NOT_FOUND")
	}
}

func TestReleaseDir(t *testing.T) {
	root := t.TempDir()
	if _, err := ReleaseDir(root, "0.19.0"); codeOf(t, err) != CodeReleaseDirMissing {
		t.Fatal("absent release dir must be RELEASE_DIR_MISSING")
	}
	if _, err := ReleaseDir(root, "../etc"); codeOf(t, err) != CodeReleaseDirMissing {
		t.Fatal("non-semver release must be RELEASE_DIR_MISSING")
	}
	os.MkdirAll(filepath.Join(root, "0.19.0"), 0o755)
	if dir, err := ReleaseDir(root, "0.19.0"); err != nil || dir != filepath.Join(root, "0.19.0") {
		t.Fatalf("existing release: %v %q", err, dir)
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
		"releases_root": "/r", CoreSourceKey: "https://example.invalid/core.git",
		PackSourceKey("company"): "git@example.invalid:g/rules.git",
	}
	if err := SaveConfig(path, want); err != nil {
		t.Fatal(err)
	}
	raw, _ := os.ReadFile(path)
	var doc map[string]any
	if err := json.Unmarshal(raw, &doc); err != nil || doc["packs"] == nil || doc["core"] == nil {
		t.Fatalf("config must be nested JSON: %v %s", err, raw)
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
	if names := PackNames(values); len(names) != 1 || names[0] != "company" {
		t.Fatalf("pack names: %v", names)
	}
	for name, body := range map[string]string{
		"unknown key":      `{"bogus": "x"}`,
		"not json":         `not json`,
		"non-string value": `{"python": 3}`,
		"unknown core key": `{"core": {"url": "x"}}`,
		"unknown pack key": `{"packs": {"company": {"url": "x"}}}`,
		"bad pack name":    `{"packs": {"Company": {"source": "x"}}}`,
	} {
		os.WriteFile(path, []byte(body), 0o644)
		if _, err := LoadConfig(path); codeOf(t, err) != CodeConfigInvalid {
			t.Fatalf("%s must be IDEV_STD_CONFIG_INVALID", name)
		}
	}
	if err := ValidateConfigValue("releases_root", "relative"); codeOf(t, err) != CodeConfigInvalid {
		t.Fatal("relative releases_root must be rejected")
	}
	if err := ValidateConfigValue("nope", "/x"); codeOf(t, err) != CodeConfigInvalid {
		t.Fatal("unknown key must be rejected")
	}
	if err := ValidateConfigValue(PackSourceKey("company"), "git@x:y.git"); err != nil {
		t.Fatalf("pack source key must be accepted: %v", err)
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
	os.MkdirAll(filepath.Dir(loc.Path), 0o755)
	os.WriteFile(loc.Path, []byte(`{"python": "/p"}`), 0o644)
	if loc, _ = LocateConfig(env(nil), hook); loc.ReadFrom != loc.Path {
		t.Fatalf("new file must win once it exists: %+v", loc)
	}
}

func TestContains(t *testing.T) {
	base := filepath.Join("/", "root", "0.19.0", "plugins", "p")
	if !Contains(base, filepath.Join(base, "scripts", "x.py")) || !Contains(base, base) {
		t.Fatal("inside paths must be contained")
	}
	if Contains(base, filepath.Join("/", "root", "0.18.0", "plugins", "p", "x.py")) || Contains(base, "") ||
		Contains(base, filepath.Join(base, "..", "p2", "x.py")) || Contains(base, base+"-other") {
		t.Fatal("outside paths must be rejected")
	}
}

func TestLocate(t *testing.T) {
	root := filepath.Join(t.TempDir(), "0.19.0", PluginRootRel)
	resolver := ResolverPath(root)
	runner := func(res CommandResult, err error) CommandRunner {
		return func(name string, args []string, extraEnv []string) (CommandResult, error) { return res, err }
	}
	python := []string{"python3"}
	if _, err := Locate(runner(CommandResult{}, errors.New("enoent")), python, root, nil, nil); codeOf(t, err) != CodeLocatorDispatchFailed {
		t.Fatal("unstartable Locator must be LOCATOR_DISPATCH_FAILED")
	}
	out, err := Locate(runner(CommandResult{Stdout: []byte(`{"status":"ERROR"}`), Stderr: []byte("bad"), Exit: 4}, nil), python, root, nil, nil)
	if err != nil || !out.Passthru || out.Result.Exit != 4 {
		t.Fatalf("Locator refusal must pass through: %v %+v", err, out)
	}
	if _, err := Locate(runner(CommandResult{Stdout: []byte("not json")}, nil), python, root, nil, nil); codeOf(t, err) != CodeLocatorDispatchFailed {
		t.Fatal("non-JSON select output must be LOCATOR_DISPATCH_FAILED")
	}
	out, _ = Locate(runner(CommandResult{Stdout: []byte(`{"status":"UNBOUND","resolver_path":` + jsonString(resolver) + `}`)}, nil), python, root, nil, nil)
	if !out.Passthru {
		t.Fatal("exit 0 without SELECTED must pass through")
	}
	foreign := `{"status":"SELECTED","plugin_root":"/elsewhere/p","resolver_path":"/elsewhere/p/s.py"}`
	if _, err := Locate(runner(CommandResult{Stdout: []byte(foreign)}, nil), python, root, nil, nil); codeOf(t, err) != CodeLocatorDispatchFailed {
		t.Fatal("resolver outside the routed root must be LOCATOR_DISPATCH_FAILED")
	}
	ok := `{"status":"SELECTED","plugin_root":` + jsonString(root) + `,"resolver_path":` + jsonString(resolver) + `,"standards_release":"0.19.0"}`
	var gotArgs []string
	var gotEnv []string
	run := func(name string, args []string, extraEnv []string) (CommandResult, error) {
		gotArgs = append([]string{name}, args...)
		gotEnv = extraEnv
		return CommandResult{Stdout: []byte(ok)}, nil
	}
	out, err = Locate(run, []string{"py", "-3"}, root, []string{"--workspace", "/ws"}, []string{"K=V"})
	if len(gotEnv) != 1 || gotEnv[0] != "K=V" {
		t.Fatalf("extra env must reach the runner: %v", gotEnv)
	}
	if err != nil || out.Passthru || out.Selection.ResolverPath != resolver {
		t.Fatalf("valid selection: %v %+v", err, out)
	}
	want := []string{"py", "-3", LocatorPath(root), "select", "--workspace", "/ws"}
	if len(gotArgs) != len(want) {
		t.Fatalf("args %v want %v", gotArgs, want)
	}
	for i := range want {
		if gotArgs[i] != want[i] {
			t.Fatalf("args %v want %v", gotArgs, want)
		}
	}
}

// jsonString quotes a path for hand-built JSON; Windows paths contain
// backslashes that must be escaped.
func jsonString(s string) string {
	b, _ := json.Marshal(s)
	return string(b)
}

// TestReleasesRootCasesTable runs the fallback table shared with the Python
// locator (test_runtime_locator.py), so both chains stay identical.
func TestReleasesRootCasesTable(t *testing.T) {
	raw, err := os.ReadFile(filepath.Join("..", "..", "plugins", "inhere-dev-standards", "scripts", "tests", "fixtures", "releases-root-cases.json"))
	if err != nil {
		t.Fatal(err)
	}
	var table struct {
		Cases []struct {
			Name   string            `json:"name"`
			Dirs   []string          `json:"dirs"`
			Files  map[string]any    `json:"files"`
			Env    map[string]string `json:"env"`
			Flag   string            `json:"flag"`
			Expect struct {
				Root   string `json:"root"`
				Source string `json:"source"`
				Error  bool   `json:"error"`
			} `json:"expect"`
		} `json:"cases"`
	}
	if err := json.Unmarshal(raw, &table); err != nil {
		t.Fatal(err)
	}
	for _, c := range table.Cases {
		t.Run(c.Name, func(t *testing.T) {
			tmp := t.TempDir()
			sub := func(s string) string { return strings.ReplaceAll(s, "{tmp}", filepath.ToSlash(tmp)) }
			for _, d := range c.Dirs {
				os.MkdirAll(filepath.Join(tmp, filepath.FromSlash(d)), 0o755)
			}
			for rel, body := range c.Files {
				data, _ := json.Marshal(body)
				path := filepath.Join(tmp, filepath.FromSlash(rel))
				os.MkdirAll(filepath.Dir(path), 0o755)
				os.WriteFile(path, []byte(sub(string(data))), 0o644)
			}
			vars := map[string]string{}
			for k, v := range c.Env {
				vars[k] = sub(v)
			}
			home := filepath.Join(tmp, "home")
			hook := func() (string, error) { return home, nil }
			loc, err := LocateConfig(env(vars), hook)
			var values map[string]string
			if err == nil {
				values, err = LoadConfig(loc.ReadFrom)
			}
			var root, source string
			if err == nil {
				globalDir, _ := Home(env(vars), hook)
				root, source, err = ReleasesRoot(sub(c.Flag), env(vars), values, globalDir)
			}
			if c.Expect.Error {
				if err == nil {
					t.Fatalf("expected an error, got %s (%s)", root, source)
				}
				return
			}
			if err != nil {
				t.Fatal(err)
			}
			if want := filepath.Clean(filepath.FromSlash(sub(c.Expect.Root))); root != want || source != c.Expect.Source {
				t.Fatalf("got %s (%s), want %s (%s)", root, source, want, c.Expect.Source)
			}
		})
	}
}

func TestCompareAndSortSemverAreNumeric(t *testing.T) {
	if CompareSemver("1.10.0", "1.9.0") != 1 || CompareSemver("1.0.0", "1.0.0") != 0 || CompareSemver("0.9.9", "1.0.0") != -1 {
		t.Fatal("versions must compare numerically, not lexically")
	}
	versions := []string{"1.0.0", "1.10.0", "1.9.0", "2.0.0"}
	SortSemverDesc(versions)
	if strings.Join(versions, ",") != "2.0.0,1.10.0,1.9.0,1.0.0" {
		t.Fatalf("sorted %v", versions)
	}
}

// Every Go-owned error code is documented in the install runbook.
func TestEveryErrorCodeIsDocumentedInTheRunbook(t *testing.T) {
	source, err := os.ReadFile("errors.go")
	if err != nil {
		t.Fatal(err)
	}
	doc, err := os.ReadFile(filepath.Join("..", "..", "docs", "runbook", "install.md"))
	if err != nil {
		t.Fatal(err)
	}
	codes := regexp.MustCompile(`Code = "([A-Z_]+)"`).FindAllStringSubmatch(string(source), -1)
	if len(codes) != 21 {
		t.Fatalf("the runbook says 21 codes, errors.go defines %d: update docs/runbook/install.md", len(codes))
	}
	for _, m := range codes {
		if !strings.Contains(string(doc), "| `"+m[1]+"` |") {
			t.Errorf("%s is missing from the error table in docs/runbook/install.md", m[1])
		}
	}
}
