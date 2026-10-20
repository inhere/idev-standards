//go:build windows

package cli

import (
	"fmt"
	"syscall"
	"unsafe"
)

var procMoveFileExW = syscall.NewLazyDLL("kernel32.dll").NewProc("MoveFileExW")

// renameCreateNew renames src to a new dst without replacing it: MoveFileExW
// with no flags fails when dst exists, like the promotion's native primitive.
func renameCreateNew(src, dst string) error {
	from, err := syscall.UTF16PtrFromString(src)
	if err != nil {
		return err
	}
	to, err := syscall.UTF16PtrFromString(dst)
	if err != nil {
		return err
	}
	r, _, callErr := procMoveFileExW.Call(uintptr(unsafe.Pointer(from)), uintptr(unsafe.Pointer(to)), 0)
	if r != 0 {
		return nil
	}
	return fmt.Errorf("MoveFileExW failed: %w", callErr)
}
