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
// platform). Config, the default runtime root and caches live under it.
const HomeEnv = "IDEV_STD_HOME"

// HomeDirName is the default global directory name under the user's home.
const HomeDirName = ".idevstd"

// ConfigFileName is the config file inside the global directory.
const ConfigFileName = "config.json"

// ConfigKeys are the scalar keys the global config may carry. Each one
// mirrors an environment variable and always loses to it.
var ConfigKeys = map[string]string{
	"runtime_root": RuntimeRootEnv,
	"python":       PythonEnv,
}

// CoreSourceKey names the Git URL that core updates come from.
const CoreSourceKey = "core.source"

// SkillsTargetsKey names the optional comma-separated list of Agent skill
// targets; in config.json it is stored as the array `skills.targets`.
const SkillsTargetsKey = "skills.targets"

// legacyConfigKeys are the removed pre-2.0 keys. LoadConfig ignores them and
// LegacyConfigKeys reports them so `idevstd check` can warn once.
var legacyConfigKeys = []string{"default_release", "releases_root"}

func isLegacyConfigKey(key string) bool {
	for _, k := range legacyConfigKeys {
		if key == k {
			return true
		}
	}
	return false
}

var packSourceKeyRe = regexp.MustCompile(`^packs\.([a-z][a-z0-9-]*)\.source$`)

// PackSourceKey returns the flattened config key for a rule pack's Git URL.
func PackSourceKey(name string) string { return "packs." + name + ".source" }

// IsConfigKey reports whether key may appear in the (flattened) config.
func IsConfigKey(key string) bool {
	if _, ok := ConfigKeys[key]; ok {
		return true
	}
	return key == CoreSourceKey || key == SkillsTargetsKey || packSourceKeyRe.MatchString(key)
}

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
		return "", newError(CodeConfigInvalid, "cannot determine the home directory: %v", err)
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
// error so that a typo never silently disables the setting. The removed
// pre-2.0 keys are ignored here and reported by LegacyConfigKeys.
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
		case "skills":
			var skills map[string]json.RawMessage
			if err := json.Unmarshal(value, &skills); err != nil {
				return nil, invalid("skills must be an object: %v", err)
			}
			for sub, subValue := range skills {
				if sub != "targets" {
					return nil, invalid("unknown key skills.%s", sub)
				}
				var targets []string
				if err := json.Unmarshal(subValue, &targets); err != nil {
					return nil, invalid("skills.targets must be an array of strings: %v", err)
				}
				if len(targets) == 0 {
					return nil, invalid("skills.targets must not be empty")
				}
				clean := make([]string, 0, len(targets))
				for _, target := range targets {
					target = strings.TrimSpace(target)
					if target == "" {
						return nil, invalid("skills.targets must not contain empty entries")
					}
					clean = append(clean, target)
				}
				values[SkillsTargetsKey] = strings.Join(clean, ",")
			}
		default:
			if isLegacyConfigKey(key) {
				continue
			}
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

// LegacyConfigKeys reports which removed pre-2.0 keys are still present in the
// config file, sorted. LoadConfig ignores them; `idevstd check` reports them as
// a one-time warning. A missing or empty path reports none.
func LegacyConfigKeys(path string) ([]string, error) {
	if path == "" {
		return nil, nil
	}
	raw, err := os.ReadFile(path)
	if errors.Is(err, os.ErrNotExist) {
		return nil, nil
	}
	if err != nil {
		return nil, newError(CodeConfigInvalid, "cannot read config %s: %v", path, err)
	}
	var doc map[string]json.RawMessage
	if err := json.Unmarshal(raw, &doc); err != nil {
		return nil, newError(CodeConfigInvalid, "config %s is not a JSON object: %v", path, err)
	}
	var found []string
	for _, key := range legacyConfigKeys {
		if _, ok := doc[key]; ok {
			found = append(found, key)
		}
	}
	sort.Strings(found)
	return found, nil
}

// SaveConfig writes the flattened values back as nested JSON with stable key
// order (encoding/json sorts map keys). `skills.targets` is stored as the
// array `skills.targets` after trimming and de-duplicating.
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
		case k == SkillsTargetsKey:
			if targets := splitSkillTargets(v); len(targets) > 0 {
				doc["skills"] = map[string][]string{"targets": targets}
			}
		case packSourceKeyRe.MatchString(k):
			name := packSourceKeyRe.FindStringSubmatch(k)[1]
			if packs[name] == nil {
				packs[name] = map[string]string{}
			}
			packs[name]["source"] = v
		case isLegacyConfigKey(k):
			continue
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

// SkillTargets returns the configured Agent skill targets ordered as written,
// without empty entries or duplicates.
func SkillTargets(values map[string]string) []string {
	return splitSkillTargets(values[SkillsTargetsKey])
}

func splitSkillTargets(raw string) []string {
	var targets []string
	seen := map[string]bool{}
	for _, part := range strings.Split(raw, ",") {
		target := strings.TrimSpace(part)
		if target == "" || seen[target] {
			continue
		}
		seen[target] = true
		targets = append(targets, target)
	}
	return targets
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
	if isLegacyConfigKey(key) {
		return newError(CodeConfigInvalid,
			"config key %q was removed in idevstd 2.0 and can no longer be set (allowed: runtime_root, python, core.source, packs.<name>.source, skills.targets)", key)
	}
	if !IsConfigKey(key) {
		return newError(CodeConfigInvalid,
			"unknown config key %q (allowed: runtime_root, python, core.source, packs.<name>.source, skills.targets)", key)
	}
	if value == "" {
		return newError(CodeConfigInvalid, "config value for %s must not be empty", key)
	}
	switch key {
	case "runtime_root":
		if !filepath.IsAbs(value) {
			return newError(CodeConfigInvalid, "runtime_root must be an absolute path: %s", value)
		}
	case SkillsTargetsKey:
		for _, part := range strings.Split(value, ",") {
			if strings.TrimSpace(part) == "" {
				return newError(CodeConfigInvalid,
					"skills.targets must be a comma-separated list of non-empty targets: %q", value)
			}
		}
	}
	return nil
}
