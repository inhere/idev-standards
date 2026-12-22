## What changed

<!-- Summarize the change in a few bullets. -->

## Why

<!-- Link the issue or describe the problem and motivation. -->

## Verification

<!-- Paste the commands you ran and their real output / exit code. -->

```text
$ go vet ./cmd/... ./internal/...
$ go test ./cmd/... ./internal/...
$ python plugins/inhere-dev-standards/scripts/validate_project.py --format json
$ python scripts/run_tests.py --in-place
$ python plugins/inhere-dev-standards/scripts/rule_lint.py --self-test
$ python plugins/inhere-dev-standards/scripts/rule_lint.py --all --workspace .
```

## Checklist

- [ ] `go vet ./cmd/... ./internal/...` passes
- [ ] `python plugins/inhere-dev-standards/scripts/validate_project.py --format json` passes
- [ ] `python scripts/run_tests.py --in-place` passes
- [ ] `python plugins/inhere-dev-standards/scripts/rule_lint.py --self-test` passes
- [ ] `python plugins/inhere-dev-standards/scripts/rule_lint.py --all --workspace .` passes
- [ ] `CHANGELOG.md` updated when the change is user-visible
- [ ] No secrets, tokens, private URLs, or local absolute paths are committed
