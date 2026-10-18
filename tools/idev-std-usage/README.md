# idevstd usage statistics

Read-only scripts that measure how agents actually use the Loader, from Codex
session transcripts on the Windows host (`%USERPROFILE%\.codex\sessions`).
They were written for the 0.25.0 design (`docs/design/2026-10-09-delta-delivery-and-trusted-stdin-design.md`)
and are kept to re-measure after a release.

| Script | Measures |
|---|---|
| `switch_frequency.py` | loads per session, `FULL/STALE` rereads with a resident hint and the bytes a delta would save |
| `load_problems.py` | `--help` calls, loads without a receipt by first error, hint-less repeat `FULL` loads |
| `load_shape.py` | load bytes by task combination, short requests that load large payloads, Profile domain-rule share |
| `codex_tasks.py` | raw task names passed (`--task`/`--task-class`), alias/unknown classification against the Catalog, combinations |

All take the window in days as the first argument (default 14) and print
Markdown to stdout. They only read session files and the payloads still on
disk under each workspace's `tmp/idev-std/d/`.

Run them on the machine that holds the Codex sessions (a container usually
does not), for example:

```text
python <repo>/tools/idev-std-usage/load_problems.py 7
```

Compare against the 0.25.0 baseline numbers recorded in
the design (`--help` 214, wrong task names/flags about 40, hint-less repeat
loads 108 / 3.4 MB, load p50 27 KB / p90 58 KB over 14 days).
