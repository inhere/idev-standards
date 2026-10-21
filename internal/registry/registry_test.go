package registry

import (
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/inhere/idev-standards/internal/fetch"
	"github.com/inhere/idev-standards/internal/route"
)

func newStore(t *testing.T) *Store {
	t.Helper()
	dir := t.TempDir()
	return &Store{Dir: dir, Client: &fetch.Client{Home: dir, LockWait: 10 * time.Second}}
}

func TestMissingFileIsEmptyAndLoadDoesNotCreateIt(t *testing.T) {
	s := newStore(t)
	tab, err := s.Load()
	if err != nil || len(tab.Workspaces) != 0 || tab.Version != Version {
		t.Fatalf("%v %v", tab, err)
	}
	if _, err := os.Stat(s.FilePath()); !os.IsNotExist(err) {
		t.Fatalf("Load created the file: %v", err)
	}
}

func TestAddRoundTripAndReAddOnlyUpdatesLastUsed(t *testing.T) {
	s := newStore(t)
	clock := time.Date(2026, 10, 21, 8, 0, 0, 0, time.UTC)
	s.Now = func() time.Time { return clock }
	ws := t.TempDir()
	added, err := s.Add(ws)
	if err != nil || len(added) != 1 {
		t.Fatalf("%v %v", added, err)
	}
	clock = clock.Add(time.Hour)
	added, err = s.Add(ws + "/./")
	if err != nil || len(added) != 0 {
		t.Fatalf("re-add: %v %v", added, err)
	}
	tab, err := s.Load()
	if err != nil || len(tab.Workspaces) != 1 {
		t.Fatalf("%v %v", tab, err)
	}
	e := tab.Workspaces[0]
	if e.AddedAt != "2026-10-21T08:00:00Z" || e.LastUsedAt != "2026-10-21T09:00:00Z" {
		t.Fatalf("%+v", e)
	}
	if removed, err := s.Remove(ws); err != nil || len(removed) != 1 {
		t.Fatalf("%v %v", removed, err)
	}
	if tab, _ := s.Load(); len(tab.Workspaces) != 0 {
		t.Fatalf("%v", tab)
	}
}

func TestWindowsEquivalentPaths(t *testing.T) {
	cases := [][2]string{
		{`C:\Work\App`, `c:/work/app/`},
		{`C:\Work\App\.\sub\..`, `C:/WORK/App`},
		{`c:/Work//App`, `C:\work\app`},
	}
	for _, c := range cases {
		if Key("windows", c[0]) != Key("windows", c[1]) {
			t.Fatalf("%q and %q should match: %q %q", c[0], c[1], Key("windows", c[0]), Key("windows", c[1]))
		}
	}
	if got := NormalizePath("windows", `C:\Work\App\`); got != "C:/Work/App" {
		t.Fatalf("%q", got)
	}
	if got := NormalizePath("windows", `C:\`); got != "C:/" {
		t.Fatalf("%q", got)
	}
	if got := NormalizePath("windows", `\\srv\share\x`); got != "//srv/share/x" {
		t.Fatalf("%q", got)
	}
	if Key("windows", `C:/a`) == Key("windows", `C:/b`) {
		t.Fatal("different paths must differ")
	}
	// POSIX paths stay case-sensitive and keep backslashes.
	if Key("linux", "/a/App") == Key("linux", "/a/app") {
		t.Fatal("linux is case-sensitive")
	}
	if got := NormalizePath("linux", "/a//b/../c/"); got != "/a/c" {
		t.Fatalf("%q", got)
	}
}

func TestWindowsStoreComparesCaseInsensitively(t *testing.T) {
	s := newStore(t)
	s.GOOS = "windows"
	// filepath.Abs keeps these as absolute only on Windows; the pure Key
	// function is covered above, here the stored table decides the match.
	err := s.Update(func(tab *Table) bool {
		tab.Workspaces = append(tab.Workspaces, Entry{Path: "C:/Work/App", AddedAt: "x", LastUsedAt: "x"})
		return true
	})
	if err != nil {
		t.Fatal(err)
	}
	tab, _ := s.Load()
	if s.index(tab, "c:/work/app") != 0 || s.index(tab, "C:/work/other") != -1 {
		t.Fatal("index must compare case-insensitively on windows")
	}
}

func TestCorruptFileIsReportedAndRebuilt(t *testing.T) {
	for name, content := range map[string]string{
		"garbage":   "{not json",
		"version":   `{"version":2,"workspaces":[]}`,
		"empty-pth": `{"version":1,"workspaces":[{"path":""}]}`,
	} {
		t.Run(name, func(t *testing.T) {
			s := newStore(t)
			os.WriteFile(s.FilePath(), []byte(content), 0o644)
			for _, op := range []func() error{
				func() error { _, err := s.Load(); return err },
				func() error { _, err := s.Add(t.TempDir()); return err },
			} {
				err := op()
				var re *route.Error
				if !errors.As(err, &re) || re.Code != route.CodeWorkspacesInvalid || re.NextCommand() != "idevstd workspaces prune --rebuild" {
					t.Fatalf("%v", err)
				}
			}
			backup, err := s.Rebuild()
			if err != nil || !strings.Contains(filepath.Base(backup), "workspaces.json.bad-") {
				t.Fatalf("%q %v", backup, err)
			}
			if raw, _ := os.ReadFile(backup); string(raw) != content {
				t.Fatalf("backup content %q", raw)
			}
			tab, err := s.Load()
			if err != nil || len(tab.Workspaces) != 0 {
				t.Fatalf("%v %v", tab, err)
			}
			if _, err := s.Rebuild(); !errors.Is(err, ErrNotCorrupt) {
				t.Fatalf("a valid file must not be rebuilt: %v", err)
			}
		})
	}
}

func TestRebuildOfAMissingFileIsRefused(t *testing.T) {
	s := newStore(t)
	if _, err := s.Rebuild(); !errors.Is(err, ErrNotCorrupt) {
		t.Fatalf("%v", err)
	}
}

func TestConcurrentWritersDoNotLoseEntries(t *testing.T) {
	dir := t.TempDir()
	base := t.TempDir()
	const writers = 12
	var wg sync.WaitGroup
	errs := make(chan error, writers)
	for i := 0; i < writers; i++ {
		wg.Add(1)
		go func(i int) {
			defer wg.Done()
			// each writer has its own Store and Client, like separate processes
			s := &Store{Dir: dir, Client: &fetch.Client{Home: dir, LockWait: 30 * time.Second}}
			_, err := s.Add(filepath.Join(base, fmt.Sprintf("ws%02d", i)))
			errs <- err
		}(i)
	}
	wg.Wait()
	close(errs)
	for err := range errs {
		if err != nil {
			t.Fatal(err)
		}
	}
	s := &Store{Dir: dir, Client: &fetch.Client{Home: dir}}
	tab, err := s.Load()
	if err != nil || len(tab.Workspaces) != writers {
		t.Fatalf("%d entries, %v", len(tab.Workspaces), err)
	}
	if entries, _ := filepath.Glob(filepath.Join(dir, FileName+".tmp-*")); len(entries) != 0 {
		t.Fatalf("temp files left: %v", entries)
	}
}
