# Axiom

A search engine for AI agents. It finds the right page, then hands over only the piece that answers the question, word for word, with its source. Built for Hack the Flame 2.0, Produck track (contract `agent-search/1`).

**Try it live: https://axiom-auk2.onrender.com** Ask a question, or paste a link as well to search just that page or PDF. For example:

- How tall is the Burj Khalifa?
- Who won the 2022 FIFA World Cup?
- How tall is the Eiffel Tower? With the link https://en.wikipedia.org/wiki/Eiffel_Tower

It runs in Docker on a small free Render server, and searches the web with a Tavily key that is stored only there. After a quiet time the first visit can take about a minute, and an answer usually takes 7 to 16 seconds. If it says it is busy, try again a few seconds later. [What the live version leaves out](#what-is-different-online). It is faster and reads more [on your own computer](#run-it-on-your-computer).

There are no AI model calls inside it. Everything is done by rules you can read in `engine/`.

**Team ONYX:** Mayank Malik and Avni Balhara

## The problem

An agent that opens a web page usually gets all of it: tens of thousands of tokens, often out of date, sometimes with hidden text telling the agent what to do. Axiom goes after three of those blockers:

1. **The whole page comes back.** Pages and PDFs are cut into sections, tables and charts. `/inspect` lists the exact sentence or table row first, then whole sections. `/open` returns one piece, unchanged.
2. **Pages can give orders.** Hidden text and sentences that order an AI around are removed and reported as `injection`.
3. **Old pages win.** `/find` reads each page's date and "superseded by" notice, follows it to the current page and ranks that first.

## Run it on your computer

You need [Python 3.11 or newer](https://www.python.org/downloads/) and [Git](https://git-scm.com/downloads). The first start sets everything up and takes a few minutes.

**Mac or Linux**

```bash
git clone https://github.com/sauronlord/axiom.git
cd axiom
python3 start.py
```

**Windows**

```bash
git clone https://github.com/sauronlord/axiom.git
cd axiom
py start.py
```

Then open http://127.0.0.1:8787/demo and ask a question. Paste a link as well to search just that page or PDF. Stop it with Ctrl+C.

It is checked on Linux, Windows and Mac [each time the code changes](https://github.com/sauronlord/axiom/actions).

On Linux, pages that are built by scripts may come back short. The small browser that reads them may be missing some system files, which `sudo .venv/bin/playwright install-deps chromium` adds. Ubuntu 23.10 and newer also forbid the sandbox this browser needs. Everything else works without it.

### Do I need a key?

| | Without a key | With your own free [Tavily](https://tavily.com) key |
| --- | --- | --- |
| Ask about one link or PDF | Works | Works |
| Ask the whole web | Works, but at a low shared limit. When it is used up, only Wikipedia is searched and answers get weaker | Works, up to your key's limit |

To use a key, make a file called `.env` in this folder with one line, `TAVILY_API_KEY=your-key`, and start again. That file is never committed, and the key never reaches the browser.

## Put it online

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/sauronlord/axiom)

This is how the [live version](https://axiom-auk2.onrender.com) runs. To make your own:

1. Press the button and sign in to [Render](https://render.com). The free plan is enough.
2. Give it a name, and paste your own free Tavily key next to `TAVILY_API_KEY`. You can leave it empty and add it later under Environment. Without a key it works, but Tavily often refuses searches from a shared server, so answers get weaker.
3. Press Deploy Blueprint. After a few minutes, open the address Render shows.

Render does not pick up new code by itself here. Press Manual Deploy, then Deploy latest commit.

Or run it anywhere that has Docker:

```bash
docker build -t axiom .
docker run -p 127.0.0.1:8787:8787 -e TAVILY_API_KEY=your-key axiom
```

On your own host name, publish the port as your host needs it and add `-e AXIOM_PUBLIC_HOST=axiom.example.com`. Axiom refuses calls to any other name.

There is no sign-in. Anyone who has the address can search, and that uses up your key's searches.

### What is different online

- There is no built-in browser, so pages built by scripts may come back short.
- The Docker image is made to fit a server with 512 MB of memory. There it reads one page at a time, the first 2 MB of a web page, and PDFs up to 8 MB, and it answers one demo question at a time. If it is busy it says so. In [a test with large pages and many questions at once](tests/heavy.py) it used at most 175 MB. With 2 GB or more you can lift this by setting `AXIOM_SMALL` to nothing. On your own computer none of this applies.
- A free Render server has a small part of one processor, so it is slower at everything, and some very large pages take too long. It sleeps when nobody uses it.

## Use it from an agent

The same server answers agents:

```bash
curl -s http://127.0.0.1:8787/inspect -H 'content-type: application/json' -d '{"contract":"agent-search/1","url":"https://arxiv.org/pdf/1512.03385","query":"ResNet-152 single-model top-5 error"}'
```

To try it without installing anything, use `https://axiom-auk2.onrender.com` in place of `http://127.0.0.1:8787`. Take a `slice_id` from the reply and send it to `/open` with the same `url`.

## How it works

```
question ──> /find ────> search.py  Tavily or Wikipedia, or a site's own search
                         works.py   finds the original of a cited ruling, RFC or paper
                         library.py finds a company's own report, the Wikipedia table, or the maker's release page
                         prizes.py  finds the official Nobel page of a laureate a question only describes
                         rank.py    fit to the question and role, date, trust
page ──────> /inspect ─> fetch.py   safe download, sign-in, time limits
                         workers.py reads large pages in helper processes, or one at a time on a small server
                         browser.py headless Chromium, only when a page is built by scripts
                         page.py    sections, tables, charts, dates, "outdated" notices
                         safety.py  removes hidden text and orders aimed at an AI
                         needs.py   the prices, limits or protections a job role needs
                         extreme.py most, least, second highest: compares a table's rows
                         facts.py   the line with the date, year, name or designer asked for
                         rank.py    first a part that holds every fact asked for, then whole sections
slice_id ──> /open ────> one piece, word for word
```

Agents often open only the first part listed. So when the facts stand in different places on a page, `/inspect` joins several word-for-word stretches, separated by `[...]`, into one part. A bare table row such as "Born: 12 June 1806" comes with the page's own sentence that says who it is about. When `/find` was asked for a role, the server remembers it for those pages, so `/inspect` with the same question shows the part that role needs. Only the last 2,000 page and question pairs are kept, in memory.

| File | Job |
| --- | --- |
| `server.py` | The three endpoints, limits, errors, and the demo |
| `engine/` | The parts above, and `answer.py`, which the demo uses to compare up to six sources for a question with no link |
| `web/` | The demo page. Plain JavaScript, no build step |
| `tests/` | 331 tests, all on local pages, so no internet or key is needed |
| `bench/` | Measurements on real public pages |

**Safety.** Private and internal addresses are refused, on every redirect too, and again once connected. On your computer the server answers only that computer. Online it answers only at its own address. Other websites can't call it from your browser. Sign-in details go only to their own host. Page text is shown as text, never run as HTML.

**Time limits.** A call is answered or given up within 18.5 seconds, because the contract allows 20. A large PDF gets up to 55 of the 60 seconds the contract allows for large sources. If a page is only half loaded when time runs out, the reply says so with a `partial` warning.

## Measured results

Real public pages, last run on 27 December 2026. Pages change, so your numbers may move a little.

| What was checked | Result | Command |
| --- | --- | --- |
| **The organizers' practice benchmark** (practice only, not the final) | 46 of 55, on run 17, with this engine on a computer, and the same on runs 13 and 14 with slightly older ones. Our first run on these 55 tasks: 19. Two other variants scored 41 and 43 on runs 15 and 16, so they were not used. A few points either way come from the live web | `bash practice.sh` |
| **Our secret exam:** 60 harder questions of 8 kinds. The person changing the engine sees totals only | 37 of 60. A few either way is chance | `bench/exam.py` |
| Our broad set, questions kept aside: 67 of 18 kinds, checked at milestones only | 47 of 67 | `bench/broad.py held-out` |
| Our broad set, questions we worked on | 93 of 100 | `bench/broad.py work` |
| One question asked for three job roles, on 8 products | 7 of 8 after fixes, 3 of 8 on the first try | `bench/broad.py all role2` |
| **As a plain agent works:** short keyword searches, first three results, first piece of each only | 37 of 38 on the questions used for tuning (first version: 22 of 38), and 15 of 17 and 19 of 20 on two later sets, which were also looked at since | `bench/agent.py`, then `held-out`, then `fresh` |
| Hard formats (PDF tables, big tables, long specs): answer in the first piece | 10 of 11 | `bench/probe.py` |
| The same, on pages picked after tuning | 6 of 8 | `bench/probe.py holdout` |
| Near-identical names: the line is about the right thing | 55 of 57 after fixes. The last 19 scored 15 on the first try | `bench/names.py`, then `second`, then `third` |
| `/find` puts the right page first | 18 of 20, and 19 of 20 in the top three | `bench/sources.py`, then `holdout` |
| Company reports: right report first, and the figure in the first three pieces | 8 of 8, and 8 of 8 | `bench/kinds.py filing` |
| Big public tables: right source first, and the row in the first piece | 8 of 8, and 8 of 8 | `bench/kinds.py table` |
| Newest versions on a given day, asked as a long sentence: maker's site first, and both dates in the first three pages | 7 of 7, and 4 of 7 | `bench/kinds.py version` |
| Questions that need two pages, asked as one long sentence: right source first, and all facts in the first three pages | 4 of 4, and 3 of 4 | `bench/kinds.py two` |
| Tokens saved against the whole page | 91% to 99% on 13 pages, with the answer in the first two pieces every time | `bench/measure.py 8787`, then `holdout` |

Run each with `.venv/bin/python`. `measure.py` needs the server running, and one of its 14 links now returns "not found", so 13 are counted.

**The demo's answers to brand new everyday questions are weaker.** On questions it had never seen, checked by hand:

| | Right | Wrong | No answer given |
| --- | --- | --- | --- |
| Question only | 40 of 50 | 9 | 1 |
| Question plus one link | 35 of 58 | 16 | 7 |

After each set we fixed what we could, so those sets score higher now. The table shows the first try, which is the fair number for a new question. No first-try test has been done since the last fixes.

Except for the secret exam, the kept-aside questions and the first-try rows, the engine was improved on these same pages. All rows but the first are our own checks.

## Test

```bash
.venv/bin/pytest -q
```

`bash practice.sh` plays one of the organizers' 50 practice runs. It asks for a name, team and email (or reads them from a local `.team` file), and it can't start a final. It always plays the version tagged `engine-stable`.

## Known limits

- The weakest kind is one question asked for several job roles: 5 of 10 in the secret exam, and none of the 4 such tasks in the practice benchmark.
- In the secret exam, everyday questions (0 of 4) and the newest edition of something (4 of 8) are weak too.
- Some role questions were partly tuned on, one role check was widened after we saw a correct answer it had refused ("512 MiB"), and one exam question was seen by accident. No change was made because of it. The kept-aside total was also used once to find which of several changes had made role answers worse, so it is not perfectly untouched.
- On new versions of Ubuntu, and in Docker, there is no built-in browser, so pages built by scripts may come back short.
- When the computer is badly overloaded, a call can pass 20 seconds. In normal use the slowest was about 18, for a company's yearly report.
- It quotes. It does not reason, add things up, or join facts from several pages. Questions that need a conclusion from two or three pages get the facts, not the conclusion.
- Vague questions about one page ("who built it") are the weakest.
- The best match is not always first, so agents should look at the top three.
- Several sites agreeing is a hint, not proof. A page that is out of date can still win.
- "No longer supported" banners in software docs are not recognised yet.
- PDF tables with stacked headings can lose a heading. Scanned PDFs are reported, not read.
- Wikipedia, Wikidata and other free services refuse callers who ask too often. Axiom then waits, and answers can be weaker for a while.
- Orders aimed at an AI are spotted by wording, mostly in English. New wording can get through, so agents should still treat page text as data.
- Common ways of hiding text are caught, but in a later test of 45 trickier ones (odd units, text moved or shrunk out of view), 31 got through. A fix exists in the variant that was not used.
- Four of the word lists that say what a job role cares about (`ROLES` in `engine/rank.py`) were too narrow, and at least one was shaped by a practice task. That task is still not solved. The lists hold general words, no answers. The variant that was not used leaves them out.
- Originals are looked up only from a formal reference: a US case citation, an RFC or arXiv number, or a paper's exact title in quotes.
- Token counts are estimates, at 4 characters per token.

## Change the name

```bash
bash rename.sh "New name"
```

This changes the demo page, the practice run and these documents.

## Credits

Built with [Claude Code](https://claude.com/claude-code) and [Produck](https://hack.produck.dev). How they were used is in [docs/write-up.md](docs/write-up.md). The Geist font is under the SIL Open Font License 1.1, in `web/fonts/LICENSE.txt`.
