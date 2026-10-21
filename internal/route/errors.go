// Package route implements the four routing steps of the idevstd binary:
// locate the releases root, read the workspace pin, find a Python
// interpreter, and dispatch to the selected release's own scripts. It owns
// exactly the stable error codes listed in the design (GW-D06) and never
// interprets any release contract itself.
package route

import (
	"encoding/json"
	"fmt"
)

// Code is a stable idevstd routing error code.
type Code string

const (
	CodeReleasesRootMissing      Code = "IDEV_STD_RELEASES_ROOT_MISSING"
	CodeManifestNotFound         Code = "WORKSPACE_MANIFEST_NOT_FOUND"
	CodeReleaseDirMissing        Code = "RELEASE_DIR_MISSING"
	CodePythonNotFound           Code = "PYTHON_NOT_FOUND"
	CodeLocatorDispatchFailed    Code = "LOCATOR_DISPATCH_FAILED"
	CodeReleaseOverrideRejected  Code = "RELEASE_OVERRIDE_REJECTED"
	CodeDefaultReleaseUnresolved Code = "DEFAULT_RELEASE_UNRESOLVED"
	CodeConfigInvalid            Code = "IDEV_STD_CONFIG_INVALID"
	CodeWorkspacesInvalid        Code = "IDEV_STD_WORKSPACES_INVALID"

	// rule pack and non-embedded core sources (fetch)
	CodePackSourceMissing  Code = "IDEV_STD_PACK_SOURCE_MISSING"
	CodePackSourceConflict Code = "IDEV_STD_PACK_SOURCE_CONFLICT"
	CodePackFetchFailed    Code = "IDEV_STD_PACK_FETCH_FAILED"
	CodePackTagMissing     Code = "IDEV_STD_PACK_TAG_MISSING"
	CodePackTagMoved       Code = "IDEV_STD_PACK_TAG_MOVED"
	CodeCoreSourceMissing  Code = "IDEV_STD_CORE_SOURCE_MISSING"
	CodeCoreCapability     Code = "IDEV_STD_CORE_CAPABILITY_MISSING"
	CodePackNotPinned      Code = "IDEV_STD_PACK_NOT_PINNED"
	CodeRevisionMismatch   Code = "IDEV_STD_REVISION_MISMATCH"

	// the releases root cannot take a promoted release from this process
	CodeHostExecutionRequired Code = "IDEV_STD_HOST_EXECUTION_REQUIRED"

	// install failures that happen before the embedded release's own
	// promotion runs; promotion errors are passed through untouched.
	CodeInstallBundleUnavailable Code = "INSTALL_BUNDLE_UNAVAILABLE"
	CodeInstallBundleCorrupt     Code = "INSTALL_BUNDLE_CORRUPT"
	CodeInstallStagingFailed     Code = "INSTALL_STAGING_FAILED"
)

// ExitError is the process exit code for every Go-owned routing error.
// Target scripts' exit codes are passed through untouched.
const ExitError = 3

// Error is a routing failure that is reported as one JSON line on stdout.
// Next is the single recovery command shown to the user; when empty the
// code's default recovery (if any) is used.
type Error struct {
	Code    Code   `json:"error"`
	Message string `json:"message"`
	Next    string `json:"next,omitempty"`
}

// defaultNext is the one recovery action for codes that have a fixed one.
var defaultNext = map[Code]string{
	CodeReleasesRootMissing:      "idevstd config set releases_root=<absolute dir>",
	CodeReleaseDirMissing:        "idevstd sync",
	CodeDefaultReleaseUnresolved: "idevstd setup",
	CodePythonNotFound:           "idevstd config set python=<python 3.11+ executable>",
	CodeConfigInvalid:            "idevstd config list",
	CodeWorkspacesInvalid:        "idevstd workspaces prune --rebuild",
	CodeInstallBundleUnavailable: "download an idevstd build with an embedded runtime",
	CodePackSourceMissing:        "idevstd pack add <git url>",
	CodeCoreSourceMissing:        "idevstd config set core.source=<git url>",
	CodeCoreCapability:           "idevstd upgrade",
	CodePackNotPinned:            "idevstd pack use <pack>:<profile>",
}

func (e *Error) Error() string { return fmt.Sprintf("%s: %s", e.Code, e.Message) }

// NextCommand is the recovery command: the explicit Next, else the code's default.
func (e *Error) NextCommand() string {
	if e.Next != "" {
		return e.Next
	}
	return defaultNext[e.Code]
}

// JSON renders the error as the single-line payload the contract promises.
func (e *Error) JSON() string {
	out := *e
	if out.Next == "" {
		out.Next = defaultNext[out.Code]
	}
	b, _ := json.Marshal(out)
	return string(b)
}

func newError(code Code, format string, args ...any) *Error {
	return &Error{Code: code, Message: fmt.Sprintf(format, args...)}
}
