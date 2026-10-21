// Package fetch gets rule pack and core release sources from Git remotes into
// local mirrors and staging clones. It only moves bytes: every identity
// decision (clean, detached, self-contained, revision, version) is made by the
// release's own runtime_release_promotion.py, never here.
package fetch

import (
	"bufio"
	"bytes"
	"fmt"
	"net/url"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"time"

	"github.com/inhere/idev-standards/internal/route"
)

// Kind separates the mirror caches of rule packs and of the core runtime.
type Kind string

const (
	KindPack Kind = "packs"
	KindCore Kind = "core"
	// KindWorkspaces names the lock of the workspace registry (no mirror).
	KindWorkspaces Kind = "workspaces"
)

// CoreName is the mirror/lock name of the single core runtime source.
const CoreName = "runtime"

// DefaultLockWait is how long a command waits for a concurrent fetch/install.
const DefaultLockWait = 60 * time.Second

// Client runs Git against local mirrors. Run is the injected captured runner
// (tests substitute fakes); Home is the global idevstd directory.
type Client struct {
	Run      route.CommandRunner
	Getenv   func(string) string
	Home     string
	LockWait time.Duration // zero means DefaultLockWait
}

// Tag is a SemVer release tag of a source repository.
type Tag struct {
	Name    string // as it exists in the repository, e.g. v1.2.0
	Version string // strict SemVer without the v prefix
	Commit  string // peeled commit
}

// GitEnv is the environment every Git call gets: no terminal prompts, no
// credential-manager UI, and SSH that fails instead of asking.
func (c *Client) GitEnv() []string {
	ssh := c.Getenv("GIT_SSH_COMMAND")
	if ssh == "" {
		ssh = "ssh"
	}
	return []string{
		"GIT_TERMINAL_PROMPT=0",
		"GCM_INTERACTIVE=never",
		"GIT_SSH_COMMAND=" + ssh + " -o BatchMode=yes",
	}
}

// MirrorDir is the bare mirror of one source: <home>/cache/{packs,core}/<name>.git.
func (c *Client) MirrorDir(kind Kind, name string) string {
	return filepath.Join(c.Home, "cache", string(kind), name+".git")
}

// LockPath is <home>/locks/<kind>-<name>.lock.
func (c *Client) LockPath(kind Kind, name string) string {
	return filepath.Join(c.Home, "locks", fmt.Sprintf("%s-%s.lock", kind, name))
}

// git runs one Git command with the non-interactive environment.
func (c *Client) git(args ...string) (route.CommandResult, error) {
	return c.Run("git", args, c.GitEnv())
}

func gitFailure(res route.CommandResult, err error) string {
	if err != nil {
		return err.Error()
	}
	return strings.TrimSpace(string(res.Stderr))
}

// FetchFailed builds the IDEV_STD_PACK_FETCH_FAILED error with its access hint.
func FetchFailed(source, detail string) *route.Error {
	return &route.Error{
		Code:    route.CodePackFetchFailed,
		Message: fmt.Sprintf("cannot read %s: %s", source, detail),
		Next:    AccessCheck(source),
	}
}

var scpLikeRe = regexp.MustCompile(`^(?:[^@/\s]+@)?([^:/\s]+):[^/]`)

// AccessCheck is the one command that shows why a source is unreachable.
func AccessCheck(source string) string {
	if u, err := url.Parse(source); err == nil && u.Scheme != "" {
		switch u.Scheme {
		case "ssh":
			user := ""
			if u.User != nil {
				user = u.User.Username() + "@"
			}
			return "ssh -T " + user + u.Hostname()
		case "http", "https":
			return "git ls-remote " + source + "   (configure a Git credential helper if this asks for credentials)"
		}
		return "git ls-remote " + source
	}
	if m := scpLikeRe.FindStringSubmatch(source); m != nil {
		host := m[1]
		user := "git@"
		if at := strings.Index(source, "@"); at > 0 && at < strings.Index(source, ":") {
			user = source[:at+1]
		}
		return "ssh -T " + user + host
	}
	return "git ls-remote " + source
}

// RemoteTags lists the SemVer tags of a remote (`git ls-remote --tags`).
func (c *Client) RemoteTags(source string) ([]Tag, *route.Error) {
	res, err := c.git("ls-remote", "--tags", source)
	if err != nil || res.Exit != 0 {
		return nil, FetchFailed(source, gitFailure(res, err))
	}
	return parseLsRemote(res.Stdout), nil
}

// parseLsRemote reads `<sha>\trefs/tags/<tag>[^{}]` lines; a peeled entry
// (annotated tag) overrides the tag object's own SHA.
func parseLsRemote(out []byte) []Tag {
	commits := map[string]string{}
	var order []string
	sc := bufio.NewScanner(bytes.NewReader(out))
	for sc.Scan() {
		sha, ref, ok := strings.Cut(sc.Text(), "\t")
		if !ok || !strings.HasPrefix(ref, "refs/tags/") {
			continue
		}
		name := strings.TrimPrefix(ref, "refs/tags/")
		if peeled := strings.TrimSuffix(name, "^{}"); peeled != name {
			commits[peeled] = sha
			continue
		}
		if _, seen := commits[name]; !seen {
			order = append(order, name)
			commits[name] = sha
		}
	}
	var tags []Tag
	for _, name := range order {
		if v, ok := TagVersion(name); ok {
			tags = append(tags, Tag{Name: name, Version: v, Commit: commits[name]})
		}
	}
	return tags
}

