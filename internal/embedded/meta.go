package embedded

// Meta describes the embedded runtime bundle (bundle.json).
type Meta struct {
	Release      string `json:"release"`
	Revision     string `json:"revision"`
	BundleSHA256 string `json:"bundle_sha256"`
}
