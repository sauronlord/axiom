# Progress

Last updated: 27 December 2026.

`main` is the version that scored best in the organizers' practice benchmark, with its documents brought up to date.

| Check | Score |
| --- | --- |
| Practice run 17, this engine | 46 of 55 |
| Practice run 14, before the last two fixes | 46 of 55 |
| Practice run 13, a slightly older engine | 46 of 55 |
| Practice runs 15 and 16, variants that were not used | 41 and 43 of 55 |
| Secret exam | 37 of 60; a difference of 1 to 3 is noise |
| Our questions: worked on, kept aside | 93 of 100, 47 of 67 |
| Code tests | 326 pass, and the organizers' contract check |

## Still weak

1. One question for several job roles: 5 of 10 in the secret exam.
2. Two facts from two different pages.
3. Everyday questions and the newest edition of something.

## Commands

| To do | Command, in this folder |
| --- | --- |
| Demo | `.venv/bin/python server.py --port 8899`, then open http://127.0.0.1:8899/demo |
| Code tests | `.venv/bin/pytest -q` |
| Our questions | `.venv/bin/python bench/broad.py work` |
| Secret exam, totals only | `.venv/bin/python bench/exam.py` |
| Practice run | `bash practice.sh` |
