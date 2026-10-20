package route

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
)

// ConfigEnv optionally overrides the config file location (tests, CI).
const ConfigEnv = "IDEV_STD_CONFIG"

// HomeEnv overrides the global idevstd directory (default ~/.idevstd on every
// platform). Config, the default releases root and caches live under it.
const HomeEnv = "IDEV_STD_HOME"

// HomeDirName is the default global directory name under the user's home.
const HomeDirName = ".idevstd"

// ConfigFileName is the config file inside the global directory.
const ConfigFileName = "config.json"

// ConfigKeys are the scalar keys the global config may carry. Each one
// mirrors an environment variable and always loses to it.
var ConfigKeys = map[string]string{
	"releases_root":   ReleasesRootEnv,
	"python":          PythonEnv,
	"default_release": DefaultReleaseEnv,
}

// CoreSourceKey names the Git URL that non-embedded core releases come from.
const CoreSourceKey = "core.source"

var packSourceKeyRe = regexp.MustCompile(`^packs\.([a-z][a-z0-9-]*)\.source$`)

// PackSourceKey returns the flattened config key for a rule pack's Git URL.
func PackSourceKey(name string) string { return "packs." + name + ".source" }

// IsConfigKey reports whether key may appear in the (flattened) config.
func IsConfigKey(key string) bool {
	if _, ok := ConfigKeys[key]; ok {
		return true
	}
	return key == CoreSourceKey || packSourceKeyRe.MatchString(key)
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

// Home returns the global idevstd directory: IDEV_STD_HOME, else ~/.idevstd.
func Home(getenv func(string) string, home func() (string, error)) (string, error) {
	if explicit := getenv(HomeEnv); explicit != "" {
		explicit = filepath.Clean(explicit)
		if !filepath.IsAbs(explicit) {
			return "", newError(CodeConfigInvalid, "%s must be an absolute path: %s", HomeEnv, explicit)
		}
		return explicit, nil
	}
	dir, err := home()
	if err != nil || dir == "" {
		return "", newError(CodeReleasesRootMissing, "cannot determine the home directory: %v", err)
	}
	return filepath.Join(dir, HomeDirName), nil
}

// ConfigLocation says where the config is written and where it was read.
type ConfigLocation struct {
	Path     string // the file every write goes to
	ReadFrom string // the file the current values came from ("" = none)
	Legacy   string // the pre-E4 location (~/.config/idev-std/config.json)
}

// LocateConfig resolves the config file. IDEV_STD_CONFIG names one file for
// both reading and writing. Otherwise <home>/config.json is used, and while it
// does not exist the legacy ~/.config/idev-std/config.json is read (never
// written); the first write then carries the legacy values over.
func LocateConfig(getenv func(string) string, home func() (string, error)) (ConfigLocation, error) {
	if explicit := getenv(ConfigEnv); explicit != "" {
		path := filepath.Clean(explicit)
		return ConfigLocation{Path: path, ReadFrom: existing(path)}, nil
	}
	globalDir, err := Home(getenv, home)
	if err != nil {
		return ConfigLocation{}, err
	}
	loc := ConfigLocation{Path: filepath.Join(globalDir, ConfigFileName)}
	if userHome, hErr := home(); hErr == nil && userHome != "" {
		loc.Legacy = filepath.Join(userHome, ".config", "idev-std", "config.json")
	}
	loc.ReadFrom = existing(loc.Path)
	if loc.ReadFrom == "" && loc.Legacy != "" {
		loc.ReadFrom = existing(loc.Legacy)
	}
	return loc, nil
}

func existing(path string) string {
	if info, err := os.Stat(path); err == nil && !info.IsDir() {
		return path
	}
	return ""
}

// LoadConfig reads the config file into flattened keys ("packs.<n>.source").
// A missing file is an empty config; an unreadable or malformed file is an
// error so that a typo never silently disables the setting.
func LoadConfig(path string) (map[string]string, error) {
	values := map[string]string{}
	if path == "" {
		return values, nil
	}
	raw, err := os.ReadFile(path)
	if errors.Is(err, os.ErrNotExist) {
		return values, nil
	}
	if err != nil {
		return nil, newError(CodeConfigInvalid, "cannot read config %s: %v", path, err)
	}
	var doc map[string]json.RawMessage
	if err := json.Unmarshal(raw, &doc); err != nil {
		return nil, newError(CodeConfigInvalid, "config %s is not a JSON object: %v", path, err)
	}
	invalid := func(format string, args ...any) error {
		return newError(CodeConfigInvalid, "config %s: "+format, append([]any{path}, args...)...)
	}
	for key, value := range doc {
		switch key {
		case "core":
			var core map[string]string
			if err := json.Unmarshal(value, &core); err != nil {
				return nil, invalid("core must be an object of strings: %v", err)
			}
			for sub, v := range core {
				if sub != "source" {
					return nil, invalid("unknown key core.%s", sub)
				}
				values[CoreSourceKey] = v
			}
		case "packs":
			var packs map[string]map[string]string
			if err := json.Unmarshal(value, &packs); err != nil {
				return nil, invalid("packs must map pack names to objects of strings: %v", err)
			}
			for name, entry := range packs {
				for sub, v := range entry {
					flat := "packs." + name + "." + sub
					if !packSourceKeyRe.MatchString(flat) {
						return nil, invalid("unknown key %s", flat)
					}
					values[flat] = v
				}
			}
		default:
			if _, ok := ConfigKeys[key]; !ok {
				return nil, invalid("unknown key %q", key)
			}
			var s string
			if err := json.Unmarshal(value, &s); err != nil {
				return nil, invalid("%s must be a string", key)
			}
			values[key] = s
		}
	}
	return values, nil
}

// SaveConfig writes the flattened values back as nested JSON with stable key
// order (encoding/json sorts map keys).
func SaveConfig(path string, values map[string]string) error {
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		return newError(CodeConfigInvalid, "cannot create config directory: %v", err)
	}
	doc := map[string]any{}
	packs := map[string]map[string]string{}
	keys := make([]string, 0, len(values))
	for k := range values {
		keys = append(keys, k)
	}
	sort.Strings(keys)
	for _, k := range keys {
		v := values[k]
		switch {
		case k == CoreSourceKey:
			doc["core"] = map[string]string{"source": v}
		case packSourceKeyRe.MatchString(k):
			name := packSourceKeyRe.FindStringSubmatch(k)[1]
			if packs[name] == nil {
				packs[name] = map[string]string{}
			}
			packs[name]["source"] = v
		default:
			doc[k] = v
		}
	}
	if len(packs) > 0 {
		doc["packs"] = packs
	}
	raw, err := json.MarshalIndent(doc, "", "  ")
	if err != nil {
		return err
	}
	return os.WriteFile(path, append(raw, '\n'), 0o644)
}

// PackNames lists the pack names registered in the config, sorted.
func PackNames(values map[string]string) []string {
	var names []string
	for k := range values {
		if m := packSourceKeyRe.FindStringSubmatch(k); m != nil {
			names = append(names, m[1])
		}
	}
	sort.Strings(names)
	return names
}

// ValidateConfigValue checks a key/value pair before it is stored.
func ValidateConfigValue(key, value string) error {
	if !IsConfigKey(key) {
		return newError(CodeConfigInvalid,
			"unknown config key %q (allowed: releases_root, python, default_release, core.source, packs.<name>.source)", key)
	}
	if value == "" {
		return newError(CodeConfigInvalid, "config value for %s must not be empty", key)
	}
	if key == "releases_root" && !filepath.IsAbs(value) {
		return newError(CodeConfigInvalid, "releases_root must be an absolute path: %s", value)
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
