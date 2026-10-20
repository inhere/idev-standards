//go:build !windows && !(linux && (amd64 || arm64))

package cli

import "errors"

// renameCreateNew has no native create-new rename on this platform; the
// promotion cannot create releases here either, so the probe reports it.
func renameCreateNew(src, dst string) error {
	return errors.New("native create-new rename is unsupported on this platform")
}
