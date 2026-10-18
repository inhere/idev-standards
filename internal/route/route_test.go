package route

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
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
	if _, _, err := ReleasesRoot("", env(nil), nil); codeOf(t, err) != CodeReleasesRootMissing {
		t.Fatal("missing env must be IDEV_STD_RELEASES_ROOT_MISSING")
	}
	if _, _, err := ReleasesRoot("relative/dir", env(nil), nil); codeOf(t, err) != CodeReleasesRootMissing {
		t.Fatal("relative root must be rejected")
	}
	root := t.TempDir()
	got, source, err := ReleasesRoot("", env(map[string]string{ReleasesRootEnv: root}), nil)
	if err != nil || got != filepath.Clean(root) || source != "env" {
		t.Fatalf("env root: %v %q %s", err, got, source)
	}
	other := t.TempDir()
	if got, source, _ := ReleasesRoot(other, env(map[string]string{ReleasesRootEnv: root}), nil); got != filepath.Clean(other) || source != "flag" {
		t.Fatal("explicit root must win over the environment")
	}
	fromConfig := t.TempDir()
	if got, source, _ := ReleasesRoot("", env(nil), map[string]string{"releases_root": fromConfig}); got != filepath.Clean(fromConfig) || source != "config" {
		t.Fatal("config must supply the root when flag and env are absent")
	}
	if got, source, _ := ReleasesRoot("", env(map[string]string{ReleasesRootEnv: root}), map[string]string{"releases_root": fromConfig}); got != filepath.Clean(root) || source != "env" {
		t.Fatal("environment must win over the config file")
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
	path, err := ConfigPath(env(nil), func() (string, error) { return home, nil })
	if err != nil || path != filepath.Join(home, ".config", "idev-std", "config.json") {
		t.Fatalf("config path: %v %q", err, path)
	}
	if p, _ := ConfigPath(env(map[string]string{ConfigEnv: "/x/cfg.json"}), func() (string, error) { return home, nil }); p != filepath.Clean("/x/cfg.json") {
		t.Fatal("IDEV_STD_CONFIG must override the config path")
	}
	values, err := LoadConfig(path)
	if err != nil || len(values) != 0 {
		t.Fatalf("missing config must be empty: %v %v", err, values)
	}
	if err := SaveConfig(path, map[string]string{"releases_root": "/r"}); err != nil {
		t.Fatal(err)
	}
	values, err = LoadConfig(path)
	if err != nil || values["releases_root"] != "/r" {
		t.Fatalf("round trip: %v %v", err, values)
	}
	os.WriteFile(path, []byte(`{"bogus": "x"}`), 0o644)
	if _, err := LoadConfig(path); codeOf(t, err) != CodeReleasesRootMissing {
		t.Fatal("unknown keys must be rejected")
	}
	os.WriteFile(path, []byte(`not json`), 0o644)
	if _, err := LoadConfig(path); codeOf(t, err) != CodeReleasesRootMissing {
		t.Fatal("malformed config must be rejected, not ignored")
	}
	if err := ValidateConfigValue("releases_root", "relative"); codeOf(t, err) != CodeReleasesRootMissing {
		t.Fatal("relative releases_root must be rejected")
	}
	if err := ValidateConfigValue("nope", "/x"); codeOf(t, err) != CodeReleasesRootMissing {
		t.Fatal("unknown key must be rejected")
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
