export const NAME = "Axiom"; // the product name, used everywhere on the page

// Small helpers. Page text only ever goes in through textContent, never as HTML.
export const $ = id => document.getElementById(id);
export const num = n => n.toLocaleString("en-US");
export const calm = matchMedia("(prefers-reduced-motion: reduce)");

export function el(tag, props = {}, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "class") n.className = v;
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else if (k in n && k !== "role") n[k] = v;
    else n.setAttribute(k, v);
  }
  return put(n, ...kids);
}

/** Puts these in place of what a node holds. Leaves out anything missing, which the browser would print as "undefined". */
export function put(node, ...kids) {
  node.replaceChildren(...kids.filter(k => k !== null && k !== undefined && k !== false && k !== ""));
  return node;
}

export function icon(name) {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg"), u = document.createElementNS(s.namespaceURI, "use");
  s.setAttribute("class", "i"); s.setAttribute("aria-hidden", "true"); u.setAttribute("href", "#i-" + name); s.append(u);
  return s;
}

/** Copies text and shows the result on the button that was pressed. */
export async function copy(button, text) {
  const label = button.querySelector("span"), was = label.dataset.was ??= label.textContent;
  let ok = true;
  try { await navigator.clipboard.writeText(text); } catch { ok = false; }
  label.textContent = ok ? "Copied" : "Copy blocked";
  button.querySelector("use").setAttribute("href", ok ? "#i-check" : "#i-alert");
  clearTimeout(button.timer);
  button.timer = setTimeout(() => { label.textContent = was; button.querySelector("use").setAttribute("href", "#i-copy"); }, 1800);
}

/** Tabs with arrow keys. */
export function tabs(list, pick) {
  const all = [...list.querySelectorAll("[role=tab]")], open = () => all.filter(t => !t.disabled);
  const choose = (t, focus) => {
    all.forEach(x => { x.setAttribute("aria-selected", x === t); x.tabIndex = x === t ? 0 : -1; });
    if (focus) t.focus();
    pick(t);
  };
  list.onclick = e => { const t = e.target.closest("[role=tab]"); if (t) choose(t); };
  list.onkeydown = e => {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (step) { e.preventDefault(); const o = open(); choose(o[(o.indexOf(document.activeElement) + step + o.length) % o.length], true); }
  };
  return i => choose(all[i]);
}

export const cells = line => line.replace(/^\| ?| ?\|$/g, "").split(/ ?(?<!\\)\| ?/).map(c => c.replaceAll("\\|", "|").trim());
export const bare = t => t.toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");
export const tidy = t => t.replace(/\s*\[ ?(?:\d+|[a-z]{1,2}|[ivx]+|(?:Nb|R|Note) \d+) ?\]/g, "").replace(/\[\^\d+\]/g, "").replace(/ \)/g, ")").replace(/^[•·] ?/, "").trim();