// TagVersion maps v1.2.3 or 1.2.3 to its strict SemVer.
func TagVersion(tag string) (string, bool) {
	v := strings.TrimPrefix(tag, "v")
	return v, route.IsStrictSemver(v)
}

// Highest returns the tag with the highest version.
func Highest(tags []Tag) (Tag, bool) {
	var best Tag
	found := false
	for _, t := range tags {
		if !found || route.CompareSemver(t.Version, best.Version) > 0 {
			best, found = t, true
		}
	}
	return best, found
}

// ensureMirror creates the bare mirror when it does not exist yet.
func (c *Client) ensureMirror(dir string) *route.Error {
	if info, err := os.Stat(filepath.Join(dir, "HEAD")); err == nil && !info.IsDir() {
		return nil
	}
	if err := os.MkdirAll(filepath.Dir(dir), 0o755); err != nil {
		return FetchFailed(dir, "cannot create the mirror directory: "+err.Error())
	}
	res, err := c.git("init", "--bare", "--quiet", dir)
	if err != nil || res.Exit != 0 {
		return FetchFailed(dir, "cannot create the mirror: "+gitFailure(res, err))
	}
	return nil
}

// Sync brings the bare mirror at dir up to date with every tag of source.
// Tags are forced so a moved tag shows up as a different commit (the caller's
// promotion then reports the conflict); deleted tags stay in the mirror.
func (c *Client) Sync(dir, source string) *route.Error {
	if e := c.ensureMirror(dir); e != nil {
		return e
	}
	res, err := c.git("-C", dir, "fetch", "--quiet", "--force", "--no-tags", source, "+refs/tags/*:refs/tags/*")
	if err != nil || res.Exit != 0 {
		return FetchFailed(source, gitFailure(res, err))
	}
	return nil
}

// LocalTags lists the SemVer tags present in the mirror (no network).
func (c *Client) LocalTags(dir string) ([]Tag, error) {
	if _, err := os.Stat(filepath.Join(dir, "HEAD")); err != nil {
		return nil, nil
	}
	res, err := c.git("-C", dir, "for-each-ref", "--format=%(refname:strip=2) %(*objectname) %(objectname)", "refs/tags")
	if err != nil || res.Exit != 0 {
		return nil, fmt.Errorf("cannot list mirror tags in %s: %s", dir, gitFailure(res, err))
	}
	var tags []Tag
	sc := bufio.NewScanner(bytes.NewReader(res.Stdout))
	for sc.Scan() {
		fields := strings.Fields(sc.Text())
		if len(fields) < 2 {
			continue
		}
		v, ok := TagVersion(fields[0])
		if !ok {
			continue
		}
		commit := fields[len(fields)-1]
		if len(fields) == 3 { // annotated tag: the peeled commit comes first
			commit = fields[1]
		}
		tags = append(tags, Tag{Name: fields[0], Version: v, Commit: commit})
	}
	return tags, nil
}

// LocalTag finds the tag of an exact version in the mirror without network.
// v<version> wins over a bare <version> tag.
func (c *Client) LocalTag(dir, version string) (Tag, bool, error) {
	tags, err := c.LocalTags(dir)
	if err != nil {
		return Tag{}, false, err
	}
	var bare Tag
	hasBare := false
	for _, t := range tags {
		if t.Version != version {
			continue
		}
		if t.Name == "v"+version {
			return t, true, nil
		}
		bare, hasBare = t, true
	}
	return bare, hasBare, nil
}

// Show reads one file at a commit from the mirror.
func (c *Client) Show(dir, commit, path string) ([]byte, error) {
	res, err := c.git("-C", dir, "show", commit+":"+path)
	if err != nil || res.Exit != 0 {
		return nil, fmt.Errorf("cannot read %s at %s: %s", path, commit, gitFailure(res, err))
	}
	return res.Stdout, nil
}

// Stage makes a detached, non-bare, self-contained clone of commit at repo.
// --no-hardlinks copies the objects; --shared and --reference are never used
// because promotion rejects repositories that borrow objects.
func (c *Client) Stage(dir, commit, repo string) error {
	for _, args := range [][]string{
		{"clone", "--quiet", "--no-checkout", "--no-hardlinks", dir, repo},
		{"-C", repo, "checkout", "--quiet", "--detach", commit},
	} {
		res, err := c.git(args...)
		if err != nil || res.Exit != 0 {
			return fmt.Errorf("git %s failed: %s", strings.Join(args, " "), gitFailure(res, err))
		}
	}
	return nil
}
