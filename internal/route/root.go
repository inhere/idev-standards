package route

import (
	"os"
	"path/filepath"
)

// ReleasesRootEnv names the environment variable that points at the runtime
// collection root; its strict-SemVer children are immutable releases.
const ReleasesRootEnv = "IDEV_STD_RELEASES_ROOT"

// DefaultReleasesDir is the releases root inside the global directory.
const DefaultReleasesDir = "releases"

// ReleasesRoot returns the releases root and where it came from: an explicit
// flag wins over the environment, which wins over the global config file,
// which wins over <globalDir>/releases. An empty globalDir disables the
// default (the caller could not determine a home directory).
func ReleasesRoot(explicit string, getenv func(string) string, config map[string]string, globalDir string) (string, string, error) {
	root, source := explicit, "flag"
	if root == "" {
		root, source = getenv(ReleasesRootEnv), "env"
	}
	if root == "" {
		root, source = config["releases_root"], "config"
	}
	if root == "" && globalDir != "" {
		root, source = filepath.Join(globalDir, DefaultReleasesDir), "default"
	}
	if root == "" {
		return "", "", newError(CodeReleasesRootMissing,
			"%s is not set, --releases-root was not given and the config has no releases_root (idevstd config set releases_root=<dir>)", ReleasesRootEnv)
	}
	root = filepath.Clean(root)
	if !filepath.IsAbs(root) {
		return "", "", newError(CodeReleasesRootMissing, "releases root must be an absolute path: %s", root)
	}
	return root, source, nil
}

// ReleaseDir returns <root>/<release> and requires it to be an existing
// directory. Identity of that directory is verified later by the release's
// own Locator, never here.
func ReleaseDir(root, release string) (string, error) {
	if !IsStrictSemver(release) {
		return "", newError(CodeReleaseDirMissing, "release %q is not a strict SemVer", release)
	}
	dir := filepath.Join(root, release)
	info, err := os.Stat(dir)
	if err != nil || !info.IsDir() {
		return "", newError(CodeReleaseDirMissing, "release directory not found: %s", dir)
	}
	return dir, nil
}
