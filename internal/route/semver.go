package route

import (
	"regexp"
	"sort"
	"strconv"
	"strings"
)

var semverRe = regexp.MustCompile(`^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$`)

// IsStrictSemver reports whether v is a bare <major>.<minor>.<patch>.
func IsStrictSemver(v string) bool { return semverRe.MatchString(v) }

// CompareSemver orders two strict SemVer strings numerically (-1, 0, 1).
// Both must satisfy IsStrictSemver; anything else compares as equal.
func CompareSemver(a, b string) int {
	if !IsStrictSemver(a) || !IsStrictSemver(b) {
		return 0
	}
	pa, pb := strings.Split(a, "."), strings.Split(b, ".")
	for i := range pa {
		x, _ := strconv.Atoi(pa[i])
		y, _ := strconv.Atoi(pb[i])
		if x != y {
			if x < y {
				return -1
			}
			return 1
		}
	}
	return 0
}

// SortSemverDesc sorts strict SemVer strings from the highest to the lowest.
func SortSemverDesc(versions []string) {
	sort.Slice(versions, func(i, j int) bool { return CompareSemver(versions[i], versions[j]) > 0 })
}
