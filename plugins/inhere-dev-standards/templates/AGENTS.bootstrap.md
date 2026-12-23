<!-- BEGIN INHERE DEV STANDARDS v:1 -->
## Central Development Standards

Before workspace work (read-only lookups or `IDEV_STD_SKIP=1` / `SKIPPED` excepted), load the canonical `inhere-load-standards` Skill and follow it for semantic delivery and task choice.

1. Workspace rules need `BOUND`. Unbound gives the baseline. Broken must fail closed.
2. Verify the payload hash. After a partial read, keep no resident id (no downgrade).
3. Pass the fingerprint Gate before every mutation.
4. Loader and Workflow Skills do not authorize changes beyond the current request.
<!-- END INHERE DEV STANDARDS -->
