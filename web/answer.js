// The answer card: what was found, where it came from and what it cost.
import { NAME, bare, cells, copy, el, icon, num, put, tidy } from "./dom.js";

const stems = t => (t.toLowerCase().match(/[\p{L}\p{N}]+(?:-\p{N}+)?/gu) || []).filter(x => x.length > 2).map(x => x.slice(0, 5));

/** Turns the reply into { line, value, name, label, facts } for a table row, or { line, value } for a sentence. */
export function read(d, question) {
  const exact = d.slice.title.match(/^Exact match: ([^]*) \[([^]*)\]$/);
  const start = (d.slice.line || (exact ? exact[1] : d.slice.content.split("\n")[0])).replace(/\.\.\.$/, "");
  const place = (exact ? exact[2] : d.slice.title).replace(/^Start of page \(part (\d+ of \d+)\)$/, "Part $1").replace(/ \(table\)$/, "");
  if (d.slice.kind !== "table") return { line: start, value: start, place };

  const rows = d.slice.content.split("\n").filter(l => l.startsWith("|")).map(l => [l, cells(l)]);
  const [line, row] = rows.find(([l], i) => i && bare(l) && bare(l).startsWith(bare(start))) || rows[2] || rows[0];
  const title = rows[0][1].length === 2 && rows[0][1][0] === rows[0][1][1];  // a fact box repeats its title over both columns
  const head = rows[0][1], named = !title && !head.some(h => /^[\d.,%-]+$/.test(h)), want = new Set(stems(question));
  // The column the question asks for, when exactly one heading fits best
  const score = head.map((h, i) => named && i ? stems(h).filter(x => want.has(x)).length : 0), top = Math.max(...score);
  const best = top && score.filter(x => x === top).length === 1 ? score.indexOf(top) : -1;
  const filled = row.map((v, i) => ({ i, v: tidy(v), h: named ? tidy(head[i] || "") : "" })).filter(c => c.v && c.v !== "-");
  // The row is named by its first cell when the question mentions it, else by its first cell with words
  const key = filled[0]?.v.length > 1 && bare(question).includes(bare(filled[0].v)) ? filled[0] : filled.find(c => /\p{L}/u.test(c.v)) || filled[0], hit = filled.find(c => c.i === best);
  // The row won a comparison, so its name is the answer and the figures are the reason
  if (d.name) return { line, place, name: d.name, facts: filled.filter(c => c.v !== d.name), whole: true, note: d.note };
  // "Default: | 60s" is a label and its value, not a table with headings
  if (filled.length === 2 && (title || /:$/.test(filled[0].v))) return { line, place, value: filled[1].v, name: filled[0].v.replace(/:$/, ""), label: "", facts: [] };
  if (hit && hit !== key) return { line, place, value: hit.v, label: hit.h, name: key?.v, facts: filled.filter(c => c !== hit && c !== key) };
  return { line, place, name: key?.v, facts: filled.filter(c => c !== key), whole: true };
}

const facts = list => el("dl", { class: "facts" }, ...list.map(c => el("div", {}, el("dt", {}, c.h || "Value"), el("dd", {}, c.v))));

/** Opens the source as near to the answer as the browser can. */
function deepLink(d, a) {
  if (!/^https?:/.test(d.url)) return "#";
  const page = d.slice.title.match(/\bPage (\d+)\b/), pdf = d.pdf;
  if (pdf) return page ? `${d.url}#page=${page[1]}` : d.url;
  if (d.slice.kind === "table" || d.url.includes("#")) return d.url;
  const words = a.line.replace(/\[\d+\]/g, "").trim().split(/\s+/).slice(0, 7).join(" ");
  return `${d.url}#:~:text=${encodeURIComponent(words).replaceAll("-", "%2D")}`;
}

export function showAnswer(card, d, question, a, onShow, agreement) {
  const mark = t => el("mark", {}, t), long = (a.value || "").length;
  const main = a.whole
    ? el("div", { class: "found row-answer" }, el("p", { class: "value" }, mark(a.name || a.line)), a.note && el("p", { class: "why" }, a.note), facts(a.facts))
    : a.name
      ? el("div", { class: "found" }, el("p", { class: "about" }, a.name, a.label && el("span", {}, a.label)), el("p", { class: a.value.length > 14 ? "value mid" : "value big" }, mark(a.value)), a.facts.length ? facts(a.facts) : null)
      : el("div", { class: "found" }, el("p", { class: long > 260 ? "value tiny" : long > 120 ? "value small" : "value" }, mark(a.value)));
  const date = d.date && new Date(d.date).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
  const text = [a.whole ? [a.name, ...a.facts.map(c => `${c.h || "Value"}: ${c.v}`)].join("\n") : a.name ? `${[a.name, a.label].filter(Boolean).join(", ")}: ${a.value}` : a.value, `Source: ${a.place}, ${d.url}`].join("\n");
  const button = el("button", { class: "btn", type: "button", id: "copy", onclick: () => copy(button, text) }, icon("copy"), el("span", {}, "Copy with source"));
  put(card,
    el("h2", { class: "asked" }, question),
    main,
    agreement && el("p", { class: "agreement" }, agreement),
    el("div", { class: "source" },
      el("button", { type: "button", class: "cite", title: "Show this passage in the document", onclick: onShow }, icon(d.pdf ? "pdf" : d.slice.kind === "table" ? "table" : "web"),
        el("span", {}, el("strong", {}, agreement === undefined ? (/^(?:Table|Start of page)$/.test(a.place) ? d.title || a.place : a.place) : d.title || a.place), el("small", {}, new URL(d.url).hostname, date ? `, dated ${date}` : ", no date found")), icon("target"))),
    el("div", { class: "acts" }, button, el("a", { class: "btn quiet", href: deepLink(d, a), target: "_blank", rel: "noopener noreferrer" }, icon("out"), el("span", {}, "Open source"))));
}

