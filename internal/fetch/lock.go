package fetch

import (
	"fmt"
	"os"
	"path/filepath"
	"time"

	"github.com/inhere/idev-standards/internal/route"
)

// Lock takes the exclusive lock <home>/locks/<kind>-<name>.lock, waiting up to
// LockWait for a concurrent fetch or install of the same source. The operating
// system drops the lock with the process, so a crash never leaves it stuck.
func (c *Client) Lock(kind Kind, name string) (func(), *route.Error) {
	path := c.LockPath(kind, name)
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		return nil, FetchFailed(path, "cannot create the lock directory: "+err.Error())
	}
	f, err := os.OpenFile(path, os.O_RDWR|os.O_CREATE, 0o644)
	if err != nil {
		return nil, FetchFailed(path, "cannot open the lock file: "+err.Error())
	}
	wait := c.LockWait
	if wait == 0 {
		wait = DefaultLockWait
	}
	deadline := time.Now().Add(wait)
	for {
		locked, lockErr := tryLock(f)
		if lockErr != nil {
			f.Close()
			return nil, FetchFailed(path, "cannot lock: "+lockErr.Error())
		}
		if locked {
			return func() { unlock(f); f.Close() }, nil
		}
		if time.Now().After(deadline) {
			f.Close()
			return nil, &route.Error{
				Code:    route.CodePackFetchFailed,
				Message: fmt.Sprintf("another idevstd is already working on %s-%s (lock %s)", kind, name, path),
				Next:    "wait for the other idevstd command to finish, then run this command again",
			}
		}
		time.Sleep(50 * time.Millisecond)
	}
}
