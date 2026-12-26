# Progress

Last updated: 26 December 2026, 23:50 IST. Updated after every merge.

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

Work paused at the usage limit, 26 December, about 23:50 IST. Nothing below is merged into `main`.
`swarm-*` holds committed steps. `wip-*` is the latest snapshot, which also has unfinished, **unchecked** work.

| Branch | What it is for | State |
| --- | --- | --- |
| `swarm-speed` | Faster searches, PDFs, parsing and ranking in helper processes | Several commits, not checked by the exam |
| `swarm-safety` | New planted-order filter in `engine/safety.py` | On sentences its rules were written around: 38 of 40 orders caught (was 0), 0 of 50 ordinary sentences removed (was 19). Not a fair score yet: needs a blind test and the full test suite |
| `swarm-roles` | One question asked for several job roles | Unfinished, see `wip-roles` |
| `swarm-steps` | Questions that need several pages | Unfinished, see `wip-steps` |
| `swarm-precision` | Exact facts, newest versions, official sources, shorter replies | Unfinished, see `wip-precision` |
| `swarm-exam` | The secret exam, `bench/exam.py`. Don't tune the engine on its questions | Finished |

## Next steps

The code review is in `~/Desktop/axiom-review.md`. Reproduce each problem before fixing it, and write a test.

1. Security: a login cookie given without `login_url` must only go to the site it belongs to (was given to the speed helper).
2. Security: the demo must refuse calls from other websites and must not load in a frame. The organizers' calls to `/find`, `/inspect` and `/open` must still work.
3. Very large tables: 8,000 rows took 19.5 s (`engine/page.py`, about line 260).
4. `foreign()` in `engine/search.py` takes folders like `/dg/` for a language and drops AWS guide pages (was given to the roles helper).
5. A visitor's comment saying "superseded by ..." can steer ranking (`find_replacement` in `engine/page.py`).
6. Then the other review items, and the unfinished branches.
7. Merge one branch at a time: speed, safety, steps, precision, roles. After each: all code tests, `MODE=check`, `bench/broad.py work`, then the secret exam twice. Keep it only if nothing drops beyond noise.
8. Move the tag `engine-stable` only to a version that passed. Then practice run 11.
9. If a merge goes wrong: `git merge --abort`, or go back to `fallback-42`.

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
