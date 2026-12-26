// The search box, and the states of a search: idle, loading, done, none, error.
import { $, NAME, calm, el, icon, put, tabs } from "./dom.js";
import { read, showAnswer, showLoading, showMessage, showSavings, showSources, showSteps } from "./answer.js";
import { clearDocument, jump, showDocument, showExtract } from "./viewer.js";
import { showSaved } from "./saved.js";

document.title = NAME;
document.querySelectorAll("[data-name]").forEach(n => { n.textContent = NAME; });

const TRY = [
  ["The web", ["What is the current RBI repo rate?"], ["When is Diwali in 2027?"], ["How many Lok Sabha seats does Uttar Pradesh have?"], ["How much does GitHub Copilot Pro cost per month?"]],
  ["One document", ["ResNet-152 single-model top-5 error on ImageNet validation", "https://arxiv.org/pdf/1512.03385", "ResNet-152 error rate, in a PDF"], ["Shenzhen Metro number of stations", "https://en.wikipedia.org/wiki/List_of_metro_systems", "Shenzhen Metro stations, in a big table"]],
];
const q = $("q"), url = $("url"), card = $("card"), body = document.body;
const seen = new Map();  // results of this visit, so Back does not search again
let running = null;

// ---------- search box ----------
const fit = () => { q.style.height = "auto"; q.style.height = q.scrollHeight + "px"; };
const hint = (text, field) => { $("hint").textContent = text; [q, url].forEach(x => x.setAttribute("aria-invalid", x === field)); field?.focus(); };
q.addEventListener("input", () => { fit(); hint(""); });
url.addEventListener("input", () => hint(""));
addEventListener("resize", fit);
q.addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("f").requestSubmit(); } });

const fill = (question, link = "") => { q.value = question; url.value = link; fit(); hint(""); };
const top = () => scrollTo({ top: 0, behavior: calm.matches ? "instant" : "smooth" });
const go = (question, link) => { top(); fill(question, link); submit(); };

for (const [group, ...asks] of TRY)
  $("tries").append(el("div", { role: "group", "aria-label": group }, el("h2", {}, group), ...asks.map(([question, link, label]) =>
    el("button", { type: "button", title: question, onclick: () => go(question, link) }, label || question))));

const toSearch = () => { top(); q.focus({ preventScroll: true }); q.select(); };
$("focus").onclick = $("again").onclick = toSearch;
if (!/Mac|iPhone|iPad/.test(navigator.platform)) $("kbd").textContent = "Ctrl K";
addEventListener("keydown", e => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); toSearch(); }
  if (e.key === "Escape" && running) cancel();
});

// ---------- address bar: ?q=question&url=link can be shared, and Back works ----------
const address = () => { const p = new URLSearchParams(location.search); return [p.get("q") || "", p.get("url") || ""]; };

$("f").addEventListener("submit", e => { e.preventDefault(); submit(); });
function submit() {
  const question = q.value.trim(), link = url.value.trim();
  if (question.length < 2) return hint("Type a question first.", q);
  if (link && !/^https?:\/\/[^\s/]+\.[^\s]+/i.test(link)) return hint("That link needs to start with http:// or https://.", url);
  const to = "?" + new URLSearchParams(link ? { q: question, url: link } : { q: question });
  if (to !== location.search) history.pushState(null, "", to);
  seen.delete(key(question, link));
  search(question, link);
}

function restore() {
  const [question, link] = address();
  fill(question, link);
  if (question) return search(question, link, true);
  running?.abort(); running = null; state("idle"); q.focus({ preventScroll: true });
}
addEventListener("popstate", e => { if (address().join("\n") !== shown) restore(); });
document.querySelector(".logo").onclick = e => { if (e.metaKey || e.ctrlKey) return; e.preventDefault(); history.pushState(null, "", location.pathname); restore(); top(); };

// ---------- search ----------
let shown = null;
const key = (question, link) => question + "\n" + link;

function state(name) {
  body.dataset.state = name;
  $("work").hidden = name === "idle";
  if (name === "idle") shown = "\n";
  document.title = name === "idle" ? NAME : `${q.value.trim()} - ${NAME}`;
  card.setAttribute("aria-busy", name === "loading");
}

function cancel() { running?.abort(); running = null; history.pushState(null, "", location.pathname); state("idle"); q.focus(); }

const post = (path, data, signal) => fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data), signal });
const checked = d => { if (d.error) throw Object.assign(new Error(d.error.message), { code: d.error.code }); return d; };

