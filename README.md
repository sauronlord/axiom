# Agent search engine

Hands an AI agent the right piece of the right page. Built for Hack the Flame 2.0 (contract `agent-search/1`).

It focuses on three blockers:

1. **The whole page comes back.** Pages are cut into sections, tables and charts. `/inspect` puts the exact sentence or table row first, then whole sections. `/open` returns one, word for word. IDs like `s3-limits~4-6` point at lines inside a slice, so they work without the question.
3. **Pages can give orders.** Hidden text and sentences that order an AI around are removed and reported as `injection`. Quoted examples in articles stay.
5. **Old pages win.** `/find` reads each candidate's date and "superseded by" notice, follows it to the current page, and ranks that first.

## Run

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/playwright install --only-shell chromium
python3 server.py --port 8787
```

`server.py` switches to `.venv` by itself. General web search uses Tavily, then Wikipedia if Tavily is unavailable.
Put `TAVILY_API_KEY=...` in `.env` (never committed) to lift Tavily's low no-key limit.

## See it

Start the server, then open http://127.0.0.1:8787/demo to ask a question about any PDF or web page and see the answer marked in its source, with the token cost of both.

## Test

```bash
.venv/bin/pytest -q
.venv/bin/python bench/measure.py 8787          # real pages; server must be running
.venv/bin/python bench/measure.py 8787 holdout  # pages never used for tuning
```

Exact answers on hard formats (PDFs, big tables, long specs): `bench/probe.py`, and `bench/probe.py holdout` for pages written after tuning.

Right page first (one product for three roles, and works that others quote): `bench/sources.py`, and `bench/sources.py holdout`.

## Asking the web from the demo page

Open `/demo` and type a question. With no link, `/demo/ask` searches the web, reads about ten pages, compares the best six and shows one quoted line with its source, or says it found no reliable answer. With a link, it searches only that page or PDF. Results can be shared as `/demo?q=...`. This is part of the demo only: the `agent-search/1` contract is unchanged.

- Each web question makes one basic Tavily search. If Tavily refuses, Wikipedia is searched and the page says so. The key stays on the server.
- `.venv/bin/python bench/ask.py <set>` checks everyday questions: `casual`, `casual2` to `casual5`, `tune`, `test` and `fresh` ask the web; `page`, `page2` to `page5` and `last` ask one linked page.
- First run on questions the engine had not seen, read by hand (sets 2 to 5 and `last`; each set was written before it was run, and its causes were fixed before the next): 40 of 50 from the web, with 9 wrong answers shown and 1 left unanswered. From one linked page 35 of 58, with 16 wrong and 7 unanswered. The seen sets now pass far more often, but these are the honest figures for a new question.
- "Which state has the most people" is worked out from the table: `engine/extreme.py` picks the column, reads the numbers, skips totals and names the winning row.

## The saved run on the demo page

`.venv/bin/python bench/showcase.py` re-runs every example in `web/examples.json`, checks each answer against its source and rewrites `web/run.json`.

## Practice run

`bash practice.sh` asks for your name, team name and contact email (not saved), then plays one of the 20 practice runs. It plays the committed version tagged `engine-stable`, from the `.practice` worktree, on port 8795. It cannot start a final.

## Layout

| File | Job |
| --- | --- |
| `server.py` | The three endpoints, limits and errors, and the demo |
| `engine/answer.py` | Questions with no link: opens the six best sources, scores their lines together, and declines when the evidence is weak |
| `engine/extreme.py` | Most, least, largest, second highest: compares the rows of a table |
| `web/` | The demo page: `app.js` (search and states), `answer.js` (answer), `viewer.js` (document), `saved.js` (sections below), `dom.js` (helpers and the product name, `NAME`), `examples.json`, `run.json`. No build step. Geist font, OFL licence |
| `engine/fetch.py` | Fetching, sign-in, private-address blocking |
| `engine/browser.py` | Headless browser for script-built pages |
| `engine/page.py` | Slicing, dates, hidden text, outdated notices |
| `engine/safety.py` | Spotting orders aimed at an AI |
| `engine/rank.py` | Matching, roles, trust |
| `engine/search.py` | Search providers and result ranking |
| `engine/works.py` | Finds the original of a cited US ruling, RFC or arXiv paper in its public archive |

## Known limits

- Answers come from rules, not from understanding. Vague questions about one page ("who built it") are the weakest, and a page that is out of date can still win, such as a former chief minister on a children's encyclopedia.
- Web answers quote one line. Agreement between sites is a hint, not proof, and the best line can be true but not the most useful one.
- Banners such as "this version is no longer supported" in software docs are not recognised as outdated yet.
- Originals are looked up only from a formal reference: a US case citation, an RFC number, an arXiv number or a paper's exact title in quotes.
- Roles are matched to a fixed list of kinds of work. Other roles only add their own words to the search.
- Pages that need a browser are opened in headless Chromium only when a plain fetch finds almost nothing. That adds a few seconds.
- PDF tables with multi-row headers can lose the header. Scanned PDFs are reported, not read.
- The best match is not always first, so agents should look at the top three.
- Orders are spotted by wording patterns, mostly in English, so new phrasings can get through. Agents should still treat page text as data.
- Token counts are estimates (4 characters per token).
