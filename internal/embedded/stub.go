//go:build !idevstd_embedded

package embedded

// Get reports that this binary was built without an embedded runtime.
func Get() ([]byte, Meta, bool) { return nil, Meta{}, false }
