// The document, laid out from the parts the engine read, with a map of the whole thing beside it.
import { $, bare, calm, cells, el, tidy } from "./dom.js";

const page = $("page"), map = $("map"), back = $("back");
let hit = null, blocks = [], queued = 0;

function tableOf(lines, wanted) {
  const rows = lines.map(l => [l, cells(l)]), head = rows[0][1], body = rows.slice(1).filter(([, c]) => !c.every(x => /^:?-+:?$/.test(x)));
  const want = bare(wanted || ""), out = [];
  const trs = body.map(([l, c]) => { const tr = el("tr", {}, ...c.map(x => el("td", {}, tidy(x)))); if (want && bare(l) === want) { tr.className = "hit"; out.push(tr); } return tr; });
  return [el("div", { class: "grid" }, el("table", {}, head.some(Boolean) ? el("thead", {}, el("tr", {}, ...head.map(x => el("th", {}, tidy(x))))) : null, el("tbody", {}, ...trs))), out[0]];
}

/** Marks a sentence inside a paragraph, comparing letters and digits only. */
function markIn(p, text, wanted) {
  const at = [];
  let flat = "";
  for (let i = 0; i < text.length; i++) for (const c of bare(text[i])) { flat += c; at.push(i); }
  const want = bare(wanted), n = want ? flat.indexOf(want) : -1;
  if (n < 0) return null;
  let end = at[n + want.length - 1] + 1;
  while (end < text.length && /[.!?%)"”’]/.test(text[end])) end++;
  const m = el("mark", {}, text.slice(at[n], end));
  p.replaceChildren(text.slice(0, at[n]), m, text.slice(end));
  return m;
}

function paragraphs(part, tables, wanted) {
  const out = [], lines = part.content.split("\n");
  let found = null;
  for (let i = 0; i < lines.length; i++) {
    const l = lines[i];
    if (/^\[Table: .*in its own slice\]$/.test(l)) continue;
    if (l.startsWith("|") && l.endsWith("|")) {
      const run = [];
      while (i < lines.length && lines[i].startsWith("|")) run.push(lines[i++]);
      i--;
      if (part.kind !== "table" && tables.has(run[0] + run.at(-1))) continue;  // drawn from the table's own part
      if (run.length > 1) { const [t, m] = tableOf(run, wanted); out.push(t); found ||= m; continue; }
    }
    const item = l.match(/^[-•*] (.+)/), p = el("p", item ? { class: "li" } : {}, item ? item[1] : l);
    if (wanted && !found) found = markIn(p, item ? item[1] : l, item ? wanted.replace(/^[-•*] /, "") : wanted);
    out.push(p);
  }
  return [out, found];
}

export function showDocument(d, line) {
  const tables = new Set(d.parts.filter(p => p.kind === "table").map(p => { const r = p.content.split("\n").filter(l => l.startsWith("|")); return r[0] + r.at(-1); }));
  const base = (d.slice.slice_id || "").split("~")[0], titles = {};
  let sheet = null, no = null, last = "", target = null;
  hit = null; blocks = [];
  page.replaceChildren();
  const open = n => { sheet = el("div", { class: d.pdf ? "sheet" : "sheet web" }); if (n) sheet.append(el("span", { class: "folio" }, `Page ${n}`)); page.append(sheet); };
  for (const part of d.parts) {
    const n = d.pdf && part.title.match(/^Page (\d+)\b/);
    if (!sheet || n && n[1] !== no) { no = n ? n[1] : no; open(n && n[1]); last = ""; }
    const path = part.title.replace(/ \((?:table|part \d+ of \d+)\)$/, "").replace(/^Page \d+(?:: | > )?/, "").split(" > "), name = path.at(-1);
    const box = el("section", { "data-id": part.id });
    if (name && name !== last && name !== "Start of page" && !bare(part.content).startsWith(bare(name.replace(/\.\.\.$/, ""))))
      box.append(el(part.kind === "table" ? "h5" : path.length > 1 || titles.any ? "h4" : "h3", {}, name));
    titles.any = true; last = name;
    const [kids, m] = paragraphs(part, tables, part.id === base ? line : null);
    box.append(...kids); sheet.append(box);
    if (part.id === base) target = m || box;
    if (m) hit = m;
  }
  if (d.cut) page.append(el("p", { class: "tail" }, "This preview stops here. The engine read the whole document."));
  if (hit) hit.id = "hit";
  requestAnimationFrame(() => { measure(); jump(target, false); });
  return target;
}

/** Moves inside the document only, so the rest of the screen stays still. */
export function jump(to = hit, smooth = true) {
  if (!to) return page.scrollTo(0, 0);
  const y = to.getBoundingClientRect().top - page.getBoundingClientRect().top + page.scrollTop - page.clientHeight * .36;
  page.scrollTo({ top: y, behavior: smooth && !calm.matches ? "smooth" : "instant" });
}

function measure() {
  const top = page.getBoundingClientRect().top - page.scrollTop;
  blocks = [...page.querySelectorAll("p:not(.tail), h3, h4, h5, tr")].map(n => { const r = n.getBoundingClientRect(); return [r.top - top, r.height, n.tagName, Math.min(1, n.textContent.length * 6.4 / (r.width || 1))]; });
  draw();
}

function draw() {
  queued = 0;
  const w = map.clientWidth, h = map.clientHeight, dpr = devicePixelRatio || 1, g = map.getContext("2d"), css = getComputedStyle(document.documentElement);
  if (!w || !h) return;
  map.width = w * dpr; map.height = h * dpr; g.scale(dpr, dpr);
  // A short document keeps its proportions, a long one is squeezed to fit.
  const total = page.scrollHeight, k = Math.min(.12, (h - 24) / total), pad = 10, wide = w - pad * 2;
  g.fillStyle = css.getPropertyValue("--view"); g.beginPath(); g.roundRect(4, 12 + page.scrollTop * k - 2, w - 8, Math.max(10, page.clientHeight * k + 4), 4); g.fill();
  let used = -9;
  for (const [y, tall, tag, fill] of blocks) {
    g.fillStyle = css.getPropertyValue(tag[0] === "H" ? "--ink-2" : "--print");
    for (let a = 0; a < Math.max(1, tall / 24 | 0); a++) {
      const at = 12 + (y + a * 24) * k;
      if (at - used < 2.4) continue;
      used = at; g.fillRect(pad, at, wide * (tag[0] === "H" ? .5 : tall > 30 && a < (tall / 24 | 0) - 1 ? 1 : .35 + .6 * fill), 1.2);
    }
  }
  if (hit) {
    const y = 12 + (hit.getBoundingClientRect().top - page.getBoundingClientRect().top + page.scrollTop) * k;
    g.fillStyle = css.getPropertyValue("--ink"); g.fillRect(4, y - 3, w - 8, 7); g.fillStyle = css.getPropertyValue("--lit"); g.fillRect(5, y - 2, w - 10, 5);
  }
  map.scale = k;
  if (hit) { const a = hit.getBoundingClientRect(), b = page.getBoundingClientRect(); back.hidden = a.bottom > b.top + 8 && a.top < b.bottom - 8; } else back.hidden = true;
}

const later = () => { queued ||= requestAnimationFrame(draw); };
page.addEventListener("scroll", later, { passive: true });
new ResizeObserver(() => { if (blocks.length) measure(); }).observe(page);
back.onclick = () => jump();
const go = e => { page.scrollTop = (e.offsetY - 12) / map.scale - page.clientHeight / 2; };
map.onpointerdown = e => { map.setPointerCapture(e.pointerId); go(e); };
map.onpointermove = e => { if (e.buttons) go(e); };

/** Word for word what an agent gets back from /open. */
export function showExtract(d, line) {
  const kept = el("pre", {}, d.slice.content);
  markIn(kept, d.slice.content, line);
  $("cut").replaceChildren(el("div", { class: "sheet web" }, el("p", { class: "tail" }, `Word for word what an agent receives, about ${d.slice_tokens} tokens.`), kept));
}

export function clearDocument() { hit = null; blocks = []; back.hidden = true; page.replaceChildren(el("div", { class: "sheet web ghost", "aria-hidden": "true" }, ...Array.from({ length: 16 }, () => el("i")))); $("cut").replaceChildren(); draw(); }
