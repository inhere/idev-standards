package route

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"sort"
	"strings"
)

// ConfigEnv optionally overrides the config file location (tests, CI).
const ConfigEnv = "IDEV_STD_CONFIG"

// ConfigKeys are the only keys the global config may carry. Each one mirrors
// an environment variable and always loses to it.
var ConfigKeys = map[string]string{
	"releases_root":   ReleasesRootEnv,
	"python":          PythonEnv,
	"default_release": DefaultReleaseEnv,
}

// DefaultReleaseEnv names the environment override for the release used when
// the working directory has no workspace pin.
const DefaultReleaseEnv = "IDEV_STD_DEFAULT_RELEASE"

// StableChannel is the default value of default_release. It is resolved
// through an explicit pointer file in the releases root, never by scanning
// for the highest version.
const StableChannel = "stable"

// StablePointerFile is the pointer that names the current stable release.
const StablePointerFile = "stable"

// ConfigPath returns ~/.config/idev-std/config.json (or IDEV_STD_CONFIG).
func ConfigPath(getenv func(string) string, home func() (string, error)) (string, error) {
	if explicit := getenv(ConfigEnv); explicit != "" {
		return filepath.Clean(explicit), nil
	}
	dir, err := home()
	if err != nil || dir == "" {
		return "", newError(CodeReleasesRootMissing, "cannot determine the home directory for the config file: %v", err)
	}
	return filepath.Join(dir, ".config", "idev-std", "config.json"), nil
}

// LoadConfig reads the config file. A missing file is an empty config; an
// unreadable or malformed file is an error so that a typo never silently
// disables the setting.
func LoadConfig(path string) (map[string]string, error) {
	raw, err := os.ReadFile(path)
	if errors.Is(err, os.ErrNotExist) {
		return map[string]string{}, nil
	}
	if err != nil {
		return nil, newError(CodeReleasesRootMissing, "cannot read config %s: %v", path, err)
	}
	var values map[string]string
	if err := json.Unmarshal(raw, &values); err != nil {
		return nil, newError(CodeReleasesRootMissing, "config %s is not a JSON object of strings: %v", path, err)
	}
	for key := range values {
		if _, ok := ConfigKeys[key]; !ok {
			return nil, newError(CodeReleasesRootMissing, "config %s has unknown key %q", path, key)
		}
	}
	return values, nil
}

// SaveConfig writes the config file with stable key order.
func SaveConfig(path string, values map[string]string) error {
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		return newError(CodeReleasesRootMissing, "cannot create config directory: %v", err)
	}
	keys := make([]string, 0, len(values))
	for k := range values {
		keys = append(keys, k)
	}
	sort.Strings(keys)
	ordered := make(map[string]string, len(values))
	for _, k := range keys {
		ordered[k] = values[k]
	}
	raw, err := json.MarshalIndent(ordered, "", "  ")
	if err != nil {
		return err
	}
	return os.WriteFile(path, append(raw, '\n'), 0o644)
}

// ValidateConfigValue checks a key/value pair before it is stored.
func ValidateConfigValue(key, value string) error {
	if _, ok := ConfigKeys[key]; !ok {
		return newError(CodeReleasesRootMissing, "unknown config key %q (allowed: releases_root, python)", key)
	}
	if value == "" {
		return newError(CodeReleasesRootMissing, "config value for %s must not be empty", key)
	}
	if key == "releases_root" && !filepath.IsAbs(value) {
		return newError(CodeReleasesRootMissing, "releases_root must be an absolute path: %s", value)
	}
	if key == "default_release" && value != StableChannel && !IsStrictSemver(value) {
		return newError(CodeDefaultReleaseUnresolved,
			"default_release must be %q or a strict SemVer, got %q", StableChannel, value)
	}
	return nil
}

// DefaultRelease resolves the release to use when no workspace pin applies.
// Precedence mirrors the rest of the binary: environment over config, with a
// built-in default of the stable channel. The channel itself is resolved from
// an explicit pointer file so no version scanning ever happens.
func DefaultRelease(root string, getenv func(string) string, config map[string]string) (string, string, error) {
	value, source := getenv(DefaultReleaseEnv), "env"
	if value == "" {
		value, source = config["default_release"], "config"
	}
	if value == "" {
		value, source = StableChannel, "builtin"
	}
	if value != StableChannel {
		if !IsStrictSemver(value) {
			return "", "", newError(CodeDefaultReleaseUnresolved,
				"default_release %q is not a strict SemVer", value)
		}
		return value, source, nil
	}
	pointer := filepath.Join(root, StablePointerFile)
	raw, err := os.ReadFile(pointer)
	if err != nil {
		return "", "", newError(CodeDefaultReleaseUnresolved,
			"no workspace pin and the stable pointer %s is unreadable (%v); set an explicit version with idevstd config set default_release=<semver>",
			pointer, err)
	}
	release := strings.TrimSpace(string(raw))
	if !IsStrictSemver(release) {
		return "", "", newError(CodeDefaultReleaseUnresolved,
			"stable pointer %s must hold a single strict SemVer, got %q", pointer, release)
	}
	return release, source + "+stable", nil
}
