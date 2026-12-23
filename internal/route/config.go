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

// SkipEnv toggles skipping loader commands (`load`, `resolve`, `probe`).
// `1`/`true` forces skip; `0`/`false` forces loading even when `skip_env_vars` matches.
const SkipEnv = "IDEV_STD_SKIP"

// SkipEnvVarsKey names the optional list of environment variable names whose
// presence (non-empty value) skips loader commands (`load`, `resolve`, `probe`).
// In config.json it is stored as the top-level string array `skip_env_vars`.
const SkipEnvVarsKey = "skip_env_vars"

var (
	packSourceKeyRe = regexp.MustCompile(`^packs\.([a-z][a-z0-9-]*)\.source$`)
	envVarNameRe    = regexp.MustCompile(`^[A-Za-z_][A-Za-z0-9_]*$`)
)

// PackSourceKey returns the flattened config key for a rule pack's Git URL.
func PackSourceKey(name string) string { return "packs." + name + ".source" }

// IsConfigKey reports whether key may appear in the (flattened) config.
func IsConfigKey(key string) bool {
	if _, ok := ConfigKeys[key]; ok {
		return true
	}
	return key == CoreSourceKey || key == SkillsTargetsKey || key == SkipEnvVarsKey || packSourceKeyRe.MatchString(key)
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
}

// LocateConfig resolves the config file. IDEV_STD_CONFIG names one file for
// both reading and writing; otherwise <home>/config.json is used.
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
	loc.ReadFrom = existing(loc.Path)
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
		case SkipEnvVarsKey:
			var names []string
			if err := json.Unmarshal(value, &names); err != nil {
				return nil, invalid("skip_env_vars must be an array of strings: %v", err)
			}
			if len(names) == 0 {
				return nil, invalid("skip_env_vars must not be empty")
			}
			clean := make([]string, 0, len(names))
			for _, name := range names {
				name = strings.TrimSpace(name)
				if !envVarNameRe.MatchString(name) {
					return nil, invalid("skip_env_vars contains invalid env var name %q", name)
				}
				clean = append(clean, name)
			}
			values[SkipEnvVarsKey] = strings.Join(clean, ",")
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
			if targets := splitList(v); len(targets) > 0 {
				doc["skills"] = map[string][]string{"targets": targets}
			}
		case k == SkipEnvVarsKey:
			if vars := splitList(v); len(vars) > 0 {
				doc[SkipEnvVarsKey] = vars
			}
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

// SkillTargets returns the configured Agent skill targets ordered as written,
// without empty entries or duplicates.
func SkillTargets(values map[string]string) []string {
	return splitList(values[SkillsTargetsKey])
}

// SkipEnvVars returns the configured environment variable names that trigger
// skipping loader commands, ordered as written without empty entries or duplicates.
func SkipEnvVars(values map[string]string) []string {
	return splitList(values[SkipEnvVarsKey])
}

// EvaluateSkipEnv checks only IDEV_STD_SKIP without consulting config.
// decided is true when IDEV_STD_SKIP explicitly forces skip (skip=true) or
// explicitly forces loading (skip=false).
func EvaluateSkipEnv(getenv func(string) string) (decided bool, skip bool, reason string) {
	if getenv == nil {
		return false, false, ""
	}
	raw := strings.TrimSpace(getenv(SkipEnv))
	switch strings.ToLower(raw) {
	case "0", "false", "no", "off":
		return true, false, ""
	case "1", "true", "yes", "on":
		return true, true, SkipEnv + "=" + raw
	default:
		return false, false, ""
	}
}

// EvaluateSkip reports whether loader commands (`load`, `resolve`, `probe`)
// should be skipped for the current process environment and global config.
// Precedence: IDEV_STD_SKIP=0/false (force load) > IDEV_STD_SKIP=1/true (skip) >
// any non-empty env var listed in config `skip_env_vars`.
func EvaluateSkip(getenv func(string) string, config map[string]string) (bool, string) {
	if decided, skip, reason := EvaluateSkipEnv(getenv); decided {
		return skip, reason
	}
	if getenv == nil {
		return false, ""
	}
	for _, name := range SkipEnvVars(config) {
		if strings.TrimSpace(getenv(name)) != "" {
			return true, "env:" + name
		}
	}
	return false, ""
}

func splitList(raw string) []string {
	var items []string
	seen := map[string]bool{}
	for _, part := range strings.Split(raw, ",") {
		item := strings.TrimSpace(part)
		if item == "" || seen[item] {
			continue
		}
		seen[item] = true
		items = append(items, item)
	}
	return items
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
			"unknown config key %q (allowed: runtime_root, python, core.source, packs.<name>.source, skills.targets, skip_env_vars)", key)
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
	case SkipEnvVarsKey:
		for _, part := range strings.Split(value, ",") {
			name := strings.TrimSpace(part)
			if !envVarNameRe.MatchString(name) {
				return newError(CodeConfigInvalid,
					"skip_env_vars must be a comma-separated list of valid env var names: %q", value)
			}
		}
	}
	return nil
}
