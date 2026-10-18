package route

import (
	"encoding/json"
	"os"
	"path/filepath"
	"regexp"
)

// ManifestName is the workspace manifest that pins one runtime release.
const ManifestName = "standards.json"

var semverRe = regexp.MustCompile(`^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$`)

// IsStrictSemver reports whether v is a bare <major>.<minor>.<patch>.
func IsStrictSemver(v string) bool { return semverRe.MatchString(v) }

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

// ReadPin returns the strict-SemVer standards_release from a manifest.
// Anything else (unreadable file, invalid JSON, missing or malformed pin) is
// reported as WORKSPACE_MANIFEST_NOT_FOUND per the design; the message says why.
func ReadPin(manifestPath string) (string, error) {
	raw, err := os.ReadFile(manifestPath)
	if err != nil {
		return "", newError(CodeManifestNotFound, "cannot read %s: %v", manifestPath, err)
	}
	var manifest struct {
		StandardsRelease *string `json:"standards_release"`
	}
	if err := json.Unmarshal(raw, &manifest); err != nil {
		return "", newError(CodeManifestNotFound, "%s is not valid JSON: %v", manifestPath, err)
	}
	if manifest.StandardsRelease == nil || !IsStrictSemver(*manifest.StandardsRelease) {
		return "", newError(CodeManifestNotFound, "%s has no strict-SemVer standards_release", manifestPath)
	}
	return *manifest.StandardsRelease, nil
}
