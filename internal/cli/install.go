package cli

import (
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io/fs"
	"os"
	"path/filepath"
	"strings"

	"github.com/inhere/idev-standards/internal/fetch"
	"github.com/inhere/idev-standards/internal/route"
)

// installRemoveAll deletes staging and backup directories; tests replace it.
var installRemoveAll = removeTree

// replaceDirWarn reports non-fatal backup cleanup warnings; tests may intercept it.
var replaceDirWarn = func(format string, args ...any) {
	fmt.Fprintf(os.Stderr, format, args...)
}

// installedCore describes the outcome of installing or replacing the single runtime.
type installedCore struct {
	Status     string `json:"status"`
	Release    string `json:"release,omitempty"`
	Revision   string `json:"revision"`
	TargetPath string `json:"target_path"`
}

// install implements `idevstd install [--from <repo-dir>] [--runtime-root <dir>]`.
func (a *App) install(o options) (int, error) {
	f, ok := parseFlagArgs(o.rest, []string{"--from", "--runtime-root"}, nil)
	if !ok || len(f.pos) != 0 {
		a.usage()
		return 2, nil
	}
	_, config, err := a.loadConfig()
	if err != nil {
		return 0, err
	}
	runtimeRoot, _, err := a.runtimeRoot(f.value("--runtime-root"), config)
	if err != nil {
		return 0, err
	}
	var res installedCore
	if from := f.value("--from"); from != "" {
		res, err = a.installRuntimeFromRepo(from, runtimeRoot, false)
	} else {
		res, err = a.installEmbeddedRuntime(runtimeRoot, false)
	}
	if err != nil {
		return 0, err
	}
	return 0, writeJSON(a.Stdout, res)
}

// installEmbeddedRuntime verifies the embedded bundle sha256, stages a detached
// checkout under filepath.Dir(runtimeRoot), validates it with
// `standards.py doctor --consumer`, and swaps it into runtimeRoot via replaceDir.
func (a *App) installEmbeddedRuntime(runtimeRoot string, quiet bool) (installedCore, error) {
	bundle, meta, ok := a.embeddedRuntime()
	if !ok {
		return installedCore{}, &route.Error{
			Code:    route.CodeInstallBundleUnavailable,
			Message: "this idevstd binary was built without an embedded runtime (build with --bundle-tag)",
		}
	}
	sum := sha256.Sum256(bundle)
	if hex.EncodeToString(sum[:]) != meta.BundleSHA256 {
		return installedCore{}, &route.Error{
			Code:    route.CodeInstallBundleCorrupt,
			Message: "embedded runtime bundle does not match its recorded sha256",
		}
	}
	_, config, err := a.loadConfig()
	if err != nil {
		return installedCore{}, err
	}
	python, err := route.FindPython(a.Getenv, a.LookPath, a.GOOS, config)
	if err != nil {
		return installedCore{}, err
	}
	if _, err := a.LookPath("git"); err != nil {
		return installedCore{}, stagingError("git not found on PATH: %v", err)
	}
	if a.runtimeMatches(python, runtimeRoot, meta.Revision) {
		if !quiet {
			fmt.Fprintf(a.Stderr, "runtime %s (%s) is already installed at %s\n", meta.Release, shortRevision(meta.Revision), runtimeRoot)
		}
		return installedCore{Status: "ALREADY_INSTALLED", Release: meta.Release, Revision: meta.Revision, TargetPath: runtimeRoot}, nil
	}

	parentDir := filepath.Dir(runtimeRoot)
	staging, cleanup, err := a.makeStaging(parentDir, ".runtime-new-")
	if err != nil {
		return installedCore{}, err
	}
	defer cleanup()

	bundlePath := filepath.Join(staging, "runtime.bundle")
	repo := filepath.Join(staging, "repo")
	if err := os.WriteFile(bundlePath, bundle, 0o644); err != nil {
		return installedCore{}, stagingError("cannot write %s: %v", bundlePath, err)
	}
	for _, args := range [][]string{
		{"clone", "--quiet", "--no-checkout", bundlePath, repo},
		{"-C", repo, "checkout", "--quiet", "--detach", meta.Revision},
	} {
		res, runErr := a.Run("git", args, nil)
		if runErr != nil || res.Exit != 0 {
			return installedCore{}, stagingError("git %s failed: %v %s", strings.Join(args, " "), runErr, strings.TrimSpace(string(res.Stderr)))
		}
	}
	if err := a.doctorConsumer(python, repo); err != nil {
		return installedCore{}, err
	}
	if err := replaceDir(parentDir, filepath.Base(runtimeRoot), repo); err != nil {
		return installedCore{}, stagingError("cannot install runtime into %s: %v", runtimeRoot, err)
	}
	if !quiet {
		fmt.Fprintf(a.Stderr, "runtime %s (%s) installed at %s\n", meta.Release, shortRevision(meta.Revision), runtimeRoot)
	}
	return installedCore{Status: "INSTALLED", Release: meta.Release, Revision: meta.Revision, TargetPath: runtimeRoot}, nil
}

