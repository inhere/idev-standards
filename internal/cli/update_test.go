package cli

import (
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"

	"github.com/inhere/idev-standards/internal/route"
)

func runGitCmd(t *testing.T, dir string, args ...string) string {
	t.Helper()
	cmd := exec.Command("git", append([]string{"-c", "user.name=t", "-c", "user.email=t@example.invalid", "-C", dir}, args...)...)
	out, err := cmd.CombinedOutput()
	if err != nil {
		t.Fatalf("git %v: %v %s", args, err, out)
	}
	return strings.TrimSpace(string(out))
}

func TestUpdateRejectsMutuallyExclusiveFlags(t *testing.T) {
	for _, args := range [][]string{
		{"update", "--core-only", "--packs-only"},
		{"update", "--core-only", "--skills-only"},
		{"update", "--packs-only", "--skills-only"},
		{"update", "--bogus"},
		{"update", "extra"},
	} {
		o := newOrch(t)
		if code := o.main(args...); code != 2 || !strings.Contains(o.stderr.String(), "usage:") {
			t.Fatalf("%v: expected exit 2 usage, got %d %q", args, code, o.stderr.String())
		}
	}
}

func TestUpdateCoreOnlyInstallsEmbeddedRuntime(t *testing.T) {
	o := newOrch(t)
	os.RemoveAll(o.runtimeRoot)
	if code := o.main("update", "--core-only"); code != 0 {
		t.Fatalf("update --core-only: %d %s %s", code, o.stdout.String(), o.stderr.String())
	}
	var out updateReport
	if err := json.Unmarshal(o.stdout.Bytes(), &out); err != nil {
		t.Fatalf("bad json: %v %q", err, o.stdout.String())
	}
	core, ok := out.Core.(map[string]any)
	if !ok || core["status"] != "INSTALLED" || core["target_path"] != o.runtimeRoot {
		t.Fatalf("unexpected core: %#v", out.Core)
	}
	if out.Packs != "SKIPPED" || out.Skills != "SKIPPED" || out.Status != "UPDATED" {
		t.Fatalf("unexpected report: %+v", out)
	}
	if _, err := os.Stat(route.ResolverPath(o.pluginRoot())); err != nil {
		t.Fatalf("runtime not installed: %v", err)
	}
}

func TestUpdatePacksOnlyUpdatesRegisteredPacks(t *testing.T) {
	o := newOrch(t)
	_, url, commits := gitSource(t, "demo", "1.0.0")
	o.addPackSource("demo", url)
	if code := o.main("update", "--packs-only"); code != 0 {
		t.Fatalf("update --packs-only: %d %s %s", code, o.stdout.String(), o.stderr.String())
	}
	var out struct {
		Status string          `json:"status"`
		Core   any             `json:"core"`
		Packs  []packInstalled `json:"packs"`
		Skills any             `json:"skills"`
	}
	if err := json.Unmarshal(o.stdout.Bytes(), &out); err != nil {
		t.Fatalf("bad json: %v %q", err, o.stdout.String())
	}
	if out.Core != "SKIPPED" || out.Skills != "SKIPPED" || out.Status != "UPDATED" || len(out.Packs) != 1 {
		t.Fatalf("unexpected report: %+v", out)
	}
	if out.Packs[0].Name != "demo" || out.Packs[0].Status != "INSTALLED" || out.Packs[0].Revision != commits["1.0.0"] {
		t.Fatalf("unexpected pack: %+v", out.Packs[0])
	}
	if _, err := os.Stat(filepath.Join(o.packsRoot, "demo", "rule-pack.json")); err != nil {
		t.Fatalf("pack not installed: %v", err)
	}
}

func TestUpdatePacksOnlyWithoutRegisteredPacksIsEmptyArray(t *testing.T) {
	o := newOrch(t)
	if code := o.main("update", "--packs-only"); code != 0 {
		t.Fatalf("update --packs-only: %d %s", code, o.stdout.String())
	}
	var out map[string]any
	if err := json.Unmarshal(o.stdout.Bytes(), &out); err != nil {
		t.Fatal(err)
	}
	packs, ok := out["packs"].([]any)
	if !ok || len(packs) != 0 {
		t.Fatalf("expected empty packs array, got %#v", out["packs"])
	}
	if out["status"] != "UP_TO_DATE" {
		t.Fatalf("unexpected status: %v", out["status"])
	}
}

