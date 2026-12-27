# Axiom: the write-up

**Team ONYX:** Mayank Malik and Avni Balhara

## What it does

AI agents search the web with tools made for people. They open a page and get everything on it, when they needed one line.

Axiom gives an agent three small calls. `/find` picks the page. `/inspect` lists what is on it, with the exact line first. `/open` returns only that piece, word for word, with its source.

On 13 long public pages it used 91% to 99% fewer tokens than reading the whole page, and the answer was in the first two pieces every time.

In the organizers' practice benchmark it solved 46 of 55 tasks. Our first run on those tasks solved 19.

## What makes it different

- **It gives the exact line, not a summary.** For a question about a table, that is the row with its headings. For "which has the most", it compares the rows.
- **It reads awkward pages.** Tables in PDFs, very long standards, and pages that only appear after scripts run.
- **It prefers the current page.** If a page says it was replaced, Axiom follows the notice.
- **It doesn't pass on orders.** Commonly hidden text and "ignore your instructions" lines are removed and reported. Cleverer tricks can still get through.
- **It can say no.** Ask who won the 2031 Cricket World Cup and it says that hasn't happened yet.

There is no AI model inside. It is rules and arithmetic, so it costs nothing per question beyond the web search, and every choice can be traced in the code.

## How we used Produck

- **The theme.** `/produck:draw-theme` gave us the challenge: build a search engine for agents. From it we chose the blockers to work on.
- **A saved workflow.** Partway through, the engine found the right page but often quoted the wrong sentence, a caption or a broken table row. Fixing that took many rounds of trying real pages. Produck turned that work into a saved workflow, `improve-page-answer-extraction`, with 11 steps.
- **What the workflow holds.** Checks to run before starting, the order of work, rules such as "never merge while tests fail", and the dead ends. One example: putting single sentences ahead of whole sections made other answers worse, so both had to be ranked together.

To be exact about it: the workflow has been saved once, from one successful run, and Produck still marks it "unverified". We have not run it a second time.

The code was written with Claude Code, directed by the team.

## What we learned

- **Test on questions you haven't seen.** Sets we had already fixed looked nearly perfect. On new questions the first try was 40 of 50 for a question alone, and 35 of 58 for a question about one link.
- **A secret exam keeps you honest.** We wrote 60 harder questions and looked only at the total, never at the misses. The engine gets 37 of 60 there, while it gets 92 of 100 on the questions we worked on.
- **Better on our tests was not better.** A later variant improved all our own numbers, then solved 41 practice tasks instead of 46. We kept the version that had proved itself.
- **Slow sites are a real failure.** Pages that arrive in drips once held a call for 55 seconds. A browser tab that hung while closing could do the same. Both now have firm limits.

## What it can't do yet

It quotes and does not reason. Vague questions such as "who built it" are its weakest. It can't read scanned PDFs, and an out-of-date page can still win. The [README](../README.md) has the full list and every measurement.
