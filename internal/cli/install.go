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

	"github.com/inhere/idev-standards/internal/embedded"
	"github.com/inhere/idev-standards/internal/route"
)

// installRemoveAll deletes the install staging directory; tests replace it.
var installRemoveAll = removeTree

// install materialises the embedded runtime bundle as a detached clone and
// hands it to that release's own runtime_release_promotion.py. Every
// identity decision (already present, version conflict, atomic create,
// doctor) is made by promotion; Go only checks its own bundle, stages the
// clone and maps planned_result=ALREADY_PRESENT to a success line.
func (a *App) install(o options) (int, error) {
	flagRoot, code, err := parseInstallArgs(o.rest)
	if err != nil || code != 0 {
		if code == 2 {
			a.usage()
		}
		return code, err
	}
	_, config, err := a.loadConfig()
	if err != nil {
		return 0, err
	}
	root, source, err := a.releasesRoot(flagRoot, config)
	if err != nil {
		return 0, err
	}
	if err := a.requireWritableRoot(root, source); err != nil {
		return 0, err
	}
	_, code, err = a.installEmbedded(flagRoot, false)
	return code, err
}

// installEmbedded installs the embedded runtime into the releases root and
// returns its metadata. quiet suppresses the success output and captures the
// apply step, for callers that orchestrate several steps and print their own
// result; failures are always written out.
func (a *App) installEmbedded(flagRoot string, quiet bool) (embedded.Meta, int, error) {
	bundle, meta, ok := a.embeddedRuntime()
	if !ok {
		return meta, 0, &route.Error{Code: route.CodeInstallBundleUnavailable,
			Message: "this idevstd binary was built without an embedded runtime (build with --bundle-tag)"}
	}
	sum := sha256.Sum256(bundle)
	if hex.EncodeToString(sum[:]) != meta.BundleSHA256 {
		return meta, 0, &route.Error{Code: route.CodeInstallBundleCorrupt,
			Message: "embedded runtime bundle does not match its recorded sha256"}
	}
	_, config, err := a.loadConfig()
	if err != nil {
		return meta, 0, err
	}
	root, _, err := a.releasesRoot(flagRoot, config)
	if err != nil {
		return meta, 0, err
	}
	python, err := route.FindPython(a.Getenv, a.LookPath, a.GOOS, config)
	if err != nil {
		return meta, 0, err
	}
	if _, err := a.LookPath("git"); err != nil {
		return meta, 0, stagingError("git not found on PATH: %v", err)
	}
	staging, cleanup, err := a.makeStaging(root)
	if err != nil {
		return meta, 0, err
	}
	defer cleanup()

	bundlePath := filepath.Join(staging, "runtime.bundle")
	repo := filepath.Join(staging, "repo")
	if err := os.WriteFile(bundlePath, bundle, 0o644); err != nil {
		return meta, 0, stagingError("cannot write %s: %v", bundlePath, err)
	}
	for _, args := range [][]string{
		{"clone", "--no-checkout", bundlePath, repo},
		{"-C", repo, "checkout", "--detach", meta.Revision},
	} {
		res, runErr := a.Run("git", args, nil)
		if runErr != nil || res.Exit != 0 {
			return meta, 0, stagingError("git %s failed: %v %s", strings.Join(args, " "), runErr, strings.TrimSpace(string(res.Stderr)))
		}
	}

	script := filepath.Join(route.PluginRoot(repo), "scripts", "runtime_release_promotion.py")
	promotion := append(append([]string{}, python[1:]...), script,
		"--source", repo, "--releases-root", root, "--release", meta.Release, "--revision", meta.Revision)
	result, err := a.runPromotion(python[0], promotion, !quiet)
	if err != nil {
		return meta, 0, err
	}
	if result.Exit != 0 {
		a.Stdout.Write(result.Stdout)
		a.Stderr.Write(result.Stderr)
		return meta, result.Exit, nil
	}
	a.ensureStable(root, meta.Release)
	if result.Already && !quiet {
		return meta, 0, writeJSON(a.Stdout, map[string]string{
			"status":      "ALREADY_INSTALLED",
			"release":     meta.Release,
			"revision":    meta.Revision,
			"target_path": filepath.Join(root, meta.Release),
		})
	}
	return meta, 0, nil
}

// promotionResult is what a preview/apply pair of runtime_release_promotion.py
// produced. A non-zero Exit means promotion refused or failed and Stdout and
// Stderr hold its output (empty when the apply step streamed to the terminal).
type promotionResult struct {
	Already bool
	Exit    int
	Stdout  []byte
	Stderr  []byte
	ErrCode string // promotion's own error code when its JSON carried one
}

