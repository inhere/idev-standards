package route

import (
	"os"
	"path/filepath"
)

// RuntimeRootEnv names the environment variable that points at the single
// installed runtime directory.
const RuntimeRootEnv = "IDEV_STD_RUNTIME_ROOT"

// PacksRootEnv names the environment variable that points at the rule pack
// root; its children are the <name> pack directories.
const PacksRootEnv = "IDEV_STD_PACKS_ROOT"

// ReleasesRootEnv names the legacy multi-version releases root variable. It is
// retained only so `idevstd check` can warn about a leftover setting.
const ReleasesRootEnv = "IDEV_STD_RELEASES_ROOT"

// DefaultRuntimeDir is the runtime directory inside the global idevstd dir.
const DefaultRuntimeDir = "runtime"

// DefaultPacksDir is the rule pack directory inside the global idevstd dir.
const DefaultPacksDir = "packs"

// ManifestName is the workspace manifest file.
const ManifestName = "standards.json"

// RuntimeRoot returns the single runtime root and where it came from: an
// explicit flag wins over the environment, which wins over the global config
// file, which wins over <globalDir>/runtime. An empty globalDir disables the
// default (the caller could not determine a home directory).
func RuntimeRoot(explicit string, getenv func(string) string, config map[string]string, globalDir string) (string, string, error) {
	root, source := explicit, "flag"
	if root == "" {
		root, source = getenv(RuntimeRootEnv), "env"
	}
	if root == "" {
		root, source = config["runtime_root"], "config"
	}
	if root == "" && globalDir != "" {
		root, source = filepath.Join(globalDir, DefaultRuntimeDir), "default"
	}
	if root == "" {
		return "", "", newError(CodeRuntimeMissing,
			"no runtime root: --runtime-root was not given, %s is not set and the config has no runtime_root (idevstd setup)", RuntimeRootEnv)
	}
	root = filepath.Clean(root)
	if !filepath.IsAbs(root) {
		return "", "", newError(CodeConfigInvalid, "runtime root must be an absolute path: %s", root)
	}
	return root, source, nil
}

// PacksRoot returns the rule pack root and where it came from: the
// environment wins over <globalDir>/packs.
func PacksRoot(getenv func(string) string, globalDir string) (string, string, error) {
	root, source := getenv(PacksRootEnv), "env"
	if root == "" && globalDir != "" {
		root, source = filepath.Join(globalDir, DefaultPacksDir), "default"
	}
	if root == "" {
		return "", "", newError(CodeConfigInvalid,
			"no packs root: %s is not set and the global directory is unknown", PacksRootEnv)
	}
	root = filepath.Clean(root)
	if !filepath.IsAbs(root) {
		return "", "", newError(CodeConfigInvalid, "packs root must be an absolute path: %s", root)
	}
	return root, source, nil
}

// FindManifest walks from start upwards and returns the first standards.json.
func FindManifest(start string) (string, error) {
	dir, err := filepath.Abs(start)
	if err != nil {
		return "", newError(CodeManifestNotFound, "cannot resolve workspace %q: %v", start, err)
	}
	for {
		candidate := filepath.Join(dir, ManifestName)
		if info, statErr := os.Stat(candidate); statErr == nil && !info.IsDir() {
			return candidate, nil
		}
		parent := filepath.Dir(dir)
		if parent == dir {
			return "", newError(CodeManifestNotFound, "no %s found at or above %s", ManifestName, start)
		}
		dir = parent
	}
}