/** Reads the search as it happens: one line of JSON for each step, the last one holds the result. */
async function stream(question, signal, onStep) {
  const r = await post("/demo/ask", { query: question }, signal);
  if (!r.ok) checked(await r.json());
  const reader = r.body.pipeThrough(new TextDecoderStream()).getReader();
  for (let rest = ""; ;) {
    const { value, done } = await reader.read();
    if (done) throw Object.assign(new Error("The search stopped before it finished."), { code: "internal" });
    const lines = (rest + value).split("\n");
    rest = lines.pop();
    for (const l of lines) { const m = checked(JSON.parse(l)); if (m.done) return m.done; onStep(m); }
  }
}

function begin(link) {
  state("loading");
  $("savings").hidden = $("sources").hidden = true; put($("notes")); showTab(0); body.classList.remove("no-doc");
  $("doc").textContent = link ? "Opening document" : "The source opens here"; $("host").textContent = link.replace(/^https?:\/\//, "");
  $("kind").setAttribute("href", /pdf/i.test(link) ? "#i-pdf" : "#i-web");
  clearDocument();
}

async function search(question, link, back = false) {
  running?.abort();
  const me = running = new AbortController(), began = Date.now(), id = key(question, link);
  shown = id;
  let clock;
  try {
    let d = back && seen.get(id);
    if (!d) {
      begin(link);
      if (link) {
        const tick = showLoading(card, link, cancel);
        clock = setInterval(() => tick(Math.round((Date.now() - began) / 1000)), 1000);
        d = checked(await (await post("/demo/compare", { url: link, query: question }, me.signal)).json());
      } else d = await stream(question, me.signal, showSteps(card, question, cancel));
      seen.set(id, d);
    }
    if (me !== running) return;
    link ? showOne(d, question) : showWeb(d, question);
    card.focus({ preventScroll: true });
  } catch (err) {
    if (me === running && err.name !== "AbortError") failed(err, link);
  } finally {
    clearInterval(clock);
    if (me === running) running = null;
  }
}

// ---------- results ----------
const small = () => innerWidth < 1180;
const toViewer = () => { if (small()) $("viewer").scrollIntoView({ behavior: calm.matches ? "instant" : "smooth" }); };
const notes = list => put($("notes"), ...list.map(t => el("p", {}, icon("alert"), el("span", {}, t))));

/** Fills the document side and returns what the marked passage says. */
function openDocument(d, question, found) {
  d.pdf = /^Page \d+\b/.test(d.parts[0]?.title || "");
  $("kind").setAttribute("href", d.pdf ? "#i-pdf" : "#i-web");
  // Some files carry only a number or nothing as their title
  const named = /\p{L}{3}/u.test(d.title) ? d.title : d.pdf ? d.parts[0].title.replace(/^Page \d+(: | > )?/, "") : "";
  $("doc").textContent = named || new URL(d.url).pathname.split("/").filter(Boolean).pop() || new URL(d.url).hostname; $("host").textContent = d.url.replace(/^https?:\/\//, "");
  const a = read(d, question), target = showDocument(d, found ? a.line : null);
  showExtract(d, a.line);
  $("t-cut").disabled = !found;
  return [a, target];
}

function showOne(d, question) {
  $("sources").hidden = true; body.classList.remove("no-doc");
  const found = d.found && !d.missing.length;
  state(found ? "done" : "none");  // before drawing, so the document has its final size
  const [a, target] = openDocument(d, question, found);
  if (found) {
    showAnswer(card, d, question, a, () => { showTab(0); jump(); toViewer(); });
    showSavings($("savings"), d);
  } else {
    $("savings").hidden = true;
    showMessage(card, {
      name: "search", title: d.missing.length ? `This document never mentions ${d.missing.join(" or ")}` : "No answer in this document",
      text: d.missing.length ? "So there is nothing to quote. Check the name, or search the whole web instead." : `${NAME} found no line that clearly answers this, so it won't guess. Try other words, or look at the closest section.`,
      acts: [["Search the web instead", () => go(question)], ["Show the closest section", () => { jump(target); toViewer(); }]],
    });
  }
  notes(d.warnings.filter(w => !/never mentions/.test(w.detail)).map(w => w.detail));
}

function agreement(d) {
  if (!d.kind) return "";
  const hosts = v => new Set(d.sources.filter(s => s.verdict === v).map(s => s.host)).size, same = hosts("agrees"), other = hosts("other");
  if (other && other >= same) return `Sources differ. ${same ? `${same} more agree${same === 1 ? "s" : ""}, ` : ""}${other} say${other === 1 ? "s" : ""} something else, so compare them before you rely on this.`;
  if (same) return `${same} more source${same === 1 ? "" : "s"} agree${same === 1 ? "s" : ""}${other ? `, ${other} say${other === 1 ? "s" : ""} something else` : ""}.`;
  return "No other source confirms this, so check it before you rely on it.";
}

function showWeb(d, question) {
  const found = d.best !== null, n = d.sources.length;
  body.classList.toggle("no-doc", !found);
  state(found ? "done" : "none");
  const warned = d.fallback ? ["The main web search did not answer, so only Wikipedia was searched."] : [];
  if (n) showSources($("sources"), d.sources, d.best, pick); else $("sources").hidden = true;
  if (found) {
    draw(d.view, agreement(d));
  } else {
    showMessage(card, d.refused ? {
      name: "alert", title: d.refused === "limit" ? "The web search limit is used up" : "Web search can't be reached",
      text: d.refused === "limit" ? "Try again later, or paste a link: searching one page or PDF still works." : "Check the internet connection and try again.",
      acts: [["Try again", () => submit()], ["Search one page instead", () => { toSearch(); url.focus({ preventScroll: true }); }]],
    } : {
      name: "search", title: d.not_yet ? `${d.not_yet} hasn't happened yet` : "No reliable answer found",
      text: d.not_yet ? "So nobody can know the answer yet. The closest pages are listed here." : n ? `${NAME} read ${n} pages and none of them clearly answers this, so it won't guess. ${d.sources.some(s => s.line) ? "Open one to see its closest line, or word" : "Check the names, or word"} the question differently.` : "The search found no pages for this. Try other words.",
      acts: [["Change the question", toSearch]],
    });
    notes(warned);
  }
  if (found) savings(); else $("savings").hidden = true;

  function savings() { showSavings($("savings"), { full_tokens: d.full_tokens, slice_tokens: d.answer_tokens, outline_tokens: d.read_tokens - d.answer_tokens }, n); }
  function draw(view, says) {
    const [a] = openDocument(view, question, true);
    showAnswer(card, view, question, a, () => { showTab(0); jump(); toViewer(); }, says);
    notes([...warned, ...view.warnings.map(w => w.detail)]);
  }
  /** Shows the line another source gave, in that source. */
  async function pick(i) {
    const s = d.sources[i], now = shown, buttons = [...$("sources").querySelectorAll("button")];
    buttons.forEach((b, j) => b.setAttribute("aria-pressed", i === j));
    try {
      const view = i === d.best ? d.view : checked(await (await post("/demo/compare", { url: s.url, query: question, slice_id: s.slice_id, line: s.line })).json());
      if (now !== shown || buttons[i].getAttribute("aria-pressed") !== "true") return;
      body.classList.remove("no-doc"); state("done"); showTab(0);
      draw(view, i === d.best ? agreement(d) : found ? s.verdict === "agrees" ? "This source agrees with the answer." : "This source is not the chosen answer." : "This is only the closest line, not a reliable answer.");
      if (small()) card.scrollIntoView({ behavior: calm.matches ? "instant" : "smooth" });
    } catch (err) { if (now === shown) failed(err, s.url); }
  }
}

const TITLES = { blocked: "That site can't be read", not_found: "That page doesn't exist", unsupported: "That link can't be read" };
function failed(err, link) {
  state("error"); $("sources").hidden = $("savings").hidden = true; notes([]);
  const offline = err instanceof TypeError;
  showMessage(card, {
    name: "alert", title: offline ? `${NAME} isn't running` : link && TITLES[err.code] || (link ? "The document didn't load" : "The search didn't finish"),
    text: offline ? "Start server.py in Terminal, then try again." : err.message,
    acts: [["Try again", () => submit()], link ? ["Change the link", () => { toSearch(); url.focus({ preventScroll: true }); url.select(); }] : ["Change the question", toSearch]],
  });
  card.focus({ preventScroll: true });
}

// ---------- document tabs ----------
const showTab = tabs(document.querySelector("#viewer .tabs"), t => {
  const cut = t.id === "t-cut";
  $("cut").hidden = !cut; document.querySelector(".desk").hidden = cut;
});

restore();

// The rest of the page shows a saved run, made by bench/showcase.py.
fetch("/demo/assets/run.json").then(r => r.json()).then(run => showSaved(run, (link, question) => go(question, link)))
  .catch(() => document.querySelectorAll("nav").forEach(n => n.remove()));
