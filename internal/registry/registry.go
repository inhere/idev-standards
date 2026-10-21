// Package registry keeps the per-machine table of bound workspaces,
// <global idevstd dir>/workspaces.json. It records only where a workspace is
// and when it was registered or last used; the pin of a workspace is always
// read live from its own standards.json, never cached here.
package registry

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path"
	"path/filepath"
	"regexp"
	"runtime"
	"sort"
	"strings"
	"time"

	"github.com/inhere/idev-standards/internal/fetch"
	"github.com/inhere/idev-standards/internal/route"
)

// FileName is the registry file inside the global idevstd directory.
const FileName = "workspaces.json"

// Version is the only supported table version.
const Version = 1

// lockName is the name part of the registry lock (kind workspaces).
const lockName = "registry"

// ErrNotCorrupt is returned by Rebuild when the file is missing or valid.
var ErrNotCorrupt = errors.New("the workspace registry is not corrupt")

// Entry is one registered workspace.
type Entry struct {
	Path       string `json:"path"`
	AddedAt    string `json:"added_at"`
	LastUsedAt string `json:"last_used_at"`
}

// Table is the content of workspaces.json.
type Table struct {
	Version    int     `json:"version"`
	Workspaces []Entry `json:"workspaces"`
}

// Store reads and writes the registry under Dir. Client supplies the file
// lock; Now and GOOS exist for tests.
type Store struct {
	Dir    string
	Client *fetch.Client
	Now    func() time.Time
	GOOS   string // zero means runtime.GOOS
}

var driveOnlyRe = regexp.MustCompile(`^[A-Za-z]:$`)

// NormalizePath cleans p the way the registry stores it: Clean, and on
// Windows forward slashes only. It does not make the path absolute.
func NormalizePath(goos, p string) string {
	if goos != "windows" {
		return path.Clean(p)
	}
	text := strings.ReplaceAll(p, "\\", "/")
	unc := strings.HasPrefix(text, "//")
	out := path.Clean(text)
	if unc && !strings.HasPrefix(out, "//") {
		out = "/" + out
	}
	if driveOnlyRe.MatchString(out) {
		out += "/"
	}
	return out
}

// Key is the form two paths are compared in: normalized, and on Windows
// lower-cased.
func Key(goos, p string) string {
	n := NormalizePath(goos, p)
	if goos == "windows" {
		return strings.ToLower(n)
	}
	return n
}

// Key is the comparison form of p for this store's platform.
func (s *Store) Key(p string) string { return Key(s.goos(), p) }

func (s *Store) goos() string {
	if s.GOOS != "" {
		return s.GOOS
	}
	return runtime.GOOS
}

func (s *Store) now() string {
	now := time.Now
	if s.Now != nil {
		now = s.Now
	}
	return now().UTC().Format("2006-01-02T15:04:05Z")
}

// FilePath is the registry file.
func (s *Store) FilePath() string { return filepath.Join(s.Dir, FileName) }

// Normalize makes dir absolute and normalizes it for storage.
func (s *Store) Normalize(dir string) (string, error) {
	abs, err := filepath.Abs(dir)
	if err != nil {
		return "", fmt.Errorf("cannot resolve %q: %w", dir, err)
	}
	return NormalizePath(s.goos(), abs), nil
}

func (s *Store) invalid(format string, args ...any) *route.Error {
	return &route.Error{Code: route.CodeWorkspacesInvalid,
		Message: fmt.Sprintf("%s: %s", s.FilePath(), fmt.Sprintf(format, args...))}
}

// Load reads the table without taking the lock and without creating the file;
// a missing file is an empty table.
func (s *Store) Load() (*Table, error) {
	raw, err := os.ReadFile(s.FilePath())
	if errors.Is(err, os.ErrNotExist) {
		return &Table{Version: Version, Workspaces: []Entry{}}, nil
	}
	if err != nil {
		return nil, &route.Error{Code: route.CodeWorkspacesInvalid,
			Message: fmt.Sprintf("cannot read %s: %v", s.FilePath(), err)}
	}
	return s.parse(raw)
}

func (s *Store) parse(raw []byte) (*Table, error) {
	var t Table
	if err := json.Unmarshal(raw, &t); err != nil {
		return nil, s.invalid("not valid JSON: %v", err)
	}
	if t.Version != Version {
		return nil, s.invalid("unsupported version %d", t.Version)
	}
	for _, e := range t.Workspaces {
		if e.Path == "" {
			return nil, s.invalid("an entry has no path")
		}
	}
	if t.Workspaces == nil {
		t.Workspaces = []Entry{}
	}
	return &t, nil
}

// Update runs fn on the table inside the registry lock and writes the result
// when fn reports a change (read-modify-write, temp file then rename).
func (s *Store) Update(fn func(t *Table) bool) error {
	unlock, lockErr := s.Client.Lock(fetch.KindWorkspaces, lockName)
	if lockErr != nil {
		return lockErr
	}
	defer unlock()
	t, err := s.Load()
	if err != nil {
		return err
	}
	if !fn(t) {
		return nil
	}
	return s.save(t)
}

