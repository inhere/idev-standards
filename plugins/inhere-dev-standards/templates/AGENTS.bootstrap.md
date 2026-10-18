<!-- BEGIN INHERE DEV STANDARDS v:1 -->
## Central Development Standards

Before workspace work (local read-only lookups excepted), load the canonical `inhere-load-standards` Skill of the pinned runtime and follow it. It gives the exact semantic delivery command, task choice, and when to read more.

1. Workspace rules need `BOUND`. Unbound gives the baseline. Broken must fail closed.
2. Verify the payload hash. After a partial read, keep no resident id (no downgrade).
3. Pass the fingerprint Gate before every mutation.
4. Loader and Workflow Skills do not authorize changes beyond the current request.
<!-- END INHERE DEV STANDARDS -->
