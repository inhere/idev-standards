//go:build windows

package cli

import (
	"io/fs"
	"syscall"
)

func isReparsePoint(fi fs.FileInfo) bool {
	if data, ok := fi.Sys().(*syscall.Win32FileAttributeData); ok && data != nil {
		return data.FileAttributes&syscall.FILE_ATTRIBUTE_REPARSE_POINT != 0
	}
	return false
}
