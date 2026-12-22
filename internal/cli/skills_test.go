package cli

import (
	"bytes"
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"testing"

	"github.com/inhere/idev-standards/internal/route"
)

type skillsFixture struct {
	app         *App
	stdout      *bytes.Buffer
	stderr      *bytes.Buffer
	home        string
	globalDir   string
	runtimeRoot string
	pluginRoot  string
	configPath  string
}

func newSkillsFixture(t *testing.T) *skillsFixture {
	t.Helper()
	root := t.TempDir()
	home := filepath.Join(root, "home")
	globalDir := filepath.Join(home, route.HomeDirName)
	runtimeRoot := filepath.Join(globalDir, route.DefaultRuntimeDir)
	pluginRoot := route.PluginRoot(runtimeRoot)
	configPath := filepath.Join(globalDir, route.ConfigFileName)
	ws := filepath.Join(root, "ws")
	for _, dir := range []string{home, globalDir, pluginRoot, ws} {
		if err := os.MkdirAll(dir, 0o755); err != nil {
			t.Fatal(err)
		}
	}

	writeSkillFixtureRuntime(t, pluginRoot, "2.0.0")

	stdout := &bytes.Buffer{}
	stderr := &bytes.Buffer{}
	app := &App{
		Getenv: func(k string) string {
			switch k {
			case route.HomeEnv:
				return globalDir
			case route.RuntimeRootEnv:
				return runtimeRoot
			case route.ConfigEnv:
				return configPath
			default:
				return ""
			}
		},
		Getwd:    func() (string, error) { return ws, nil },
		GOOS:     runtime.GOOS,
		Stdout:   stdout,
		Stderr:   stderr,
		UserHome: func() (string, error) { return home, nil },
		Version:  "2.0.0",
		Commit:   "test",
	}
	return &skillsFixture{
		app:         app,
		stdout:      stdout,
		stderr:      stderr,
		home:        home,
		globalDir:   globalDir,
		runtimeRoot: runtimeRoot,
		pluginRoot:  pluginRoot,
		configPath:  configPath,
	}
}

