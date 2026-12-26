# Progress

Last updated: 27 December 2026, 03:45 IST. Updated after every merge.

## Best version

`main`, tag `engine-stable`. `practice.sh` always plays `engine-stable`.

| Check | Score |
| --- | --- |
| Practice run 13 (tag `best-46`) | 46 of 55 |
| Practice run 12 (tag `best-45`) | 45 of 55 |
| Secret exam (new, harder) | 36 of 60, was 33 before the job-role work; a difference of 1 to 3 is noise |
| Code tests | 304 pass, and the organizers' contract check |

`main` is slightly newer than run 13: it also has one fix for lost dates. That version has not been played yet.

Practice runs: 13 of 50 used. Karan allowed runs up to number 14.

Fallbacks: `best-46`, `best-45`, `fallback-42`.

## Merged on 27 December

Security and speed fixes, the new filter for planted orders (`engine/safety.py`), exact facts and newest versions, questions that need several pages, official sites found without depending on Wikipedia, and one question asked for several job roles (`engine/needs.py`).

## Left out

| Branch | Why |
| --- | --- |
| `fixes-2` | The maker's whole domain and a third security topic: no gain, 94 more searches, one loss |
| `swarm-*`, `wip-*` | Older snapshots. What held up is merged |

## Still weak

1. One question for several job roles: 0 of 4 in practice, 5 of 10 in the secret exam.
2. Two facts from two different pages: 4 practice tasks still missed.
3. Everyday questions and the newest edition of something, in the secret exam.
4. Open items from the code review in `~/Desktop/axiom-review.md`: tables with stacked headings, amounts in brackets, DNS checked twice, a limit for pages that unpack to a huge size, fixed versions in `requirements.txt`.

Never tune the engine on the secret exam's questions (`bench/exam_web.py`) or on the kept-aside misses.

## Commands

| To do | Command, in this folder |
| --- | --- |
| Demo | `.venv/bin/python server.py --port 8899`, then open http://127.0.0.1:8899/demo |
| Code tests | `.venv/bin/pytest -q` |
| Our questions | `.venv/bin/python bench/broad.py work` |
| Secret exam, totals only | `.venv/bin/python bench/exam.py` |
| Practice run (uses one of the 50) | `bash practice.sh` |
| Final | `practice.sh` can't start it. It is `MODE=final` of `run-benchmark.sh`, and **only with Karan's clear yes** |

## Backup

All branches are in `~/axiom-backup/axiom.bundle`. To restore: `git clone ~/axiom-backup/axiom.bundle axiom-restored`. Run `bash ~/axiom-backup/save.sh` to refresh it.