func (s *Store) save(t *Table) error {
	sort.SliceStable(t.Workspaces, func(i, j int) bool { return t.Workspaces[i].Path < t.Workspaces[j].Path })
	raw, err := json.MarshalIndent(t, "", "  ")
	if err != nil {
		return err
	}
	return writeAtomic(s.FilePath(), append(raw, '\n'))
}

// writeAtomic writes data to a temp file next to target, then renames it.
func writeAtomic(target string, data []byte) error {
	if err := os.MkdirAll(filepath.Dir(target), 0o755); err != nil {
		return fmt.Errorf("cannot create %s: %w", filepath.Dir(target), err)
	}
	f, err := os.CreateTemp(filepath.Dir(target), FileName+".tmp-*")
	if err != nil {
		return fmt.Errorf("cannot write %s: %w", target, err)
	}
	tmp := f.Name()
	_, werr := f.Write(data)
	if serr := f.Sync(); werr == nil {
		werr = serr
	}
	if cerr := f.Close(); werr == nil {
		werr = cerr
	}
	if werr != nil {
		os.Remove(tmp)
		return fmt.Errorf("cannot write %s: %w", target, werr)
	}
	if err := os.Rename(tmp, target); err != nil {
		os.Remove(tmp)
		return fmt.Errorf("cannot replace %s: %w", target, err)
	}
	return nil
}

// Add registers the directories; one already registered only gets a new
// last_used_at. It returns the normalized paths that were newly added.
func (s *Store) Add(dirs ...string) ([]string, error) {
	norm := make([]string, 0, len(dirs))
	for _, d := range dirs {
		n, err := s.Normalize(d)
		if err != nil {
			return nil, err
		}
		norm = append(norm, n)
	}
	var added []string
	err := s.Update(func(t *Table) bool {
		stamp := s.now()
		for _, n := range norm {
			if i := s.index(t, n); i >= 0 {
				t.Workspaces[i].LastUsedAt = stamp
				continue
			}
			t.Workspaces = append(t.Workspaces, Entry{Path: n, AddedAt: stamp, LastUsedAt: stamp})
			added = append(added, n)
		}
		return len(norm) > 0
	})
	return added, err
}

// Remove unregisters the directories and returns the stored paths removed.
func (s *Store) Remove(dirs ...string) ([]string, error) {
	norm := make([]string, 0, len(dirs))
	for _, d := range dirs {
		n, err := s.Normalize(d)
		if err != nil {
			return nil, err
		}
		norm = append(norm, n)
	}
	return s.RemoveStored(norm...)
}

// RemoveStored unregisters entries by their stored path, as listed by Load;
// unlike Remove it does not resolve the paths against this machine, so entries
// of another platform (or deleted directories) can still be pruned.
func (s *Store) RemoveStored(paths ...string) ([]string, error) {
	keys := map[string]bool{}
	for _, p := range paths {
		keys[Key(s.goos(), p)] = true
	}
	var removed []string
	err := s.Update(func(t *Table) bool {
		kept := t.Workspaces[:0:0]
		for _, e := range t.Workspaces {
			if keys[Key(s.goos(), e.Path)] {
				removed = append(removed, e.Path)
				continue
			}
			kept = append(kept, e)
		}
		t.Workspaces = kept
		return len(removed) > 0
	})
	return removed, err
}

// Has reports whether the normalized path is registered in t.
func (s *Store) Has(t *Table, normalized string) bool { return s.index(t, normalized) >= 0 }

func (s *Store) index(t *Table, normalized string) int {
	want := Key(s.goos(), normalized)
	for i, e := range t.Workspaces {
		if Key(s.goos(), e.Path) == want {
			return i
		}
	}
	return -1
}

// Rebuild backs a corrupt file up as workspaces.json.bad-<UTC time> and writes
// an empty table. It refuses (ErrNotCorrupt) when the file is missing or valid.
func (s *Store) Rebuild() (string, error) {
	unlock, lockErr := s.Client.Lock(fetch.KindWorkspaces, lockName)
	if lockErr != nil {
		return "", lockErr
	}
	defer unlock()
	raw, err := os.ReadFile(s.FilePath())
	if errors.Is(err, os.ErrNotExist) {
		return "", ErrNotCorrupt
	}
	if err == nil {
		if _, perr := s.parse(raw); perr == nil {
			return "", ErrNotCorrupt
		}
	}
	backup := s.FilePath() + ".bad-" + time.Now().UTC().Format("20060102T150405Z")
	if err := os.Rename(s.FilePath(), backup); err != nil {
		return "", fmt.Errorf("cannot back up %s: %w", s.FilePath(), err)
	}
	if err := s.save(&Table{Version: Version, Workspaces: []Entry{}}); err != nil {
		return "", err
	}
	return backup, nil
}