// installRuntimeFromRepo clones the HEAD commit of sourceDir (detached,
// --no-hardlinks) into staging, validates it with `doctor --consumer`, and
// replaces runtimeRoot via replaceDir.
func (a *App) installRuntimeFromRepo(sourceDir, runtimeRoot string, quiet bool) (installedCore, error) {
	absSource, err := filepath.Abs(sourceDir)
	if err != nil {
		return installedCore{}, stagingError("cannot resolve --from %q: %v", sourceDir, err)
	}
	if info, statErr := os.Stat(absSource); statErr != nil || !info.IsDir() {
		return installedCore{}, stagingError("--from directory does not exist: %s", absSource)
	}
	_, config, err := a.loadConfig()
	if err != nil {
		return installedCore{}, err
	}
	python, err := route.FindPython(a.Getenv, a.LookPath, a.GOOS, config)
	if err != nil {
		return installedCore{}, err
	}
	if _, err := a.LookPath("git"); err != nil {
		return installedCore{}, stagingError("git not found on PATH: %v", err)
	}
	head, err := a.gitHead(absSource)
	if err != nil {
		return installedCore{}, stagingError("cannot read HEAD of %s: %v", absSource, err)
	}
	if a.runtimeMatches(python, runtimeRoot, head) {
		rel := readCatalogVersion(route.PluginRoot(runtimeRoot))
		if !quiet {
			fmt.Fprintf(a.Stderr, "runtime %s (%s) is already installed at %s\n", rel, shortRevision(head), runtimeRoot)
		}
		return installedCore{Status: "ALREADY_INSTALLED", Release: rel, Revision: head, TargetPath: runtimeRoot}, nil
	}

	parentDir := filepath.Dir(runtimeRoot)
	staging, cleanup, err := a.makeStaging(parentDir, ".runtime-new-")
	if err != nil {
		return installedCore{}, err
	}
	defer cleanup()

	repo := filepath.Join(staging, "repo")
	for _, args := range [][]string{
		{"clone", "--quiet", "--no-checkout", "--no-hardlinks", absSource, repo},
		{"-C", repo, "checkout", "--quiet", "--detach", head},
	} {
		res, runErr := a.Run("git", args, nil)
		if runErr != nil || res.Exit != 0 {
			return installedCore{}, stagingError("git %s failed: %v %s", strings.Join(args, " "), runErr, strings.TrimSpace(string(res.Stderr)))
		}
	}
	if err := a.doctorConsumer(python, repo); err != nil {
		return installedCore{}, err
	}
	rel := readCatalogVersion(route.PluginRoot(repo))
	if err := replaceDir(parentDir, filepath.Base(runtimeRoot), repo); err != nil {
		return installedCore{}, stagingError("cannot install runtime into %s: %v", runtimeRoot, err)
	}
	if !quiet {
		fmt.Fprintf(a.Stderr, "runtime %s (%s) installed at %s\n", rel, shortRevision(head), runtimeRoot)
	}
	return installedCore{Status: "INSTALLED", Release: rel, Revision: head, TargetPath: runtimeRoot}, nil
}

