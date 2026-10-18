//go:build idevstd_embedded

// Package embedded carries the single runtime release bundle that a
// `--bundle-tag` build compiles into the binary. build.sh/build.ps1 write
// runtime.bundle and bundle.json next to this file before building with
// `-tags idevstd_embedded`; both files are git-ignored.
package embedded

import (
	_ "embed"
	"encoding/json"
)

//go:embed runtime.bundle
var bundle []byte

//go:embed bundle.json
var metaJSON []byte

// Get returns the embedded bundle and its metadata. ok is false when the
// metadata cannot be decoded or is incomplete.
func Get() ([]byte, Meta, bool) {
	var m Meta
	if err := json.Unmarshal(metaJSON, &m); err != nil {
		return nil, Meta{}, false
	}
	if m.Release == "" || m.Revision == "" || m.BundleSHA256 == "" {
		return nil, Meta{}, false
	}
	return bundle, m, true
}
