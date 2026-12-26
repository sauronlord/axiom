# Video script (about 2 minutes 30 seconds)

Say the lines in quotes. Do the steps in bold. The limit is 3 minutes, so you have some spare time.

## Before you record

1. Stop the demo if it is running (Ctrl+C in its window), then start it again with `python3 server.py --port 8787`. This loads the latest version.
2. Open http://127.0.0.1:8787/demo in a full window. Close other tabs and turn off notifications.
3. Ask each question below once as a rehearsal. The web changes, so if an answer looks different, change the line you say.

## 1. The problem (0:00 to 0:20)

**Show the front page. Don't click yet.**

> "AI agents search the web with tools made for people. They need one line, and they get the whole page. It's slow, it costs a lot, and the page might be out of date. This is Axiom. It finds the page and gives the agent only the line it needs."

## 2. A question to the whole web (0:20 to 0:55)

**Type `Which state in India has the most people?` and press Enter.** It takes about 7 seconds.

> "I'm asking the live web. Axiom is searching, opening pages and comparing sources."

**When the answer shows, point at the yellow "Uttar Pradesh", then the yellow row on the right, then the list on the left.**

> "It didn't just match words. It read the table, compared the rows and picked the highest. Here is the exact row it came from, and here are the other sources that agree."

## 3. A question with no answer (0:55 to 1:15)

**Click in the question box, select all, type `Who won the 2031 Cricket World Cup?` and press Enter.** It takes about 8 seconds.

> "What if there is no answer? It hasn't happened yet, and Axiom says so. It doesn't make one up."

## 4. One number inside a PDF (1:15 to 1:45)

**Click the Axiom logo at the top left. Click "ResNet-152 error rate, in a PDF".**

> "Now a research paper. The answer is one number in a table on page six."

**Point at the yellow 4.49, then at the 99%. Click "Extract" on the right.**

> "This is all the agent receives: about 38 tokens, word for word. Counting the outline too, that's 99 percent less than reading the whole paper."

## 5. How it works (1:45 to 2:00)

**Click "How it works" at the top.**

> "For an agent it's three calls. Find the page, inspect its parts, open one piece. There's no AI model inside, so every choice can be traced."

## 6. The honest numbers (2:00 to 2:15)

**Click "Accuracy" at the top.**

> "We tested it on questions it had never seen. It got 40 of 50 web questions right the first time. Short, vague questions about one page are weaker, at 35 of 58. In the organizers' practice benchmark it solved 46 of 55 tasks, up from 19."

## 7. Produck (2:15 to 2:30)

**Stay on this page.**

> "We used Produck to get the challenge, and to save our work on fixing wrong answers as a workflow, with the steps, the checks and the dead ends. So the next person doesn't start from zero. Thank you."

## If something goes wrong

- **The web search is refused or slow:** use the PDF part (step 4) first. It doesn't use web search.
- **An answer changed:** say what is on the screen. Don't read a number that isn't there.
- **You run over 3 minutes:** leave out part 3.

*Every question here was run on 27 December 2026 and gave the answer described.*
