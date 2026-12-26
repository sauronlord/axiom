// Search, and the states it can be in: idle, loading, done, none, error.
import { $, calm, copy, el, icon, tabs } from "./dom.js";
import { read, showAnswer, showLoading, showMessage, showSavings } from "./answer.js";
import { clearDocument, jump, showDocument, showExtract } from "./viewer.js";

const NAME = "Slice"; // change the product name here
document.title = NAME;
document.querySelectorAll("[data-name]").forEach(n => { n.textContent = NAME; });

const EXAMPLES = [
  ["pdf", "Research PDF", "https://arxiv.org/pdf/1512.03385", "ResNet-152 single-model top-5 error on ImageNet validation"],
  ["table", "Large table", "https://en.wikipedia.org/wiki/List_of_countries_and_dependencies_by_population", "population of Iceland"],
  ["web", "Pricing page", "https://developers.cloudflare.com/workers/platform/pricing/", "Workers KV keys read on the paid plan"],
  ["long", "Long standard", "https://www.rfc-editor.org/rfc/rfc6749.html", "maximum lifetime recommended for authorization code"],
];
const q = $("q"), url = $("url"), card = $("card"), body = document.body;
let running = null;

// ---------- search box ----------
const fit = () => { q.style.height = "auto"; q.style.height = q.scrollHeight + "px"; };
const hint = (text, field) => { $("hint").textContent = text; [q, url].forEach(x => x.setAttribute("aria-invalid", x === field)); field?.focus(); };
q.addEventListener("input", () => { fit(); hint(""); });
url.addEventListener("input", () => hint(""));
addEventListener("resize", fit);
q.addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("f").requestSubmit(); } });

$("tries").append(...EXAMPLES.map(([name, label, link, question]) =>
  el("button", { type: "button", onclick: () => { url.value = link; q.value = question; fit(); hint(""); search(); } }, icon(name), el("span", {}, el("strong", {}, label), el("small", {}, question)))));

const toSearch = () => { scrollTo({ top: 0, behavior: calm.matches ? "instant" : "smooth" }); q.focus({ preventScroll: true }); q.select(); };
$("focus").onclick = toSearch;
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
  document.querySelectorAll("#tries button").forEach((b, i) => b.setAttribute("aria-pressed", EXAMPLES[i][2] === link && EXAMPLES[i][3] === question));
  state("loading");
  $("savings").hidden = true; $("notes").replaceChildren(); showTab(0);
  $("doc").textContent = "Opening document"; $("host").textContent = link.replace(/^https?:\/\//, "");
  $("kind").setAttribute("href", /pdf/i.test(link) ? "#i-pdf" : "#i-web");
  clearDocument();
  const tick = showLoading(card, link, cancel), clock = setInterval(() => tick(Math.round((Date.now() - began) / 1000)), 1000);
  if (!first && innerWidth < 1000) $("work").scrollIntoView({ behavior: calm.matches ? "instant" : "smooth", block: "start" });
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
    showAnswer(card, d, question, a, () => { showTab(0); jump(); if (innerWidth < 1000) $("viewer").scrollIntoView({ behavior: calm.matches ? "instant" : "smooth" }); });
    showSavings($("savings"), d);
  } else {
    state("none");
    showMessage(card, {
      name: "search", title: d.missing.length ? `This document never mentions ${d.missing.join(" or ")}` : "No answer in this document",
      text: d.missing.length ? "So there is nothing to quote. Check the name, or try a document that covers it." : "None of its lines match your question. Try the words the document itself would use.",
      acts: [["Change the question", toSearch], ["Show the closest section", () => { jump(target); if (innerWidth < 1000) $("viewer").scrollIntoView(); }]],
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

// ---------- API examples, written for wherever this page is served from ----------
const CALLS = {
  "/find": { query: "Cloudflare Workers paid plan", role: "finance", freshness: null },
  "/inspect": { url: EXAMPLES[2][2], query: EXAMPLES[2][3] },
  "/open": { url: EXAMPLES[2][2], slice_id: "from /inspect" },
};
$("calls").append(...Object.keys(CALLS).map((k, i) => el("button", { role: "tab", type: "button", "aria-selected": !i, "aria-controls": "curl", tabIndex: i ? -1 : 0 }, k)));
tabs($("calls"), t => {
  const data = JSON.stringify({ contract: "agent-search/1", ...CALLS[t.textContent] }, null, 2);
  $("curl").textContent = `curl ${location.origin}${t.textContent} \\\n  -H 'content-type: application/json' \\\n  -d '${data}'`;
})(0);
$("copycode").onclick = () => copy($("copycode"), $("curl").textContent);

// Opens on a real result, fetched live like any other search.
[url.value, q.value] = EXAMPLES[0].slice(2);
fit();
search(true);