/** Two bars on one scale: everything on the page, and everything the agent reads instead. */
export function showSavings(box, d, web) {
  const all = d.slice_tokens + d.outline_tokens, less = Math.round(100 * (1 - all / d.full_tokens)), max = Math.max(all, d.full_tokens);
  const bar = (name, total, ...parts) => el("div", { class: "bar-row" }, el("div", {}, el("span", {}, name), el("b", {}, num(total))),
    el("div", { class: "track" }, ...parts.map(([cls, n]) => { const i = el("i", { class: cls }); i.style.setProperty("--w", 100 * n / max + "%"); return i; })));
  put(box,
    el("div", { class: "headline" }, el("strong", {}, less > 0 ? `${less}%` : "0%"), el("p", {}, less > 0 ? web ? `fewer tokens than reading all ${web} pages` : "fewer tokens than reading the whole document" : "saved. This document is short enough to read whole.", el("small", {}, "Estimated"))),
    el("div", { class: "bars" }, bar(web ? `All ${web} pages` : "Whole document", d.full_tokens, ["whole", d.full_tokens]), bar(`With ${NAME}`, all, ["outline", d.outline_tokens], ["piece", d.slice_tokens])),
    el("ul", { class: "legend" }, el("li", { class: "outline" }, `${web ? "Search and outlines" : "Outline"} ${num(d.outline_tokens)}`), el("li", { class: "piece" }, `${web ? "Passages" : "Answer"} ${num(d.slice_tokens)}`)));
  box.hidden = false;
}

export function showLoading(card, url, onCancel) {
  let host = "the document";
  try { host = new URL(url).hostname; } catch { /* the engine will say what is wrong with it */ }
  const status = el("p", { class: "status" }, el("span", { class: "scan", "aria-hidden": "true" }), el("span", {}, `Reading ${host}`));
  put(card, status, el("div", { class: "ghost", "aria-hidden": "true" }, el("i"), el("i"), el("i")),
    el("div", { class: "acts" }, el("button", { class: "btn quiet", type: "button", onclick: onCancel }, "Cancel")));
  return seconds => { status.lastChild.textContent = seconds < 5 ? `Reading ${host}` : `Still reading ${host}. Long documents can take up to a minute (${seconds}s).`; };
}

/** Real steps of a web search. Returns a function that takes each step as the server reports it. */
export function showSteps(card, question, onCancel) {
  const steps = [["Searching the web", "scan"], ["Reading pages", ""], ["Comparing what they say", ""]].map(([t]) => el("li", {}, el("span", { class: "scan", "aria-hidden": "true" }), el("span", {}, t)));
  let at = 0, read = 0, of = 0;
  const say = (i, text) => { steps[i].lastChild.textContent = text; };
  const move = i => { at = i; steps.forEach((n, j) => { n.className = j < at ? "past" : j === at ? "active" : ""; if (j < at) n.firstChild.replaceWith(icon("check")); }); };
  move(0);
  put(card, el("h2", { class: "asked" }, question), el("ol", { class: "steps-live" }, ...steps),
    el("div", { class: "acts" }, el("button", { class: "btn quiet", type: "button", onclick: onCancel }, "Cancel")));
  return ({ step, what }) => {
    if (step === "found") say(0, `Found ${what[0]} pages${what[1] === "wikipedia" ? " on Wikipedia" : ""}`);
    if (step === "reading") { of = what[0]; move(1); say(1, `Reading ${of} pages`); }
    if (step === "read" && at === 1) say(1, `Read ${++read} of ${of} pages, latest ${what[0]}`);
    if (step === "compare") { say(1, `Read ${read} of ${of} pages`); move(2); say(2, `Comparing the best ${what[0]}`); }
  };
}

const VERDICT = { answer: "Answer", agrees: "Agrees", other: "Says something else", related: "Related", silent: "Does not mention it" };

/** The pages that were compared, each with its own best line. */
export function showSources(box, sources, at, onPick) {
  put(box, el("h2", {}, `${sources.length} sources compared`), el("ol", {}, ...sources.map((s, i) => {
    const row = s.kind === "table" ? cells(s.line).map(tidy).filter(Boolean).join(", ") : s.line;
    return el("li", {}, el("button", { type: "button", class: "from-" + s.verdict, "aria-pressed": i === at, disabled: !s.line, onclick: () => onPick(i) },
      el("span", { class: "who" }, el("strong", {}, s.host), el("small", {}, VERDICT[s.verdict])), row && el("span", { class: "says" }, row)));
  })));
  box.hidden = false;
}

export function showMessage(card, { name, title, text, acts }) {
  put(card, el("div", { class: "message" }, icon(name), el("div", {}, el("h2", {}, title), el("p", {}, text),
    el("div", { class: "acts" }, ...acts.map(([label, run], i) => el("button", { class: i ? "btn quiet" : "btn", type: "button", onclick: run }, label))))));
}