// installCoreFromSource fetches the highest SemVer tag from core.source into
// the bare mirror, stages it, validates with `doctor --consumer`, and swaps it
// into runtimeRoot via replaceDir (reused by `update`).
func (a *App) installCoreFromSource(t *tools, runtimeRoot string) (installedCore, error) {
	source := t.config[route.CoreSourceKey]
	if source == "" {
		return installedCore{}, &route.Error{
			Code:    route.CodeCoreSourceMissing,
			Message: "core.source is not configured",
		}
	}
	unlock, lockErr := t.client.Lock(fetch.KindCore, fetch.CoreName)
	if lockErr != nil {
		return installedCore{}, lockErr
	}
	defer unlock()
	mirror := t.client.MirrorDir(fetch.KindCore, fetch.CoreName)
	tag, err := a.resolveLatestTag(t, mirror, source)
	if err != nil {
		return installedCore{}, err
	}
	if a.runtimeMatches(t.python, runtimeRoot, tag.Commit) {
		return installedCore{Status: "ALREADY_INSTALLED", Release: tag.Version, Revision: tag.Commit, TargetPath: runtimeRoot}, nil
	}
	parentDir := filepath.Dir(runtimeRoot)
	staging, cleanup, err := a.makeStaging(parentDir, ".runtime-new-")
	if err != nil {
		return installedCore{}, err
	}
	defer cleanup()
	repo := filepath.Join(staging, "repo")
	if err := t.client.Stage(mirror, tag.Commit, repo); err != nil {
		return installedCore{}, stagingError("%v", err)
	}
	if err := a.doctorConsumer(t.python, repo); err != nil {
		return installedCore{}, err
	}
	if err := replaceDir(parentDir, filepath.Base(runtimeRoot), repo); err != nil {
		return installedCore{}, stagingError("cannot install runtime into %s: %v", runtimeRoot, err)
	}
	return installedCore{Status: "INSTALLED", Release: tag.Version, Revision: tag.Commit, TargetPath: runtimeRoot}, nil
}

func (a *App) gitHead(dir string) (string, error) {
	res, err := a.Run("git", []string{"-C", dir, "rev-parse", "HEAD"}, nil)
	if err != nil {
		return "", err
	}
	if res.Exit != 0 {
		return "", fmt.Errorf("%s", strings.TrimSpace(string(res.Stderr)))
	}
	return strings.TrimSpace(string(res.Stdout)), nil
}

func (a *App) runtimeMatches(python []string, runtimeRoot, wantRevision string) bool {
	if wantRevision == "" {
		return false
	}
	if info, err := os.Stat(runtimeRoot); err != nil || !info.IsDir() {
		return false
	}
	head, err := a.gitHead(runtimeRoot)
	if err != nil || head != wantRevision {
		return false
	}
	return a.doctorConsumer(python, runtimeRoot) == nil
}

func (a *App) doctorConsumer(python []string, runtimeDir string) error {
	pluginRoot := route.PluginRoot(runtimeDir)
	resolver := route.ResolverPath(pluginRoot)
	args := append(append([]string{}, python[1:]...), resolver, "doctor", "--consumer", "--standards-root", pluginRoot)
	res, err := a.Run(python[0], args, nil)
	if err != nil {
		return stagingError("cannot run doctor --consumer: %v", err)
	}
	if res.Exit != 0 {
		detail := strings.TrimSpace(string(res.Stderr))
		if detail == "" {
			detail = strings.TrimSpace(string(res.Stdout))
		}
		return stagingError("runtime doctor --consumer failed (exit %d): %s", res.Exit, detail)
	}
	return nil
}

func readCatalogVersion(pluginRoot string) string {
	raw, err := os.ReadFile(filepath.Join(pluginRoot, "standards-catalog.json"))
	if err != nil {
		return ""
	}
	var doc struct {
		PluginVersion string `json:"plugin_version"`
	}
	if json.Unmarshal(raw, &doc) != nil {
		return ""
	}
	return doc.PluginVersion
}

// isLinkOrReparse reports whether path is a symlink or (on Windows) a reparse
// point. A missing path returns (false, nil).
func isLinkOrReparse(path string) (bool, error) {
	fi, err := os.Lstat(path)
	if errors.Is(err, fs.ErrNotExist) {
		return false, nil
	}
	if err != nil {
		return false, err
	}
	return fi.Mode()&fs.ModeSymlink != 0 || isReparsePoint(fi), nil
}

