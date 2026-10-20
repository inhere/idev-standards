package cli

import (
	"fmt"
	"os"
	"path/filepath"
	"strings"

	"github.com/inhere/idev-standards/internal/fetch"
	"github.com/inhere/idev-standards/internal/route"
)

// passthroughExit ends a command whose failing sub-process output has already
// been written; Main returns the code without adding anything.
type passthroughExit int

func (p passthroughExit) Error() string { return fmt.Sprintf("exit %d", int(p)) }

// tools bundles what every orchestrated command needs. Go only orchestrates:
// the identity of every release, pack and workspace pin is checked by the
// release's own Locator, Resolver and promotion.
type tools struct {
	python     []string
	root       string
	config     map[string]string
	configPath string
	extraEnv   []string
	client     *fetch.Client
}

// newClient builds the Git client rooted at the global idevstd directory.
func (a *App) newClient() (*fetch.Client, error) {
	home, err := route.Home(a.Getenv, a.userHome())
	if err != nil {
		return nil, err
	}
	return &fetch.Client{Run: a.Run, Getenv: a.Getenv, Home: home, LockWait: a.LockWait}, nil
}

func (a *App) newTools(flagRoot string) (*tools, error) {
	configPath, config, err := a.loadConfig()
	if err != nil {
		return nil, err
	}
	root, source, err := a.releasesRoot(flagRoot, config)
	if err != nil {
		return nil, err
	}
	// Every command that builds tools writes under the releases root.
	if err := a.requireWritableRoot(root, source); err != nil {
		return nil, err
	}
	python, err := route.FindPython(a.Getenv, a.LookPath, a.GOOS, config)
	if err != nil {
		return nil, err
	}
	if _, err := a.LookPath("git"); err != nil {
		return nil, stagingError("git not found on PATH: %v", err)
	}
	client, err := a.newClient()
	if err != nil {
		return nil, err
	}
	t := &tools{python: python, root: root, config: config, configPath: configPath, client: client}
	if a.Getenv(route.ReleasesRootEnv) != root {
		// Python Resolvers read the collection root (rule pack lookup) from
		// the environment; export the resolved value like plan() does.
		t.extraEnv = append(t.extraEnv, route.ReleasesRootEnv+"="+root)
	}
	return t, nil
}

// semverDirs lists the strict-SemVer child directories of dir, highest first.
func semverDirs(dir string) []string {
	entries, err := os.ReadDir(dir)
	if err != nil {
		return nil
	}
	var versions []string
	for _, e := range entries {
		if e.IsDir() && route.IsStrictSemver(e.Name()) {
			versions = append(versions, e.Name())
		}
	}
	route.SortSemverDesc(versions)
	return versions
}

func (t *tools) installedReleases() []string { return semverDirs(t.root) }

func (t *tools) installedPacks(name string) []string {
	return semverDirs(filepath.Join(t.root, "packs", name))
}

// absWorkspace resolves --workspace (default: the working directory).
func (a *App) absWorkspace(flag string) (string, error) {
	ws := flag
	if ws == "" {
		wd, err := a.Getwd()
		if err != nil {
			return "", &route.Error{Code: route.CodeManifestNotFound, Message: "cannot determine working directory: " + err.Error()}
		}
		ws = wd
	}
	abs, err := filepath.Abs(ws)
	if err != nil {
		return "", &route.Error{Code: route.CodeManifestNotFound, Message: fmt.Sprintf("cannot resolve workspace %q: %v", ws, err)}
	}
	return abs, nil
}

// flagSet is the parsed command line of one orchestrated command.
type flagSet struct {
	values map[string][]string
	bools  map[string]bool
	pos    []string
}

func (f *flagSet) value(name string) string {
	if v := f.values[name]; len(v) > 0 {
		return v[len(v)-1]
	}
	return ""
}

// parseFlagArgs accepts `--name value`, `--name=value` and the listed boolean
// flags; "-y" is --yes. Unknown flags are a usage error (ok=false).
func parseFlagArgs(args []string, valueFlags, boolFlags []string) (*flagSet, bool) {
	f := &flagSet{values: map[string][]string{}, bools: map[string]bool{}}
	isIn := func(list []string, s string) bool {
		for _, x := range list {
			if x == s {
				return true
			}
		}
		return false
	}
	for i := 0; i < len(args); i++ {
		arg := args[i]
		if arg == "-y" {
			arg = "--yes"
		}
		if !strings.HasPrefix(arg, "--") {
			f.pos = append(f.pos, arg)
			continue
		}
		name, inline, hasInline := strings.Cut(arg, "=")
		switch {
		case isIn(boolFlags, name) && !hasInline:
			f.bools[name] = true
		case isIn(valueFlags, name) && hasInline:
			f.values[name] = append(f.values[name], inline)
		case isIn(valueFlags, name) && i+1 < len(args):
			f.values[name] = append(f.values[name], args[i+1])
			i++
		default:
			return nil, false
		}
	}
	return f, true
}

// shellQuote quotes an argument for the `next` command only when needed.
func shellQuote(arg string) string {
	if arg != "" && !strings.ContainsAny(arg, " \t\"'$&|;<>()*?[]{}!\\") {
		return arg
	}
	return "'" + strings.ReplaceAll(arg, "'", `'\''`) + "'"
}
