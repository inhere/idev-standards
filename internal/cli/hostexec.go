package cli

import (
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"strings"

	"github.com/inhere/idev-standards/internal/route"
)

// probePrefix names the throwaway directories of the atomic-create probe.
const probePrefix = ".probe-"

// probeAtomicCreate repeats what release_flow's _probe_atomic_create does: it
// makes a directory under the releases root and renames it to a new name with
// the native create-new rename that the promotion itself uses, then removes
// both. A filesystem that cannot do this (for example a container bind mount of
// a Windows drive) cannot receive a promoted release either.
func probeAtomicCreate(root string) error {
	if err := os.MkdirAll(root, 0o755); err != nil {
		return fmt.Errorf("cannot create the releases root: %w", err)
	}
	token, err := randomToken()
	if err != nil {
		return err
	}
	src := filepath.Join(root, probePrefix+token+"-src")
	dst := filepath.Join(root, probePrefix+token+"-dst")
	if err := os.Mkdir(src, 0o755); err != nil {
		return fmt.Errorf("cannot create a probe directory under the releases root: %w", err)
	}
	defer func() {
		installRemoveAll(src)
		installRemoveAll(dst)
	}()
	return renameCreateNew(src, dst)
}

// requireWritableRoot is called by every command that writes under the
// releases root, before it writes. Read-only commands never call it. When the
// root cannot do an atomic create, the error carries the same command line to
// run on the host.
func (a *App) requireWritableRoot(root, rootSource string) error {
	probe := a.ProbeAtomic
	if probe == nil {
		probe = probeAtomicCreate
	}
	err := probe(root)
	if err == nil {
		return nil
	}
	return &route.Error{Code: route.CodeHostExecutionRequired,
		Message: fmt.Sprintf("the releases root %s does not support atomic directory creation here (%v); run this command on the host", root, err),
		Next:    a.hostCommand(root, rootSource)}
}

var driveRe = regexp.MustCompile(`^/([a-zA-Z])/(.*)$`)

// hostPath renders a container drive path such as /c/src/x as C:/src/x for a
// Windows host (release_flow._host_path); other paths are left alone.
func hostPath(path string) string {
	text := strings.ReplaceAll(path, "\\", "/")
	if m := driveRe.FindStringSubmatch(text); m != nil {
		return strings.ToUpper(m[1]) + ":/" + m[2]
	}
	return path
}

// hostArg converts a path argument, also the value of a --flag=value form.
func hostArg(arg string) string {
	if name, value, ok := strings.Cut(arg, "="); ok && strings.HasPrefix(name, "--") {
		return name + "=" + hostPath(value)
	}
	return hostPath(arg)
}

// hostCommand is the command line the user can run on the host: the current
// invocation with drive paths converted. A releases root that came from a flag,
// the environment or the config is passed explicitly (converted too) so the
// host writes to the directory this process was pointed at.
func (a *App) hostCommand(root, rootSource string) string {
	parts := []string{"idevstd"}
	hasRoot := false
	for _, arg := range a.invocation {
		if arg == "--releases-root" || strings.HasPrefix(arg, "--releases-root=") {
			hasRoot = true
		}
		parts = append(parts, shellQuote(hostArg(arg)))
	}
	if !hasRoot && rootSource != "" && rootSource != "default" {
		parts = append(parts, "--releases-root", shellQuote(hostPath(root)))
	}
	return strings.Join(parts, " ")
}
