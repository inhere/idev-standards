//go:build linux && amd64

package cli

// sysRenameat2 is the renameat2 syscall number (absent from package syscall on amd64).
const sysRenameat2 = 316