// replaceDir safely installs stagedDir at <parentDir>/<name> (decision I3):
//  1. Refuse symlinks/reparse points on parentDir, target, and stagedDir.
//  2. If target does not exist, rename stagedDir directly to target.
//  3. Otherwise rename target to .<name>-old-<tok>, rename stagedDir to target
//     (attempting rollback on failure), and remove the backup (warning only).
func replaceDir(parentDir, name, stagedDir string) error {
	if name == "" || name == "." || name == ".." || strings.ContainsAny(name, `/\`) {
		return fmt.Errorf("invalid target directory name %q", name)
	}
	if err := os.MkdirAll(parentDir, 0o755); err != nil {
		return fmt.Errorf("cannot create parent directory %s: %w", parentDir, err)
	}
	target := filepath.Join(parentDir, name)
	for _, p := range []string{parentDir, target, stagedDir} {
		linked, err := isLinkOrReparse(p)
		if err != nil {
			return fmt.Errorf("cannot inspect %s: %w", p, err)
		}
		if linked {
			return fmt.Errorf("refusing to follow symlink or reparse point: %s", p)
		}
	}
	_, statErr := os.Lstat(target)
	if errors.Is(statErr, fs.ErrNotExist) {
		return os.Rename(stagedDir, target)
	}
	if statErr != nil {
		return fmt.Errorf("cannot inspect %s: %w", target, statErr)
	}
	tok, err := randomToken()
	if err != nil {
		return fmt.Errorf("cannot create backup token: %w", err)
	}
	backup := filepath.Join(parentDir, "."+name+"-old-"+tok)
	if err := os.Rename(target, backup); err != nil {
		return fmt.Errorf("cannot move existing %s aside (check if another process holds it open): %w", target, err)
	}
	if err := os.Rename(stagedDir, target); err != nil {
		if rbErr := os.Rename(backup, target); rbErr != nil {
			return fmt.Errorf("cannot move %s into %s: %w (rollback from %s also failed: %v)", stagedDir, target, err, backup, rbErr)
		}
		return fmt.Errorf("cannot move %s into %s: %w", stagedDir, target, err)
	}
	if err := installRemoveAll(backup); err != nil {
		replaceDirWarn("idevstd: warning: old directory left at %s: %v\n", backup, err)
	}
	return nil
}

// makeStaging creates <parentDir>/<prefix><token> and returns it with cleanup.
// Cleanup failures never override the caller's result.
func (a *App) makeStaging(parentDir, prefix string) (string, func(), error) {
	if err := os.MkdirAll(parentDir, 0o755); err != nil {
		return "", nil, stagingError("cannot create directory %s: %v", parentDir, err)
	}
	token, err := randomToken()
	if err != nil {
		return "", nil, stagingError("cannot create a staging token: %v", err)
	}
	staging := filepath.Join(parentDir, prefix+token)
	if err := os.Mkdir(staging, 0o755); err != nil {
		return "", nil, stagingError("cannot create staging %s: %v", staging, err)
	}
	return staging, func() {
		if err := installRemoveAll(staging); err != nil {
			fmt.Fprintf(a.Stderr, "idevstd: warning: staging left at %s: %v\n", staging, err)
		}
	}, nil
}

func stagingError(format string, args ...any) error {
	return &route.Error{Code: route.CodeInstallStagingFailed, Message: fmt.Sprintf(format, args...)}
}

func randomToken() (string, error) {
	b := make([]byte, 8)
	if _, err := rand.Read(b); err != nil {
		return "", err
	}
	return hex.EncodeToString(b), nil
}

// removeTree removes dir; if that fails it makes every entry writable (Git
// object files are read-only) and tries once more.
func removeTree(dir string) error {
	if err := os.RemoveAll(dir); err == nil {
		return nil
	}
	filepath.WalkDir(dir, func(path string, d fs.DirEntry, err error) error {
		if err == nil {
			mode := os.FileMode(0o600)
			if d.IsDir() {
				mode = 0o700
			}
			os.Chmod(path, mode)
		}
		return nil
	})
	return os.RemoveAll(dir)
}
