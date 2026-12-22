// Package route implements the routing steps of the idevstd binary: resolve
// the single runtime and rule pack roots, read the global config, find a
// Python interpreter, and dispatch to the runtime's own scripts. It owns
// exactly the stable error codes listed in the design and never interprets
// any runtime contract itself.
package route

import (
	"encoding/json"
	"fmt"
)

// Code is a stable idevstd routing error code.
type Code string

const (
	CodeManifestNotFound Code = "WORKSPACE_MANIFEST_NOT_FOUND"
	CodePythonNotFound   Code = "PYTHON_NOT_FOUND"
	CodeConfigInvalid    Code = "IDEV_STD_CONFIG_INVALID"

	// the single runtime directory is missing or incomplete
	CodeRuntimeMissing Code = "IDEV_STD_RUNTIME_MISSING"

	// skills installation and verification
	CodeSkillInstallConflict Code = "IDEV_STD_SKILL_INSTALL_CONFLICT"
	CodeSkillVerifyFailed    Code = "IDEV_STD_SKILL_VERIFY_FAILED"

	// rule pack and non-embedded core sources (fetch)
	CodePackSourceMissing  Code = "IDEV_STD_PACK_SOURCE_MISSING"
	CodePackSourceConflict Code = "IDEV_STD_PACK_SOURCE_CONFLICT"
	CodePackFetchFailed    Code = "IDEV_STD_PACK_FETCH_FAILED"
	CodePackTagMissing     Code = "IDEV_STD_PACK_TAG_MISSING"
	CodeCoreSourceMissing  Code = "IDEV_STD_CORE_SOURCE_MISSING"
	CodePackNotPinned      Code = "IDEV_STD_PACK_NOT_PINNED"

	// install failures that happen before the runtime can be verified.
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
	CodeRuntimeMissing:           "idevstd setup",
	CodePythonNotFound:           "idevstd config set python=<python 3.11+ executable>",
	CodeConfigInvalid:            "idevstd config list",
	CodeSkillInstallConflict:     "idevstd skills sync --force",
	CodeSkillVerifyFailed:        "idevstd skills sync",
	CodeInstallBundleUnavailable: "download an idevstd build with an embedded runtime",
	CodePackSourceMissing:        "idevstd pack add <git url>",
	CodeCoreSourceMissing:        "idevstd config set core.source=<git url>",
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
