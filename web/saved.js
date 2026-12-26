// The sections under the search tool, drawn from web/run.json: a real run saved by bench/showcase.py.
import { $, bare, cells, copy, el, icon, num, tabs, tidy } from "./dom.js";
import { read } from "./answer.js";

const day = d => new Date(d).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
const host = u => new URL(u).hostname.replace(/^www\./, "");

function ledger(run, again) {
  $("ledger").append(el("div", { class: "line head", "aria-hidden": "true" }, ...["Question", "Answer", "Source", "Tokens read", ""].map(t => el("span", {}, t))),
    ...run.results.map(d => {
      const a = read(d, d.question), used = d.slice_tokens + d.outline_tokens, less = Math.round(100 * (1 - used / d.full_tokens));
      const said = a.whole ? [a.name, ...a.facts.map(c => c.v)].join(", ") : a.value;
      const bar = el("i"); bar.style.setProperty("--w", 100 * used / d.full_tokens + "%");
      return el("div", { class: "line" },
        el("div", { class: "ask" }, icon(d.icon), el("span", {}, d.question)),
        el("div", { class: "said" }, !a.whole && a.name && el("small", {}, [a.name, a.label].filter(Boolean).join(", ")), el("mark", {}, said)),
        el("div", { class: "from" }, el("a", { href: d.url, target: "_blank", rel: "noopener noreferrer" }, host(d.url)), el("small", {}, d.date ? day(d.date) : "No date on page")),
        el("div", { class: "cost" }, el("span", {}, num(d.full_tokens), " to ", el("b", {}, num(used))), el("span", { class: "gauge", "aria-hidden": "true" }, bar), el("small", {}, `${less}% fewer`)),
        el("button", { class: "round", type: "button", title: "Run this again, live", "aria-label": `Run again: ${d.question}`, onclick: () => again(d.url, d.question) }, icon("play")));
    }));
  $("runinfo").textContent = `Saved on ${day(run.date)}. Each answer was found again in its source, fetched separately. Tokens are estimates and include the outline. These twelve were picked as clear examples; for questions it had not seen, look at Accuracy.`;
}

const STEPS = { "/find": ["Find", "Ranks sources for a question, and for the role of the person asking."], "/inspect": ["Inspect", "Lists the parts of one page, with the best match first."], "/open": ["Open", "Returns one part, word for word, with its date and any warnings."] };

function calls(run) {
  const list = $("calls");
  list.append(...run.samples.map((s, i) => el("button", { role: "tab", type: "button", "data-i": i, "aria-controls": "sample", "aria-selected": !i, tabIndex: i ? -1 : 0 },
    el("code", {}, s.path), el("span", {}, el("strong", {}, STEPS[s.path][0] + ". "), STEPS[s.path][1]))));
  let curl = "";
  tabs(list, t => {
    const s = run.samples[t.dataset.i], body = JSON.stringify({ contract: "agent-search/1", ...s.request }, null, 2);
    curl = `curl ${location.origin}${s.path} -H 'content-type: application/json' -d '${body.replaceAll("'", "'\\''")}'`;
    $("req").textContent = `POST ${s.path}\n${body}`;
    $("rep").textContent = JSON.stringify(s.reply, null, 2);
    $("replyname").textContent = s.of > s.shown ? `Reply, first ${s.shown} of ${s.of} ${s.what}` : "Reply";
  })(0);
  $("copycode").onclick = () => copy($("copycode"), curl);
}

function piece(text) {
  const rows = text.split("\n").filter(l => l.startsWith("|")).map(cells);
  if (!rows.length) return el("p", {}, text);
  const last = rows.at(-1), head = rows.length > 1 ? rows[0] : null;
  return el("dl", {}, ...last.map((v, i) => tidy(v) && el("div", {}, head && el("dt", {}, tidy(head[i])), el("dd", {}, tidy(v)))));
}

function handles(run) {
  $("cases").append(...run.handles.map(h => el("article", {},
    el("div", { class: "swap" }, el("div", { class: "was" }, el("small", {}, "Plain reader"), el("p", {}, h.before)), el("div", { class: "now" }, el("small", {}, "Comes back as"), piece(h.after))),
    el("p", { class: "say" }, el("strong", {}, h.name + ". "), h.text, " ", el("a", { href: h.url, target: "_blank", rel: "noopener noreferrer" }, host(h.url))))));
}

function scores(run) {
  const of = ([a, b]) => el("strong", {}, String(a), el("span", {}, ` of ${b}`));
  $("scores").append(
    // Both counts come from the first run of bench/ask.py on questions the engine had not seen, read line by line.
    el("article", {}, of([40, 50]), el("p", {}, "Everyday web questions, first try"), el("small", {}, "Typed the way people type, with no link. 9 of the 10 misses were wrong answers, so check the sources listed.")),
    el("article", {}, of([35, 58]), el("p", {}, "Short questions about one linked page, first try"), el("small", {}, "Often as vague as \u201cwho built it\u201d. The weakest part: 16 misses were wrong answers, 7 were questions it left unanswered.")),
    // The first try happened once, before the fixes it led to, so it cannot be re-run. See bench/names.py, set "third".
    el("article", {}, of([15, 19]), el("p", {}, "Look-alike names, first try"), el("small", {}, `Rows such as Gasherbrum I and Gasherbrum II, on pages new to the engine. After fixing what this showed: ${run.scores.names[0]} of ${run.scores.names[1]}.`)),
    el("article", {}, of(run.scores.formats), el("p", {}, "Hard formats, answer in the first part"), el("small", {}, "PDFs, long standards, laws and big tables that were never used for tuning.")),
    el("article", {}, of(run.scores.sources), el("p", {}, "Web searches, right page first"), el("small", {}, "The same product asked about by three roles, and rulings, standards and papers that others quote. The checker was widened once, to accept the court archive used here.")));
}

export function showSaved(run, again) {
  ledger(run, again); calls(run); handles(run); scores(run);
  $("saved").hidden = false;
  if (location.hash) document.querySelector(location.hash)?.scrollIntoView();
}
