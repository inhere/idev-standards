package cli

import (
	"fmt"

	"github.com/inhere/idev-standards/internal/registry"
)

// registryStore builds the store of the global workspace registry.
func (a *App) registryStore() (*registry.Store, error) {
	dir := a.globalDir()
	if dir == "" {
		return nil, fmt.Errorf("the global idevstd directory cannot be determined")
	}
	client, err := a.newClient()
	if err != nil {
		return nil, err
	}
	return &registry.Store{Dir: dir, Client: client}, nil
}

// registerWorkspace records a workspace after a command wrote its binding.
// Registration is a convenience: a failure is one warning line on stderr and
// never changes the exit code or the JSON already written to stdout.
func (a *App) registerWorkspace(dir string) {
	if dir == "" {
		return
	}
	store, err := a.registryStore()
	if err == nil {
		_, err = store.Add(dir)
	}
	if err != nil {
		fmt.Fprintf(a.Stderr, "warning: could not register the workspace %s: %v\n", dir, err)
	}
}
