//go:build !windows

package cli

import "io/fs"

func isReparsePoint(fs.FileInfo) bool { return false }
