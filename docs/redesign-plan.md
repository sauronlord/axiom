# Slice frontend redesign

**Before:** one file, `demo.html`, held all markup, styles and script. It called `POST /demo/compare`. Restore it with `git checkout slice-v1-before-redesign -- demo.html server.py tests`.

**Stays the same:** the engine, `/find`, `/inspect`, `/open`, and every existing field of `/demo/compare`. No framework, build step or CDN.

**Changes**

1. Split into `web/`: `index.html`, `style.css`, `app.js` (search and states), `answer.js` (answer card), `viewer.js` (document), `dom.js` (helpers), and Geist with its licence.
2. `/demo/compare` also returns `parts`, the document as the engine sliced it, so the viewer shows real headings, tables and PDF pages.
3. Flow: hero and search, then a workspace with the answer on the left and the document on the right.

**Design rules**

- Yellow (`--lit`) means "this is the piece" and is used for nothing else.
- Neutral greys, near-black text and buttons. Geist for text, Geist Mono for code.
- Spacing in steps of 4px. Radius 12 for panels, 8 for controls. One soft shadow.
- Motion only answers an action: the highlight sweeps in once, and is off with reduced motion.
- Page text is untrusted, so it is only ever inserted as text.
- Token counts are labelled as estimates and always include the outline step.

**From the references (principles only):** Linear for hierarchy and restraint, Raycast for the compact command-style search, Perplexity for question, answer, source order, Vercel for precise borders and type, SaaSFrame for state patterns.

## Second pass: closer to Linear

The light version is tagged `slice-v2-light`. The page is now dark, with hairline borders, two-tone headings and joined panels. The first screen is a working app window: examples in a sidebar, search along the top, answer and document below. The layout language follows linear.app; its logo, fonts, code, words and images are not used. Everything below the tool is drawn from `web/run.json`, a real saved run.

## Third pass: a search engine first

The Linear-style version is tagged `slice-v3-linear`. The page now opens on one question box with nothing answered. Results appear only after a search, with real progress steps, the quoted line, and every compared source beside it. A question can go to the whole web or to one linked document.
