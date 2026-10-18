//go:build !idevstd_embedded

package embedded

import "testing"

func TestDefaultBuildHasNoEmbeddedRuntime(t *testing.T) {
	if b, m, ok := Get(); ok || b != nil || m != (Meta{}) {
		t.Fatalf("stub build must not report an embedded runtime: ok=%v meta=%+v", ok, m)
	}
}
