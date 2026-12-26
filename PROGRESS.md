# Progress

Last updated: 26 December 2026, 23:45 IST. Updated after every merge.

## Best version

`main`, tag `engine-stable` (same code as tag `fallback-42`). `practice.sh` always plays `engine-stable`.

| Check | Score |
| --- | --- |
| Practice runs 9 and 10 | 42 of 55, twice |
| Our kept-aside questions | 36 of 46 |
| Our working questions | 62 of 67 |
| Secret exam (new, harder) | 35 and 34 of 60; a difference of 1 to 3 is noise |
| Code tests | 228 pass |

Practice runs: 10 of 50 used. Karan allowed runs up to number 14.

## Work not merged yet

`swarm-*` holds a helper's proven steps. `wip-*` is a snapshot that also has its unfinished, **unchecked** work.

| Branch | What it is for | State |
| --- | --- | --- |
| `swarm-speed` | Faster searches, PDFs and ranking in helper processes | 2 commits, not checked by the exam |
| `swarm-roles` | One question asked for several job roles | Unfinished |
| `swarm-steps` | Questions that need several pages | Unfinished |
| `swarm-precision` | Exact facts, newest versions, official sources, shorter replies | Unfinished |
| `swarm-exam` | The secret exam, `bench/exam.py`. Don't tune the engine on its questions | Finished |

## Next steps

1. Merge one branch at a time: speed, steps, precision, roles.
2. After each: code tests, `bench/broad.py work`, then the secret exam twice. Keep it only if nothing drops beyond noise.
3. Move the tag `engine-stable` only to a version that passed. Then practice run 11.
4. If a merge goes wrong: `git merge --abort`, or go back to `fallback-42`.

## Commands

| To do | Command, in this folder |
| --- | --- |
| Demo | `.venv/bin/python server.py --port 8899`, then open http://127.0.0.1:8899 |
| Code tests | `.venv/bin/pytest -q` |
| Our questions | `.venv/bin/python bench/broad.py work` |
| Practice run (uses one of the 50) | `bash practice.sh` |
| Final | `practice.sh` can't start it. It is `MODE=final` of `run-benchmark.sh`, and **only with Karan's clear yes** |

## Backup

All branches are in `~/axiom-backup/axiom.bundle`. To restore: `git clone ~/axiom-backup/axiom.bundle axiom-restored`. Run `bash ~/axiom-backup/save.sh` to refresh it.