// runPromotion runs `preview` and, when it plans a CREATED result, `apply`
// with the preview's staging token. promotion is everything but the operation
// and the token. Every identity decision is promotion's. streamApply passes
// the apply output straight to the terminal instead of capturing it.
func (a *App) runPromotion(python string, promotion []string, streamApply bool) (promotionResult, error) {
	res, runErr := a.Run(python, append(append([]string{}, promotion...), "preview"), nil)
	if runErr != nil {
		return promotionResult{}, stagingError("cannot run promotion preview: %v", runErr)
	}
	if res.Exit != 0 {
		return promotionResult{Exit: res.Exit, Stdout: res.Stdout, Stderr: res.Stderr, ErrCode: promotionErrorCode(res.Stdout)}, nil
	}
	var preview struct {
		PlannedResult string `json:"planned_result"`
		StagingToken  string `json:"staging_token"`
	}
	if err := json.Unmarshal(res.Stdout, &preview); err != nil {
		return promotionResult{}, stagingError("promotion preview did not print JSON: %v", err)
	}
	switch {
	case preview.PlannedResult == "ALREADY_PRESENT":
		return promotionResult{Already: true}, nil
	case preview.PlannedResult == "CREATED" && preview.StagingToken != "":
		apply := append(append([]string{}, promotion...), "--staging-token", preview.StagingToken, "apply")
		if a.Getenv(TraceEnv) == "1" {
			fmt.Fprintf(a.Stderr, "idevstd exec: %s %s\n", python, strings.Join(apply, " "))
		}
		if streamApply {
			return promotionResult{Exit: a.Exec(python, apply, nil)}, nil
		}
		applied, applyErr := a.Run(python, apply, nil)
		if applyErr != nil {
			return promotionResult{}, stagingError("cannot run promotion apply: %v", applyErr)
		}
		return promotionResult{Exit: applied.Exit, Stdout: applied.Stdout, Stderr: applied.Stderr, ErrCode: promotionErrorCode(applied.Stdout)}, nil
	default:
		return promotionResult{}, stagingError("unexpected promotion preview: planned_result=%q staging_token present=%v",
			preview.PlannedResult, preview.StagingToken != "")
	}
}

// promotionErrorCode extracts error.code from a promotion error payload.
func promotionErrorCode(stdout []byte) string {
	var payload struct {
		Error struct {
			Code string `json:"code"`
		} `json:"error"`
	}
	if json.Unmarshal(stdout, &payload) != nil {
		return ""
	}
	return payload.Error.Code
}

// makeStaging creates <root>/.install-<token> (creating the releases root when
// needed) and returns it with its cleanup. DV-1: a cleanup failure never
// overrides the install result; it is reported on stderr with the leftover path.
func (a *App) makeStaging(root string) (string, func(), error) {
	if err := os.MkdirAll(root, 0o755); err != nil {
		return "", nil, stagingError("cannot create releases root %s: %v", root, err)
	}
	token, err := randomToken()
	if err != nil {
		return "", nil, stagingError("cannot create a staging token: %v", err)
	}
	staging := filepath.Join(root, ".install-"+token)
	if err := os.Mkdir(staging, 0o755); err != nil {
		return "", nil, stagingError("cannot create staging %s: %v", staging, err)
	}
	return staging, func() {
		if err := installRemoveAll(staging); err != nil {
			fmt.Fprintf(a.Stderr, "idevstd install: warning: staging left at %s: %v\n", staging, err)
		}
	}, nil
}

// ensureStable writes the stable pointer when the releases root has none, so
// a fresh machine can reach a runtime from a directory without a workspace
// pin. An existing pointer is never changed; stable promotion stays a
// maintainer action. Failures are warnings: the install itself succeeded.
func (a *App) ensureStable(root, release string) {
	pointer := filepath.Join(root, route.StablePointerFile)
	if _, err := os.Lstat(pointer); err == nil || !errors.Is(err, fs.ErrNotExist) {
		return
	}
	// O_EXCL never overwrites a pointer written concurrently by someone else.
	f, err := os.OpenFile(pointer, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0o644)
	if err != nil {
		if !errors.Is(err, fs.ErrExist) {
			fmt.Fprintf(a.Stderr, "idevstd install: warning: cannot create the stable pointer: %v\n", err)
		}
		return
	}
	defer f.Close()
	if _, err := f.WriteString(release + "\n"); err != nil {
		fmt.Fprintf(a.Stderr, "idevstd install: warning: cannot write the stable pointer: %v\n", err)
	}
}

// parseInstallArgs accepts only --releases-root; --release is a stable
// rejection and anything else is a usage error (exit 2).
func parseInstallArgs(args []string) (string, int, error) {
	root := ""
	for i := 0; i < len(args); i++ {
		arg := args[i]
		switch {
		case arg == "--releases-root" && i+1 < len(args):
			root = args[i+1]
			i++
		case strings.HasPrefix(arg, "--releases-root="):
			root = strings.TrimPrefix(arg, "--releases-root=")
		case arg == "--release" || strings.HasPrefix(arg, "--release="):
			return "", 0, &route.Error{Code: route.CodeReleaseOverrideRejected,
				Message: "install always installs the embedded release; --release is not accepted"}
		default:
			return "", 2, nil
		}
	}
	return root, 0, nil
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