func TestUpdateSkillsOnlySyncsAgentTargets(t *testing.T) {
	o := newOrch(t)
	o.makeHealthyRuntime()
	// Seed a legacy shim in ~/.agents/skills to exercise automatic migration.
	legacyDir := filepath.Join(o.home, ".agents", "skills")
	writeLegacyShim(t, legacyDir)

	if code := o.main("update", "--skills-only"); code != 0 {
		t.Fatalf("update --skills-only: %d %s %s", code, o.stdout.String(), o.stderr.String())
	}
	var out struct {
		Status string       `json:"status"`
		Core   any          `json:"core"`
		Packs  any          `json:"packs"`
		Skills skillsReport `json:"skills"`
	}
	if err := json.Unmarshal(o.stdout.Bytes(), &out); err != nil {
		t.Fatalf("bad json: %v %q", err, o.stdout.String())
	}
	if out.Core != "SKIPPED" || out.Packs != "SKIPPED" || out.Status != "UPDATED" {
		t.Fatalf("unexpected report: %+v", out)
	}
	if out.Skills.Status != "UPDATED" || out.Skills.RuntimeVersion != "2.0.0" {
		t.Fatalf("unexpected skills report: %+v", out.Skills)
	}
	skillDir := filepath.Join(o.home, ".agents", "skills", "inhere-load-standards")
	if _, err := os.Stat(filepath.Join(skillDir, "SKILL.md")); err != nil {
		t.Fatalf("skill not synced: %v", err)
	}
	if _, err := os.Stat(filepath.Join(skillDir, "scripts")); !os.IsNotExist(err) {
		t.Fatalf("scripts/ must not be copied to Agent skills")
	}
}

// writeLegacyShim writes a valid pre-2.0 shim manifest and shim files.
func writeLegacyShim(t *testing.T, targetDir string) {
	t.Helper()
	shimDir := filepath.Join(targetDir, legacyShimSkillName)
	if err := os.MkdirAll(shimDir, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(shimDir, "SKILL.md"), []byte("old shim"), 0o644); err != nil {
		t.Fatal(err)
	}
	manifest := map[string]any{
		"schema_version": 1,
		"target":         targetDir,
		"owned_files": []map[string]string{
			{"path": legacyShimSkillName + "/SKILL.md", "sha256": "sha256:old"},
		},
	}
	raw, _ := json.Marshal(manifest)
	if err := os.WriteFile(filepath.Join(targetDir, legacyShimManifestName), raw, 0o644); err != nil {
		t.Fatal(err)
	}
}

func TestUpdateCoreSourcePrefersEmbeddedForSameOrOlderRemote(t *testing.T) {
	o := newOrch(t)
	coreRepo := t.TempDir()
	runGitCmd(t, coreRepo, "init", "--quiet")
	os.WriteFile(filepath.Join(coreRepo, "README.md"), []byte("core"), 0o644)
	runGitCmd(t, coreRepo, "add", ".")
	runGitCmd(t, coreRepo, "commit", "--quiet", "-m", "v2.0.0")
	runGitCmd(t, coreRepo, "tag", "v2.0.0")
	source := "file://" + filepath.ToSlash(coreRepo)

	cfg := filepath.Join(o.home, route.HomeDirName, route.ConfigFileName)
	values, _ := route.LoadConfig(cfg)
	values[route.CoreSourceKey] = source
	if err := route.SaveConfig(cfg, values); err != nil {
		t.Fatal(err)
	}
	os.RemoveAll(o.runtimeRoot)
	if code := o.main("update", "--core-only"); code != 0 {
		t.Fatalf("update --core-only: %d %s %s", code, o.stdout.String(), o.stderr.String())
	}
	var out struct {
		Status string        `json:"status"`
		Core   installedCore `json:"core"`
		Packs  any           `json:"packs"`
		Skills any           `json:"skills"`
	}
	if err := json.Unmarshal(o.stdout.Bytes(), &out); err != nil {
		t.Fatalf("bad json: %v %q", err, o.stdout.String())
	}
	if out.Core.Release != "2.0.0" || out.Core.Status != "INSTALLED" {
		t.Fatalf("expected embedded 2.0.0 install, got %+v", out.Core)
	}
	// Embedded bundle was used, so no core mirror clone was staged from the source.
	for _, r := range o.gitCalls {
		if len(r.args) > 0 && r.args[0] == "clone" && !strings.Contains(strings.Join(r.args, " "), "runtime.bundle") {
			t.Fatalf("expected embedded bundle install, saw clone %v", r.args)
		}
	}
}
