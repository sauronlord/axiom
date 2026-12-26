// The search tool, and the states it can be in: idle, loading, done, none, error.
import { $, NAME, calm, el, icon, tabs } from "./dom.js";
import { read, showAnswer, showLoading, showMessage, showSavings } from "./answer.js";
import { clearDocument, jump, showDocument, showExtract } from "./viewer.js";
import { showSaved } from "./saved.js";

document.title = NAME;
document.querySelectorAll("[data-name]").forEach(n => { n.textContent = NAME; });

const load = name => fetch(`/demo/assets/${name}.json`).then(r => r.json());
const EXAMPLES = await load("examples");
const q = $("q"), url = $("url"), card = $("card"), body = document.body;
let running = null;

// ---------- search box ----------
const fit = () => { q.style.height = "auto"; q.style.height = q.scrollHeight + "px"; };
const hint = (text, field) => { $("hint").textContent = text; [q, url].forEach(x => x.setAttribute("aria-invalid", x === field)); field?.focus(); };
q.addEventListener("input", () => { fit(); hint(""); });
url.addEventListener("input", () => hint(""));
addEventListener("resize", fit);
q.addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("f").requestSubmit(); } });

function ask(link, question) { url.value = link; q.value = question; fit(); hint(""); search(); }

for (const group of new Set(EXAMPLES.map(x => x.group)))
  $("tries").append(el("div", { role: "group", "aria-label": group }, el("h3", {}, group), ...EXAMPLES.filter(x => x.group === group).map(x =>
    el("button", { type: "button", title: x.question, onclick: () => ask(x.url, x.question) }, icon(x.icon), el("span", {}, x.label)))));

const toSearch = () => { scrollTo({ top: 0, behavior: calm.matches ? "instant" : "smooth" }); q.focus({ preventScroll: true }); q.select(); };
$("focus").onclick = $("again").onclick = toSearch;
if (!/Mac|iPhone|iPad/.test(navigator.platform)) $("kbd").textContent = "Ctrl K";
addEventListener("keydown", e => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); toSearch(); }
  if (e.key === "Escape" && running) cancel();
});

// ---------- search ----------
$("f").addEventListener("submit", e => { e.preventDefault(); search(); });

function state(name) {
  body.dataset.state = name;
  $("work").hidden = name === "idle";
  card.setAttribute("aria-busy", name === "loading");
}

function cancel() { running?.abort(); running = null; state("idle"); q.focus(); }

async function search(first = false) {
  const link = url.value.trim(), question = q.value.trim();
  if (!link) return hint("Paste a link to the document first.", url);
  if (!/^https?:\/\/[^\s/]+\.[^\s]+/i.test(link)) return hint("That link needs to start with http:// or https://.", url);
  if (!question) return hint("Type what you want to find in it.", q);
  running?.abort();
  const me = running = new AbortController(), began = Date.now();
  document.querySelectorAll("#tries button").forEach((b, i) => b.setAttribute("aria-pressed", EXAMPLES[i].url === link && EXAMPLES[i].question === question));
  state("loading");
  $("savings").hidden = true; $("notes").replaceChildren(); showTab(0);
  $("doc").textContent = "Opening document"; $("host").textContent = link.replace(/^https?:\/\//, "");
  $("kind").setAttribute("href", /pdf/i.test(link) ? "#i-pdf" : "#i-web");
  clearDocument();
  const tick = showLoading(card, link, cancel), clock = setInterval(() => tick(Math.round((Date.now() - began) / 1000)), 1000);
  if (!first && innerWidth < 1180) $("work").scrollIntoView({ behavior: calm.matches ? "instant" : "smooth", block: "start" });
  try {
    const r = await fetch("/demo/compare", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ url: link, query: question }), signal: me.signal });
    const d = await r.json();
    if (me !== running) return;
    if (d.error) throw Object.assign(new Error(d.error.message), { code: d.error.code });
    show(d, question);
    if (!first) card.focus({ preventScroll: true });
  } catch (err) {
    if (me === running && err.name !== "AbortError") failed(err);
  } finally {
    clearInterval(clock);
    if (me === running) running = null;
  }
}

function show(d, question) {
  d.pdf = /^Page \d+\b/.test(d.parts[0]?.title || "");
  $("kind").setAttribute("href", d.pdf ? "#i-pdf" : "#i-web");
  // Some files carry only a number or nothing as their title
  const named = /\p{L}{3}/u.test(d.title) ? d.title : d.pdf ? d.parts[0].title.replace(/^Page \d+(: | > )?/, "") : "";
  $("doc").textContent = named || new URL(d.url).pathname.split("/").filter(Boolean).pop() || new URL(d.url).hostname; $("host").textContent = d.url.replace(/^https?:\/\//, "");
  const found = d.found && !d.missing.length, a = read(d, question), target = showDocument(d, found ? a.line : null);
  showExtract(d, a.line);
  $("t-cut").disabled = !found;
  if (found) {
    state("done");
    showAnswer(card, d, question, a, () => { showTab(0); jump(); if (innerWidth < 1180) $("viewer").scrollIntoView({ behavior: calm.matches ? "instant" : "smooth" }); });
    showSavings($("savings"), d);
  } else {
    state("none");
    showMessage(card, {
      name: "search", title: d.missing.length ? `This document never mentions ${d.missing.join(" or ")}` : "No answer in this document",
      text: d.missing.length ? "So there is nothing to quote. Check the name, or try a document that covers it." : "None of its lines match your question. Try the words the document itself would use.",
      acts: [["Change the question", toSearch], ["Show the closest section", () => { jump(target); if (innerWidth < 1180) $("viewer").scrollIntoView(); }]],
    });
  }
  $("notes").replaceChildren(...d.warnings.filter(w => !/never mentions/.test(w.detail)).map(w => el("p", {}, icon("alert"), el("span", {}, w.detail))));
}

const TITLES = { blocked: "That site can't be read", not_found: "That page doesn't exist", unsupported: "That link can't be read" };
function failed(err) {
  state("error");
  const offline = err instanceof TypeError;
  showMessage(card, {
    name: "alert", title: offline ? `${NAME} isn't running` : TITLES[err.code] || "The document didn't load",
    text: offline ? "Start server.py in Terminal, then try again." : err.message,
    acts: [["Try again", () => search()], ["Change the link", () => { toSearch(); url.focus({ preventScroll: true }); url.select(); }]],
  });
  card.focus({ preventScroll: true });
}

// ---------- document tabs ----------
const showTab = tabs(document.querySelector("#viewer .tabs"), t => {
  const cut = t.id === "t-cut";
  $("cut").hidden = !cut; document.querySelector(".desk").hidden = cut;
});

// Opens on a real result, fetched live like any other search.
[url.value, q.value] = [EXAMPLES[0].url, EXAMPLES[0].question];
fit();
search(true);

// The rest of the page shows a saved run, made by bench/showcase.py.
load("run").then(run => showSaved(run, (link, question) => { scrollTo({ top: 0, behavior: calm.matches ? "instant" : "smooth" }); ask(link, question); }))
  .catch(() => document.querySelectorAll("nav").forEach(n => n.remove()));
