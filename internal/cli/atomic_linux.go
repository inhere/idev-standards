//go:build linux && (amd64 || arm64)

package cli

import (
	"errors"
	"fmt"
	"syscall"
	"unsafe"
)

// renameCreateNew renames src to a new dst in the same parent without ever
// replacing dst (renameat2 with RENAME_NOREPLACE), like the promotion's
// native_atomic_publish. There is no fallback to a plain rename.
func renameCreateNew(src, dst string) error {
	from, err := syscall.BytePtrFromString(src)
	if err != nil {
		return err
	}
	to, err := syscall.BytePtrFromString(dst)
	if err != nil {
		return err
	}
	const renameNoReplace = 1
	atFDCWD := -100
	_, _, errno := syscall.Syscall6(sysRenameat2,
		uintptr(atFDCWD), uintptr(unsafe.Pointer(from)), uintptr(atFDCWD), uintptr(unsafe.Pointer(to)), renameNoReplace, 0)
	if errno == 0 {
		return nil
	}
	if errors.Is(errno, syscall.EEXIST) {
		return fmt.Errorf("probe target unexpectedly exists: %w", errno)
	}
	return fmt.Errorf("renameat2(RENAME_NOREPLACE) failed: %w", errno)
}