func writeSkillFixtureRuntime(t *testing.T, pluginRoot, version string) {
	t.Helper()
	mustWrite := func(rel, content string) {
		p := filepath.Join(pluginRoot, filepath.FromSlash(rel))
		if err := os.MkdirAll(filepath.Dir(p), 0o755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(p, []byte(content), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	catalog := map[string]any{
		"plugin_version": version,
		"skills": map[string]string{
			"inhere-load-standards": "skills/inhere-load-standards",
			"inhere-doc-workflow":   "skills/inhere-doc-workflow",
			"inhere-run-supmode":    "skills/inhere-run-supmode",
			"inhere-create-handoff": "skills/inhere-create-handoff",
		},
	}
	raw, _ := json.MarshalIndent(catalog, "", "  ")
	mustWrite("standards-catalog.json", string(raw))

	for _, skill := range []string{
		"inhere-load-standards",
		"inhere-doc-workflow",
		"inhere-run-supmode",
		"inhere-create-handoff",
	} {
		base := "skills/" + skill
		mustWrite(base+"/SKILL.md", "---\nname: "+skill+"\n---\n# "+skill+"\n")
		mustWrite(base+"/references/guide.md", "guide for "+skill+"\n")
		mustWrite(base+"/references/__pycache__/guide.cpython-312.pyc", "pyc")
		mustWrite(base+"/references/.pytest_cache/README.md", "cache")
		mustWrite(base+"/references/temp.pyo", "pyo")
		mustWrite(base+"/assets/templates/sample.md", "template for "+skill+"\n")
		mustWrite(base+"/templates.json", `{"templates":[]}`+"\n")
		mustWrite(base+"/resource-routing.json", `{"routes":[]}`+"\n")
		mustWrite(base+"/scripts/helper.py", "# must not be copied\n")
		mustWrite(base+"/scripts/__pycache__/helper.cpython-312.pyc", "pyc")
	}
	mustWrite("skills/inhere-run-supmode/references/continuation-hooks-contract.md", "hooks contract\n")
}

func (f *skillsFixture) runJSON(t *testing.T, args ...string) (int, skillsReport) {
	t.Helper()
	f.stdout.Reset()
	f.stderr.Reset()
	code := f.app.Main(args)
	var rep skillsReport
	if err := json.Unmarshal(f.stdout.Bytes(), &rep); err != nil {
		t.Fatalf("args %v exit %d: stdout is not skillsReport JSON: %q (stderr: %q)", args, code, f.stdout.String(), f.stderr.String())
	}
	return code, rep
}

func TestSkillsSyncCopiesAllFourSkillsAndExcludesScriptsAndCaches(t *testing.T) {
	f := newSkillsFixture(t)
	t1 := filepath.Join(t.TempDir(), "agent1", "skills")
	t2 := filepath.Join(t.TempDir(), "agent2", "skills")

	code, rep := f.runJSON(t, "skills", "install", "--target", t1, "--target", t2)
	if code != 0 {
		t.Fatalf("install exit %d stdout=%s stderr=%s", code, f.stdout.String(), f.stderr.String())
	}
	if rep.Action != "install" || rep.Status != "INSTALLED" || len(rep.Targets) != 2 {
		t.Fatalf("unexpected report: %+v", rep)
	}

	expectedFiles := []string{
		"SKILL.md",
		"references/guide.md",
		"assets/templates/sample.md",
		"templates.json",
		"resource-routing.json",
	}
	excludedFiles := []string{
		"scripts",
		"scripts/helper.py",
		"references/__pycache__",
		"references/.pytest_cache",
		"references/temp.pyo",
	}
	for _, tgt := range []string{t1, t2} {
		for _, skill := range []string{
			"inhere-load-standards",
			"inhere-doc-workflow",
			"inhere-run-supmode",
			"inhere-create-handoff",
		} {
			for _, rel := range expectedFiles {
				p := filepath.Join(tgt, skill, filepath.FromSlash(rel))
				if info, err := os.Stat(p); err != nil || info.IsDir() {
					t.Fatalf("expected copied file %s missing: %v", p, err)
				}
			}
			for _, rel := range excludedFiles {
				p := filepath.Join(tgt, skill, filepath.FromSlash(rel))
				if _, err := os.Lstat(p); !os.IsNotExist(err) {
					t.Fatalf("excluded path %s must not be copied", p)
				}
			}
		}
		extra := filepath.Join(tgt, "inhere-run-supmode", "references", "continuation-hooks-contract.md")
		if _, err := os.Stat(extra); err != nil {
			t.Fatalf("expected continuation-hooks-contract.md at %s: %v", extra, err)
		}
		// Manifest check
		raw, err := os.ReadFile(filepath.Join(tgt, skillsManifestName))
		if err != nil {
			t.Fatalf("missing manifest: %v", err)
		}
		var m skillsManifest
		if err := json.Unmarshal(raw, &m); err != nil {
			t.Fatalf("invalid manifest JSON: %v", err)
		}
		if m.SchemaVersion != 2 || m.Installer != skillsInstallerID || m.RuntimeVersion != "2.0.0" || len(m.Skills) != 4 {
			t.Fatalf("unexpected manifest: %+v", m)
		}
	}

	// Idempotent second sync -> UNCHANGED
	code, rep = f.runJSON(t, "skills", "sync", "--target", t1, "--target", t2)
	if code != 0 || rep.Status != "UNCHANGED" {
		t.Fatalf("second sync want UNCHANGED exit 0, got exit=%d report=%+v", code, rep)
	}
	for _, tr := range rep.Targets {
		if tr.Status != "UNCHANGED" || tr.FilesUpdated != 0 || tr.FilesRemoved != 0 {
			t.Fatalf("target should be UNCHANGED: %+v", tr)
		}
	}
}

func TestSkillsDefaultTargetResolutionAndAutoDetection(t *testing.T) {
	f := newSkillsFixture(t)
	// Only create .cursor and .suga; do NOT create .kimi-code, .pi, .gemini.
	for _, dir := range []string{".cursor", ".suga"} {
		if err := os.MkdirAll(filepath.Join(f.home, dir), 0o755); err != nil {
			t.Fatal(err)
		}
	}
	targets, err := resolveSkillTargetsWithHome(f.home, runtime.GOOS, nil, nil, nil)
	if err != nil {
		t.Fatal(err)
	}
	gotLabels := make([]string, 0, len(targets))
	for _, tgt := range targets {
		gotLabels = append(gotLabels, tgt.Label)
	}
	wantLabels := []string{"agents", "claude", "codex", "cursor", "suga"}
	if strings.Join(gotLabels, ",") != strings.Join(wantLabels, ",") {
		t.Fatalf("default labels got %v want %v", gotLabels, wantLabels)
	}

	code, rep := f.runJSON(t, "skills", "sync")
	if code != 0 || len(rep.Targets) != 5 {
		t.Fatalf("default sync exit=%d report=%+v", code, rep)
	}
	// Verify required + existing optional dirs exist, absent optional dirs were NOT created.
	for _, dir := range []string{".agents/skills", ".claude/skills", ".codex/skills", ".cursor/skills", ".suga/skills"} {
		if _, err := os.Stat(filepath.Join(f.home, filepath.FromSlash(dir))); err != nil {
			t.Fatalf("expected %s to exist: %v", dir, err)
		}
	}
	for _, dir := range []string{".kimi-code", ".pi", ".gemini"} {
		if _, err := os.Lstat(filepath.Join(f.home, dir)); !os.IsNotExist(err) {
			t.Fatalf("must not create absent optional agent directory %s", dir)
		}
	}

	// Verify exported resolveSkillTargets uses OS home dir.
	if runtime.GOOS == "windows" {
		t.Setenv("USERPROFILE", f.home)
	} else {
		t.Setenv("HOME", f.home)
	}
	expTargets, err := resolveSkillTargets(nil, nil, nil)
	if err != nil || len(expTargets) != 5 {
		t.Fatalf("resolveSkillTargets got %v err %v", expTargets, err)
	}
}

func TestSkillsConfigAndExplicitAgentOverrideAndDedupe(t *testing.T) {
	f := newSkillsFixture(t)
	custom := filepath.Join(t.TempDir(), "custom-skills")
	cfg := map[string]string{
		route.SkillsTargetsKey: "universal,claude," + custom,
	}
	if err := route.SaveConfig(f.configPath, cfg); err != nil {
		t.Fatal(err)
	}
	// Config takes precedence over default auto-detection (no codex).
	targets, err := resolveSkillTargetsWithHome(f.home, runtime.GOOS, cfg, nil, nil)
	if err != nil {
		t.Fatal(err)
	}
	if len(targets) != 3 || targets[0].Label != "agents" || targets[1].Label != "claude" || targets[2].Path != custom {
		t.Fatalf("config targets unexpected: %+v", targets)
	}

	// CLI --agent (comma + repeated + universal alias) overrides config.
	code, rep := f.runJSON(t, "skills", "sync", "--agent", "claude,universal", "--agent", "agents")
	if code != 0 || len(rep.Targets) != 2 {
		t.Fatalf("explicit agent override exit=%d report=%+v", code, rep)
	}
	if rep.Targets[0].Label != "claude" || rep.Targets[1].Label != "agents" {
		t.Fatalf("unexpected deduped labels: %+v", rep.Targets)
	}

	// Windows case-insensitive dedupe keeps first label.
	winTargets, err := resolveSkillTargetsWithHome(`C:\Users\Alice`, "windows", nil, nil, []string{`C:\Skills\One`, `c:\skills\one`})
	if err != nil {
		t.Fatal(err)
	}
	if len(winTargets) != 1 || winTargets[0].Label != `C:\Skills\One` {
		t.Fatalf("expected case-insensitive dedupe keeping first label, got %+v", winTargets)
	}

	// Unknown agent rejected.
	f.stdout.Reset()
	if code := f.app.Main([]string{"skills", "sync", "--agent", "nonexistent"}); code != route.ExitError {
		t.Fatalf("unknown agent must fail exit 3, got %d %s", code, f.stdout.String())
	}
}

func TestSkillsVerifyDetectsDriftAndSyncRepairs(t *testing.T) {
	f := newSkillsFixture(t)
	tgt := filepath.Join(t.TempDir(), "skills")
	code, _ := f.runJSON(t, "skills", "sync", "--target", tgt)
	if code != 0 {
		t.Fatalf("initial sync failed: %s", f.stdout.String())
	}

	code, rep := f.runJSON(t, "skills", "verify", "--target", tgt)
	if code != 0 || rep.Status != "OK" {
		t.Fatalf("verify want OK exit 0, got %d %+v", code, rep)
	}

	// Tamper one file and delete another.
	modFile := filepath.Join(tgt, "inhere-load-standards", "SKILL.md")
	if err := os.WriteFile(modFile, []byte("tampered"), 0o644); err != nil {
		t.Fatal(err)
	}
	delFile := filepath.Join(tgt, "inhere-doc-workflow", "references", "guide.md")
	if err := os.Remove(delFile); err != nil {
		t.Fatal(err)
	}

	code, rep = f.runJSON(t, "skills", "verify", "--target", tgt)
	if code != route.ExitError || rep.Status != "FAIL" || rep.Error != string(route.CodeSkillVerifyFailed) {
		t.Fatalf("verify drift want exit 3 FAIL %s, got %d %+v", route.CodeSkillVerifyFailed, code, rep)
	}
	if len(rep.Targets) != 1 || len(rep.Targets[0].Issues) < 2 {
		t.Fatalf("expected >=2 issues in verify report, got %+v", rep.Targets)
	}

	// Exported verifySkills also returns error + report.
	expRep, err := verifySkills(f.runtimeRoot, []skillTarget{{Label: "custom", Path: tgt}})
	if err == nil || expRep.Status != "FAIL" {
		t.Fatalf("exported verifySkills want FAIL error, got %+v err=%v", expRep, err)
	}

	// Sync repairs both files.
	code, rep = f.runJSON(t, "skills", "sync", "--target", tgt)
	if code != 0 || rep.Targets[0].FilesUpdated != 2 || rep.Status != "UPDATED" {
		t.Fatalf("repair sync got exit=%d report=%+v", code, rep)
	}
	code, rep = f.runJSON(t, "skills", "verify", "--target", tgt)
	if code != 0 || rep.Status != "OK" {
		t.Fatalf("verify after repair want OK, got %d %+v", code, rep)
	}
}

func TestSkillsSyncCleansObsoleteFiles(t *testing.T) {
	f := newSkillsFixture(t)
	tgt := filepath.Join(t.TempDir(), "skills")
	obsoleteSrc := filepath.Join(f.pluginRoot, "skills", "inhere-doc-workflow", "references", "old.md")
	if err := os.WriteFile(obsoleteSrc, []byte("old"), 0o644); err != nil {
		t.Fatal(err)
	}
	code, _ := f.runJSON(t, "skills", "sync", "--target", tgt)
	if code != 0 {
		t.Fatalf("initial sync failed: %s", f.stdout.String())
	}
	obsoleteDst := filepath.Join(tgt, "inhere-doc-workflow", "references", "old.md")
	if _, err := os.Stat(obsoleteDst); err != nil {
		t.Fatalf("expected obsolete file initially copied: %v", err)
	}

	if err := os.Remove(obsoleteSrc); err != nil {
		t.Fatal(err)
	}
	code, rep := f.runJSON(t, "skills", "sync", "--target", tgt)
	if code != 0 || rep.Status != "UPDATED" || rep.Targets[0].FilesRemoved != 1 {
		t.Fatalf("cleanup sync got exit=%d report=%+v", code, rep)
	}
	if _, err := os.Lstat(obsoleteDst); !os.IsNotExist(err) {
		t.Fatalf("expected obsolete file %s to be deleted", obsoleteDst)
	}
}

func TestSkillsUnmanagedConflictProtectionAndForceTakeover(t *testing.T) {
	f := newSkillsFixture(t)
	t1 := filepath.Join(t.TempDir(), "t1", "skills")
	t2 := filepath.Join(t.TempDir(), "t2", "skills")
	conflictDir := filepath.Join(t2, "inhere-doc-workflow")
	if err := os.MkdirAll(conflictDir, 0o755); err != nil {
		t.Fatal(err)
	}
	userFile := filepath.Join(conflictDir, "SKILL.md")
	if err := os.WriteFile(userFile, []byte("do not overwrite"), 0o644); err != nil {
		t.Fatal(err)
	}
	staleExtra := filepath.Join(conflictDir, "old-extra.txt")
	if err := os.WriteFile(staleExtra, []byte("extra"), 0o644); err != nil {
		t.Fatal(err)
	}

	f.stdout.Reset()
	code := f.app.Main([]string{"skills", "sync", "--target", t1, "--target", t2})
	if code != route.ExitError || !strings.Contains(f.stdout.String(), string(route.CodeSkillInstallConflict)) {
		t.Fatalf("want conflict exit 3 %s, got %d %s", route.CodeSkillInstallConflict, code, f.stdout.String())
	}
	// Neither t1 nor t2's conflicting file should have been touched.
	if _, err := os.Lstat(t1); !os.IsNotExist(err) {
		t.Fatalf("preflight should prevent creating t1 on t2 conflict: %v", err)
	}
	got, _ := os.ReadFile(userFile)
	if string(got) != "do not overwrite" {
		t.Fatalf("conflict file was overwritten: %q", string(got))
	}

	// With --force, take over cleanly and remove extra unmanaged file inside the managed skill dir.
	code, rep := f.runJSON(t, "skills", "sync", "--target", t1, "--target", t2, "--force")
	if code != 0 || rep.Status != "INSTALLED" {
		t.Fatalf("force sync exit=%d report=%+v", code, rep)
	}
	got, _ = os.ReadFile(userFile)
	if !strings.Contains(string(got), "name: inhere-doc-workflow") {
		t.Fatalf("force sync did not replace file: %q", string(got))
	}
	if _, err := os.Lstat(staleExtra); !os.IsNotExist(err) {
		t.Fatalf("force sync should remove stale file %s inside taken-over skill", staleExtra)
	}
}

func TestSkillsMigratesLegacyShimAutomatically(t *testing.T) {
	f := newSkillsFixture(t)
	tgt := filepath.Join(t.TempDir(), "skills")
	oldSkill := filepath.Join(tgt, "inhere-load-standards", "SKILL.md")
	oldLocator := filepath.Join(tgt, "inhere-load-standards", "scripts", "runtime_locator.py")
	for p, content := range map[string]string{
		oldSkill:   "# old shim\n",
		oldLocator: "# old locator\n",
	} {
		if err := os.MkdirAll(filepath.Dir(p), 0o755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(p, []byte(content), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	legacyManifest := map[string]any{
		"schema_version": 1,
		"installer":      "inhere-dev-standards/universal-loader-shim@1.0.0",
		"target":         tgt,
		"owned_files": []map[string]string{
			{"path": "inhere-load-standards/SKILL.md", "sha256": "sha256:0000"},
			{"path": "inhere-load-standards/scripts/runtime_locator.py", "sha256": "sha256:1111"},
		},
	}
	raw, _ := json.Marshal(legacyManifest)
	legacyPath := filepath.Join(tgt, legacyShimManifestName)
	if err := os.WriteFile(legacyPath, raw, 0o644); err != nil {
		t.Fatal(err)
	}

	code, rep := f.runJSON(t, "skills", "sync", "--target", tgt)
	if code != 0 || !rep.Targets[0].MigratedLegacyShim {
		t.Fatalf("legacy shim migration failed: exit=%d report=%+v", code, rep)
	}
	if _, err := os.Lstat(legacyPath); !os.IsNotExist(err) {
		t.Fatalf("legacy manifest should be removed")
	}
	if _, err := os.Lstat(filepath.Join(tgt, "inhere-load-standards", "scripts")); !os.IsNotExist(err) {
		t.Fatalf("legacy scripts/ directory should be removed")
	}
	if _, err := os.Stat(filepath.Join(tgt, skillsManifestName)); err != nil {
		t.Fatalf("new manifest missing: %v", err)
	}
	if _, err := os.Stat(filepath.Join(tgt, "inhere-doc-workflow", "SKILL.md")); err != nil {
		t.Fatalf("new workflow skill missing: %v", err)
	}
	code, rep = f.runJSON(t, "skills", "verify", "--target", tgt)
	if code != 0 || rep.Status != "OK" {
		t.Fatalf("verify after migration want OK, got %d %+v", code, rep)
	}
}

func TestSkillsUninstallPreservesUserSkillsAndReportsNotInstalled(t *testing.T) {
	f := newSkillsFixture(t)
	installed := filepath.Join(t.TempDir(), "installed", "skills")
	empty := filepath.Join(t.TempDir(), "empty", "skills")

	code, _ := f.runJSON(t, "skills", "sync", "--target", installed)
	if code != 0 {
		t.Fatalf("sync failed: %s", f.stdout.String())
	}
	customFile := filepath.Join(installed, "my-custom-skill", "SKILL.md")
	if err := os.MkdirAll(filepath.Dir(customFile), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(customFile, []byte("keep me"), 0o644); err != nil {
		t.Fatal(err)
	}

	code, rep := f.runJSON(t, "skills", "uninstall", "--target", installed, "--target", empty)
	if code != 0 || rep.Status != "UNINSTALLED" {
		t.Fatalf("uninstall exit=%d report=%+v", code, rep)
	}
	if rep.Targets[0].Status != "UNINSTALLED" || rep.Targets[1].Status != "NOT_INSTALLED" {
		t.Fatalf("unexpected uninstall target statuses: %+v", rep.Targets)
	}
	for _, skill := range []string{
		"inhere-load-standards",
		"inhere-doc-workflow",
		"inhere-run-supmode",
		"inhere-create-handoff",
	} {
		if _, err := os.Lstat(filepath.Join(installed, skill)); !os.IsNotExist(err) {
			t.Fatalf("managed skill dir %s should be removed", skill)
		}
	}
	if _, err := os.Lstat(filepath.Join(installed, skillsManifestName)); !os.IsNotExist(err) {
		t.Fatalf("manifest should be removed")
	}
	got, err := os.ReadFile(customFile)
	if err != nil || string(got) != "keep me" {
		t.Fatalf("user custom skill was damaged: %q err=%v", string(got), err)
	}

	// Uninstalling an uninstalled directory alone reports NOT_INSTALLED.
	code, rep = f.runJSON(t, "skills", "uninstall", "--target", empty)
	if code != 0 || rep.Status != "NOT_INSTALLED" {
		t.Fatalf("empty uninstall want NOT_INSTALLED exit 0, got %d %+v", code, rep)
	}
}

func TestSkillsSecurityBoundaries(t *testing.T) {
	f := newSkillsFixture(t)
	volRoot := filepath.VolumeName(f.home) + string(filepath.Separator)
	insideRuntime := filepath.Join(f.runtimeRoot, "nested-skills")

	for _, bad := range []string{volRoot, f.home, insideRuntime} {
		f.stdout.Reset()
		code := f.app.Main([]string{"skills", "sync", "--target", bad})
		if code != route.ExitError {
			t.Fatalf("target %q must be rejected with exit 3, got %d %s", bad, code, f.stdout.String())
		}
	}

	// Relative target rejected.
	f.stdout.Reset()
	if code := f.app.Main([]string{"skills", "sync", "--target", "relative/skills"}); code != route.ExitError {
		t.Fatalf("relative target must be rejected, got %d", code)
	}

	// Symlink / junction target rejected.
	realDir := filepath.Join(t.TempDir(), "real")
	if err := os.MkdirAll(realDir, 0o755); err != nil {
		t.Fatal(err)
	}
	linkDir := filepath.Join(t.TempDir(), "junction-skills")
	if runtime.GOOS == "windows" {
		if err := exec.Command("cmd", "/c", "mklink", "/J", linkDir, realDir).Run(); err != nil {
			t.Skipf("cannot create Windows junction in this environment: %v", err)
		}
	} else {
		if err := os.Symlink(realDir, linkDir); err != nil {
			t.Skipf("cannot create symlink in this environment: %v", err)
		}
	}
	f.stdout.Reset()
	code := f.app.Main([]string{"skills", "sync", "--target", linkDir})
	if code != route.ExitError || !strings.Contains(f.stdout.String(), "reparse") && !strings.Contains(f.stdout.String(), "symlink") {
		t.Fatalf("junction/symlink target must be rejected, got %d %s", code, f.stdout.String())
	}
}

func TestSkillsInvalidUsage(t *testing.T) {
	f := newSkillsFixture(t)
	for _, args := range [][]string{
		{"skills"},
		{"skills", "bogus"},
		{"skills", "verify", "--force"},
		{"skills", "uninstall", "--force"},
	} {
		f.stderr.Reset()
		if code := f.app.Main(args); code != 2 {
			t.Fatalf("%v want exit 2 usage, got %d", args, code)
		}
	}
}

func TestSkillsPackageExportsForC4(t *testing.T) {
	f := newSkillsFixture(t)
	tgt := filepath.Join(t.TempDir(), "c4-skills")
	targets, err := resolveSkillTargets(nil, nil, []string{tgt})
	if err != nil {
		t.Fatal(err)
	}
	rep, err := syncSkills(f.runtimeRoot, targets, false)
	if err != nil || rep.Status != "INSTALLED" {
		t.Fatalf("syncSkills got %+v err=%v", rep, err)
	}
	rep, err = verifySkills(f.runtimeRoot, targets)
	if err != nil || rep.Status != "OK" {
		t.Fatalf("verifySkills got %+v err=%v", rep, err)
	}
}
