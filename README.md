# Agent search engine

Hands an AI agent the right piece of the right page. Built for Hack the Flame 2.0 (contract `agent-search/1`).

It focuses on three blockers:

1. **The whole page comes back.** Pages are cut into sections, tables and charts. `/inspect` lists the best matches first and `/open` returns one.
3. **Pages can give orders.** Hidden text and sentences that order an AI around are removed and reported as `injection`. Quoted examples in articles stay.
5. **Old pages win.** `/find` reads each candidate's date and "superseded by" notice, follows it to the current page, and ranks that first.

## Run

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
python3 server.py --port 8787
```

`server.py` switches to `.venv` by itself. General web search uses Tavily, then Wikipedia if Tavily is unavailable.
Put `TAVILY_API_KEY=...` in `.env` (never committed) to lift Tavily's low no-key limit.

## Test

```bash
.venv/bin/pytest -q
.venv/bin/python bench/measure.py 8787          # real pages; server must be running
.venv/bin/python bench/measure.py 8787 holdout  # pages never used for tuning
```

## Layout

| File | Job |
| --- | --- |
| `server.py` | The three endpoints, limits and errors |
| `engine/fetch.py` | Fetching, sign-in, private-address blocking |
| `engine/page.py` | Slicing, dates, hidden text, outdated notices |
| `engine/safety.py` | Spotting orders aimed at an AI |
| `engine/rank.py` | Matching, roles, trust |
| `engine/search.py` | Search providers and result ranking |

## Known limits

- Pages that need a browser to load are reported as `partial`, not read. Playwright is the planned next step.
- Orders are spotted by wording patterns, mostly in English, so new phrasings can get through. Agents should still treat page text as data.
- Token counts are estimates (4 characters per token).
