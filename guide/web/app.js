"use strict";
// Presenter console. No framework, no external requests. All text is set with textContent (rich() builds code and bold spans), so nothing from the data can inject markup.
const $ = (sel, root = document) => root.querySelector(sel);
let M = null;   // the model (guide/model.json)
let D = {};     // live data (guide-data.json), may be empty

function el(tag, attrs, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") e.className = v; else if (k === "text") e.textContent = v; else if (k.startsWith("on")) e.addEventListener(k.slice(2), v); else e.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat(Infinity)) if (kid !== null && kid !== undefined && kid !== false) e.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
  return e;
}
// `code` and **bold** inside a string become elements; {figure_keys} become live figures
function rich(text, withFigs) {
  const out = [];
  const parts = String(text).split(/(`[^`]+`|\*\*[^*]+\*\*|\{\w+\})/);
  for (const p of parts) {
    if (!p) continue;
    if (p.startsWith("`")) out.push(el("code", { text: p.slice(1, -1) }));
    else if (p.startsWith("**")) out.push(el("strong", { text: p.slice(2, -2) }));
    else if (withFigs && /^\{\w+\}$/.test(p) && M.story.figures[p.slice(1, -1)]) out.push(fig(p.slice(1, -1)));
    else out.push(p);
  }
  return out;
}
function fmt(key, v) {
  const u = (M.story.figures[key] || {}).unit;
  if (v === undefined || v === null) return "—";
  if (u === "usd") return "$" + Math.round(v).toLocaleString("en-US");
  if (u === "usd2") return "$" + Number(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  if (u === "usd4") return "$" + Number(v).toLocaleString("en-US", { minimumFractionDigits: 4, maximumFractionDigits: 4 });
  if (u === "pct") return Number(v).toLocaleString("en-US", { maximumFractionDigits: 1 }) + "%";
  if (u === "sec") return Number(v).toLocaleString("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 }) + " s";
  if (u === "text") return String(v);
  if (u === "date") { const d = new Date(v + "T00:00:00Z"); return isNaN(d) ? String(v) : d.toLocaleDateString("en-GB", { day: "numeric", month: "long", timeZone: "UTC" }); }
  return Number(v).toLocaleString("en-US");
}
const seeded = (key) => (M.story.figures[key] || {}).basis === "seeded";
function fig(key) {
  const v = (D.figures || {})[key];
  return el("span", { class: "fig" + (v === undefined ? " missing" : ""), title: M.story.figures[key].label + (seeded(key) ? " (seeded target of the replay generator, not a live query)" : "") + (v === undefined ? " (no live figure: run ./demo guide-data)" : "") }, fmt(key, v) + (seeded(key) && v !== undefined ? "†" : ""));
}
function short(s) { return s.length > 170 ? s.slice(0, 167) + "..." : s; }
async function copy(text, btn) {
  try { await navigator.clipboard.writeText(text); }
  catch (e) { const t = el("textarea", { class: "sr" }); t.value = text; document.body.append(t); t.select(); try { document.execCommand("copy"); } catch (_) { /* nothing more to try */ } t.remove(); }
  const old = btn.textContent; btn.textContent = "Copied"; setTimeout(() => { btn.textContent = old; }, 1200);
}
const copyBtn = (text, label = "Copy") => el("button", { class: "btn small ghost", type: "button", onclick: (ev) => copy(text, ev.currentTarget) }, label);
function link(item) {
  const raw = (D.kibana || {})[item.project];
  const base = /^https?:\/\//.test(raw || "") ? raw : null;
  const paths = { dashboard: `/app/dashboards#/view/${item.ref}`, cases: "/app/security/cases", apm: `/app/apm/services/${item.ref}/overview`, slos: "/app/slos" };
  const href = base ? base + (paths[item.kind] || "") : null;
  return el("a", { class: "btn small", href: href || "#", target: "_blank", rel: "noopener", "aria-disabled": href ? null : "true", title: href ? "" : "Run ./demo guide-data to learn the Kibana address" }, item.label);
}
const side = (p) => (p === "security" ? "Security" : "Observability");
const CHAPTERS = { 1: "The AI we use", 2: "The AI we ship" };
const store = {
  get(k, d) { try { const v = localStorage.getItem(k); return v === null ? d : v; } catch (e) { return d; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* storage may be blocked */ } },
};
let stageSel = "ingest", exSel = "web", filterQ = 0;

// ------------------------------------------------------------------ figure tiles, the advisor strip and the pipeline flow
function figTile(f) {
  const def = M.story.figures[f.key];
  return el("div", { class: "tile" + (f.big ? " big" : "") + (f.tone ? " " + f.tone : "") }, el("div", { class: "num" }, fig(f.key)), el("div", { class: "lab", text: def.label }));
}
function advisorStrip(a) { return a ? el("div", { class: "strip" }, el("span", { class: "tag ok", text: "Ask the AI Risk Advisor" }), el("span", { class: "q", text: "“" + a.prompt + "”" })) : null; }

function stageFlow() {
  const flow = el("div", { class: "flow", role: "group", "aria-label": "Pipeline stages" });
  M.stages.forEach((s, k) => {
    if (k) flow.append(el("span", { class: "arrow", "aria-hidden": "true", text: "→" }));
    flow.append(el("button", { type: "button", class: "stage" + (s.id === "ingest" ? " hl-ingest" : s.id === "enrich" ? " hl-enrich" : ""), "aria-pressed": String(stageSel === s.id), onclick: () => { stageSel = s.id; render(); } },
      el("div", { class: "num", text: "Step " + (k + 1) }), el("div", { class: "lab", text: s.label })));
  });
  return flow;
}

function cards(sl) {
  const S = M.story;
  const keys = (sl.figures || []).map((f) => f.key);
  return el("div", { class: "pcards" },
    sl.advisor ? el("div", { class: "card ask" }, el("div", { class: "row" }, el("span", { class: "tag ok", text: `Ask the advisor (${sl.advisor.id})` }), copyBtn(sl.advisor.prompt, "Copy prompt")), el("p", { class: "quote", text: "“" + sl.advisor.prompt + "”" }), el("small", { class: "muted", text: "Kibana, Agents, AI Risk Advisor" })) : null,
    sl.open && sl.open.length ? el("div", { class: "card" }, el("h3", { text: "Then show" }), el("div", { class: "row" }, sl.open.map(link))) : null,
    el("div", { class: "card" }, el("h3", { text: "Say" }), el("ul", {}, sl.notes.map((n) => el("li", {}, rich(n, true))))),
    sl.checks ? el("div", { class: "card" }, el("h3", {}, el("span", { class: "tag ok", text: "A good answer contains" })), el("ul", { class: "good" }, sl.checks.map((c) => el("li", { text: c })))) : null,
    sl.watch ? el("div", { class: "card" }, el("h3", {}, el("span", { class: "tag warn", text: "Watch out" })), el("p", {}, sl.watch)) : null,
    keys.length ? el("details", { class: "card" }, el("summary", { text: "Figures on this slide" }), el("table", { class: "table" }, el("tbody", {}, keys.map((k) => el("tr", {}, el("td", { text: S.figures[k].label }), el("td", {}, fig(k)), el("td", { class: "muted", text: seeded(k) ? "seeded †" : "live" })))))) : null,
    el("p", { class: "muted small", text: S.tone }));
}


// ------------------------------------------------------------------ run: the tell and the show in one flow, with a journey bar that always says where you are
// Each beat is a tell (the premise, on the shared screen) and, for the demo steps, a show (the pivot to Kibana). Right arrow or space moves on, left arrow goes back.
function runPhases() {
  const out = [];
  M.story.run.forEach((b) => { out.push({ beat: b, phase: "tell" }); if (b.demo) out.push({ beat: b, phase: "show" }); });
  return out;
}
let notesOpen = false;
function runAt(route) {
  const ph = runPhases();
  const k = ph.findIndex((p) => p.beat.id === route[1] && p.phase === (route[2] || "tell"));
  return k < 0 ? 0 : k;
}
function runGo(k) {
  const ph = runPhases();
  const t = ph[Math.max(0, Math.min(ph.length - 1, k))];
  location.hash = "#/run/" + t.beat.id + "/" + t.phase;
}
function firstLink(demoStep) {
  const o = (demoStep.open || [])[0];
  if (!o) return null;
  const raw = (D.kibana || {})[o.project];
  if (!/^https?:\/\//.test(raw || "")) return null;
  const paths = { dashboard: `/app/dashboards#/view/${o.ref}`, cases: "/app/security/cases", apm: `/app/apm/services/${o.ref}/overview`, slos: "/app/slos" };
  return raw + (paths[o.kind] || "");
}
function runNext() {
  const ph = runPhases(), k = runAt(location.hash.replace(/^#\/?/, "").split("/"));
  const cur = ph[k];
  if (k >= ph.length - 1) { runGo(0); return; }
  if (cur.phase === "tell" && cur.beat.demo && store.get("openKibana", "1") === "1") {      // the pivot: the same key press opens the first Kibana screen of the step
    const url = firstLink(M.story.demo.find((d) => d.id === cur.beat.demo));
    if (url) window.open(url, "kamino-kibana");
  }
  runGo(k + 1);
}
function journeyBar(k) {
  const ph = runPhases();
  return el("nav", { class: "journey", "aria-label": "Where we are in the demo" }, M.story.run.map((b, n) => {
    const idx = ph.findIndex((p) => p.beat.id === b.id);
    const cur = ph[k].beat.id === b.id, done = idx + (b.demo ? 1 : 0) < k;
    return el("button", { type: "button", class: "jstep" + (cur ? " cur" : "") + (done ? " done" : ""), "aria-current": cur ? "step" : null, onclick: () => runGo(idx) },
      el("span", { class: "jn", text: String(n + 1) }), el("span", { class: "jl", text: b.label }),
      b.demo ? el("span", { class: "jk", text: cur ? (ph[k].phase === "show" ? "In Kibana" : "Then Kibana") : "Kibana" }) : null);
  }));
}
// The thesis and the evidence for it: what the step proves, the capability behind it, and what the same answer takes without one platform.
function whyBand(b, compact) {
  if (!b.why) return null;
  return el("div", { class: "why" + (compact ? " compact" : "") },
    el("div", { class: "whyk", text: "WHY ELASTIC" }),
    el("div", { class: "proves", text: b.why.proves }),
    compact ? null : el("p", { class: "detail", text: b.why.detail }),
    compact ? null : el("p", { class: "otherwise" }, el("strong", { text: "Without one platform: " }), b.why.otherwise));
}
function thesisBand() { return el("div", { class: "thesis" }, el("div", { class: "whyk", text: "THE IDEA" }), el("p", { text: M.story.thesis.line })); }
function layerDiagram(L) {
  const col = (g) => el("div", { class: "lbox " + g.tone }, el("h3", { text: g.title }), el("ul", {}, g.items.map((i) => el("li", { text: i }))));
  return el("div", { class: "layer", role: "img", "aria-label": "Security traces, operations traces and the company's records flow into one Elastic platform, which answers every question" },
    el("div", { class: "lin" }, L.inputs.map(col)), el("div", { class: "larrow", "aria-hidden": "true", text: "→" }),
    el("div", { class: "lplat" }, el("h3", { text: L.platform.title }), el("ul", {}, L.platform.lines.map((i) => el("li", { text: i })))),
    el("div", { class: "larrow", "aria-hidden": "true", text: "→" }),
    el("div", { class: "lout" }, el("h3", { text: L.outputs.title }), el("ul", {}, L.outputs.items.map((i) => el("li", { text: i })))));
}
function runNotes(beat) {
  const d = beat.demo ? M.story.demo.find((x) => x.id === beat.demo) : null;
  const box = el("aside", { class: "notes", "aria-label": "Presenter notes" }, el("h2", { text: "Presenter notes" }));
  if (!d) { box.append(el("h3", { text: "Say" }), el("ul", {}, beat.tell.lines.map((l) => el("li", {}, rich(l)))), el("p", { class: "muted small", text: M.story.tone })); return box; }
  box.append(el("h3", { text: "Say" }), el("ul", {}, d.notes.map((n) => el("li", {}, rich(n, true)))));
  if (d.watch) box.append(el("h3", { class: "warnh", text: "Watch out" }), el("p", {}, d.watch));
  if (d.checks) box.append(el("details", {}, el("summary", { text: "A good advisor answer contains" }), el("ul", { class: "good" }, d.checks.map((c) => el("li", { text: c })))));
  if (d.figures) box.append(el("details", {}, el("summary", { text: "Figures, to check against the screen" }), el("div", { class: "minitiles" }, d.figures.map(figTile))));
  box.append(el("p", { class: "muted small" }, "If something goes wrong, see ", el("a", { href: "#/prep", text: "Prepare" }), "."));
  return box;
}
const put = (parent, ...kids) => parent.append(...kids.flat(Infinity).filter((x) => x !== null && x !== undefined && x !== false));
function run(route) {
  const ph = runPhases(), k = runAt(route), cur = ph[k], b = cur.beat, last = k >= ph.length - 1;
  const nextLabel = last ? "Back to the start" : ph[k + 1].phase === "show" ? "Show me in Kibana" : (/^next/i.test(ph[k + 1].beat.label) ? ph[k + 1].beat.label : "Next: " + ph[k + 1].beat.label);
  const page = el("div", { class: "run" }, journeyBar(k));
  const stage = el("section", { class: "stage-" + cur.phase });
  if (cur.phase === "tell") {
    const steps = M.story.run.filter((x) => x.demo), n = steps.findIndex((x) => x.id === b.id) + 1;
    put(stage, el("div", { class: "kicker", text: b.demo ? "STEP " + n + " OF " + steps.length : b.label.toUpperCase() }),
      el("h1", { class: "big", text: b.tell.headline }),
      b.layer ? [layerDiagram(b.layer), thesisBand()] : [
        b.tell.quote ? el("blockquote", { text: "“" + b.tell.quote + "”" }) : null,
        el("ul", { class: "tell" }, b.tell.lines.map((l) => el("li", {}, rich(l)))),
        whyBand(b), b.thesis_repeat ? thesisBand() : null]);
  } else {
    const d = M.story.demo.find((x) => x.id === b.demo);
    put(stage, el("div", { class: "kicker kib", text: "NOW IN KIBANA" }), el("h1", { class: "big", text: b.label }), whyBand(b, true),
      d.advisor ? el("div", { class: "ask" }, el("div", { class: "row" }, el("span", { class: "tag ok", text: "Ask the AI Risk Advisor (" + d.advisor.id + ")" }), copyBtn(d.advisor.prompt, "Copy prompt")),
        el("p", { class: "q", text: "“" + d.advisor.prompt + "”" }), el("small", { class: "muted", text: "Kibana, Agents, AI Risk Advisor" })) : null,
      el("div", { class: "cols" },
        el("div", {}, el("h3", { text: "Then open, in this order" }), el("ol", { class: "opens" }, (d.open || []).map((o) => el("li", {}, link(o))))),
        el("div", {}, el("h3", { text: "Point at" }), el("ul", { class: "look" }, (b.look || []).map((l) => el("li", { text: l }))))),
      el("p", { class: "muted small hint", text: "Kibana opens in its own window. Come back to this window and press the right arrow for the next step." }));
  }
  const cta = cur.phase === "tell" && b.demo ? "Show me in Kibana" : (b.cta || nextLabel);
  put(stage, el("div", { class: "actions" },
    k > 0 ? el("button", { type: "button", class: "btn ghost big", onclick: () => runGo(k - 1) }, "Back") : null,
    el("button", { type: "button", class: "btn big go", onclick: runNext }, cta + (last ? "" : "  →")),
    el("label", { class: "toggle" }, el("input", { type: "checkbox", checked: store.get("openKibana", "1") === "1" ? "" : null, onchange: (ev) => store.set("openKibana", ev.target.checked ? "1" : "0") }), " Open Kibana when I pivot"),
    el("button", { type: "button", class: "btn ghost small", onclick: () => { notesOpen = !notesOpen; render(); } }, notesOpen ? "Hide notes (N)" : "Presenter notes (N)")));
  page.append(stage);
  if (notesOpen) page.append(runNotes(b));
  return page;
}
document.addEventListener("keydown", (ev) => {
  if (!/^#\/run|^$|^#\/?$/.test(location.hash) || ev.metaKey || ev.ctrlKey || ev.altKey || /INPUT|TEXTAREA/.test((ev.target || {}).tagName || "")) return;
  const ph = runPhases && M ? runPhases() : [];
  const k = M ? runAt(location.hash.replace(/^#\/?/, "").split("/")) : 0;
  if (ev.key === "ArrowRight" || ev.key === "PageDown" || (ev.key === " " && !/BUTTON|A/.test((ev.target || {}).tagName || ""))) { ev.preventDefault(); runNext(); }
  else if (ev.key === "ArrowLeft" || ev.key === "PageUp") { ev.preventDefault(); runGo(k - 1); }
  else if (ev.key === "n" || ev.key === "N") { notesOpen = !notesOpen; render(); }
  else if (/^[1-9]$/.test(ev.key) && M) { const t = M.story.run[Number(ev.key) - 1]; if (t) runGo(ph.findIndex((p) => p.beat.id === t.id)); }
});

// ------------------------------------------------------------------ the live demo: the proof in Kibana, in the order slide 8 of the deck announces
function demo() {
  const body = el("div", { class: "page" });
  body.append(el("h1", { text: "Step notes" }), el("p", { class: "muted" }, "Every demo step on one page with its live figures, for reading ahead. To present, use Present."));
  M.story.demo.forEach((sl) => {
    body.append(el("section", { class: "dstep" }, el("div", { class: "chapter", text: sl.chapter }), el("h2", { text: sl.headline }),
      sl.sub ? el("p", { class: "sub" }, rich(sl.sub, true)) : null,
      sl.figures ? el("div", { class: "tiles" + (sl.kind === "service" ? " six" : "") }, sl.figures.map(figTile)) : null,
      sl.foot ? el("p", { class: "foot" }, rich(sl.foot, true)) : null,
      advisorStrip(sl.advisor), cards(sl)));
  });
  return body;
}

// ------------------------------------------------------------------ presenter prep
function prep() {
  const S = M.story, body = el("div", { class: "page" });
  body.append(el("h1", { text: "Before you present" }), el("p", { class: "muted" }, "Tick as you go; your ticks stay on this computer."));
  S.preflight.forEach((p, k) => {
    const key = "pf" + ((D.generated_at || "").slice(0, 10)) + k;
    const box = el("input", { type: "checkbox", id: key, onchange: (ev) => store.set(key, ev.target.checked ? "1" : "0") });
    box.checked = store.get(key, "0") === "1";
    body.append(el("div", { class: "check" }, box, el("label", { for: key }, rich(p.text), p.command ? el("span", { class: "cmd" }, el("code", { text: p.command }), copyBtn(p.command)) : null)));
  });
  body.append(el("p", {}, el("button", { type: "button", class: "btn small ghost", onclick: () => { try { Object.keys(localStorage).filter((x) => x.startsWith("pf")).forEach((x) => localStorage.removeItem(x)); } catch (e) { /* ignore */ } render(); } }, "Reset the ticks")));
  body.append(el("div", { class: "card" }, el("h3", { text: "Presenter rule" }), el("p", {}, rich(S.presenter_rule)), el("p", { class: "muted" }, rich("**Tone:** " + S.tone))));
  body.append(el("h2", { text: "If they ask" }), el("table", { class: "table" }, el("thead", {}, el("tr", {}, ["If they ask...", "Ask the advisor", "Show", "Note"].map((h) => el("th", { text: h })))), el("tbody", {}, S.ifthey.map((b) => el("tr", {},
    el("td", {}, b.ifthey), el("td", {}, b.prompts.map((id) => { const p = M.prompts.find((x) => x.id === id); return el("div", {}, el("strong", { text: id + " " }), p ? [p.prompt, " ", copyBtn(p.prompt)] : ""); })),
    el("td", {}, b.show.map((s) => el("div", {}, link(s)))), el("td", {}, rich(b.note || "", true)))))));
  body.append(el("h2", { text: "If something goes wrong" }), el("ul", {}, S.recovery.map((r) => el("li", {}, rich(r)))));
  return body;
}

// ------------------------------------------------------------------ detail tabs
function matchStreams(card) {
  const names = [...card.streams.matchAll(/`([^`]+)`/g)].map((m) => m[1]);
  const keys = Object.keys(D.streams || {});
  const hit = new Set();
  for (const n of names) for (const k of keys) {
    const base = k.replace(/-?\*$/, "");
    if (n.startsWith(base) || base.startsWith(n.replace(/-default$/, ""))) hit.add(k);
  }
  return [...hit];
}
function data() {
  const body = el("div", { class: "page" });
  body.append(el("h1", { text: "Where the data comes from" }),
    el("p", { class: "muted" }, "Every source is an official Elastic integration, standard OpenTelemetry, or one of two bespoke sanctioned exceptions. Customer configuration (lookups) is listed separately: it is what the platform cannot know."));
  const f = el("div", { class: "filters", role: "group", "aria-label": "Filter by chapter" });
  [["All sources", 0], ["The AI we use", 1], ["The AI we ship", 2]].forEach(([lab, v]) => f.append(el("button", { type: "button", "aria-pressed": String(filterQ === v), onclick: () => { filterQ = v; render(); } }, lab)));
  body.append(f);
  for (const g of M.groups) {
    const cards = M.cards.filter((c) => c.group === g.id && (filterQ === 0 || c.questions.includes(filterQ)));
    if (!cards.length) continue;
    body.append(el("div", { class: "grp" }, el("h2", {}, el("span", { class: "tag " + g.tone, text: g.label }), ` ${cards.length} source${cards.length > 1 ? "s" : ""}`), el("p", { text: g.sub })));
    body.append(el("div", { class: "grid" }, cards.map((c) => {
      const keys = matchStreams(c), info = keys.map((k) => D.streams[k]);
      const count = info.length && info.every((x) => x.count !== null) ? info.reduce((s, x) => s + x.count, 0) : null;
      const first = info.map((x) => x.first).filter(Boolean).sort()[0], last = info.map((x) => x.last).filter(Boolean).sort().slice(-1)[0];
      const fams = [...new Set(info.flatMap((x) => x.families))];
      const pipes = [...new Set(info.map((x) => x.default_pipeline).filter((p) => p && !p.startsWith(".")))];
      return el("div", { class: "src" },
        el("div", { class: "row" }, el("span", { class: "tag plain", text: side(c.where) }), c.questions.map((q) => el("span", { class: "tag plain", text: q === 1 ? "Use" : "Ship" }))),
        el("h3", { text: c.name.replace(/\*\*/g, "") }), el("div", { class: "short", text: c.short }),
        el("div", { class: "chips" }, el("span", { class: "chip", text: c.package_name ? `${c.package_name} ${c.package_version || ""}`.trim() : c.kind === "standard_otel" ? "OpenTelemetry (EDOT)" : "Elastic Agent custom logs + public script" }),
          [...c.streams.matchAll(/`([^`]+)`/g)].slice(0, 2).map((m) => el("span", { class: "chip", text: m[1] }))),
        el("div", { class: "count" }, count === null ? "—" : count.toLocaleString("en-US"), el("small", { text: count === null ? " no live count (run ./demo guide-data)" : ` records, ${String(first).slice(0, 10)} to ${String(last).slice(0, 10)}` })),
        c.pipeline === "none" ? el("small", { class: "muted", text: "No integration ingest pipeline: this data arrives already structured, so nothing is added on the way in." }) : null,
        c.pipeline === "integration" ? el("div", {}, el("small", { class: "muted", text: "Integration ingest pipeline" + (pipes.length ? ": " + pipes.join(", ") : "") + ". Added to the records (observed):" }), el("div", { class: "chips" }, fams.length ? fams.map((x) => el("span", { class: "chip", title: M.families[x], text: x })) : el("span", { class: "chip", text: "mapped to ECS only" }))) : null,
        c.joins.length ? el("div", {}, el("small", { class: "muted", text: "Enriched at query time from customer configuration:" }), el("div", { class: "chips" }, c.joins.map((j) => el("span", { class: "chip", text: j.replace("logs-ref_ai.", "") })))) : null,
        el("details", {}, el("summary", { text: "Details, how it is fed live, limits" }), el("div", {}, el("p", {}, el("strong", { text: "Key fields: " }), rich(c.key_fields)), el("p", {}, el("strong", { text: "In this demo: " }), rich(c.simulated)),
          el("p", {}, el("strong", { text: "Live deployment: " }), rich(c.live)), el("p", {}, el("strong", { text: "Limits: " }), rich(c.limits)))));
    })));
  }
  body.append(el("div", { class: "grp" }, el("h2", {}, el("span", { class: "tag warn", text: "Built for this demo" }), " bespoke assets on top of the data"), el("p", { text: M.bespoke_note })));
  body.append(el("table", { class: "table" }, el("thead", {}, el("tr", {}, ["Asset", "How many", "What"].map((h) => el("th", { text: h })))), el("tbody", {}, M.built.map((b) => el("tr", {}, el("td", {}, el("strong", { text: b.label })), el("td", { text: String(b.n) }), el("td", { text: b.what.replace(/`/g, "") }))))));
  body.append(el("div", { class: "grp" }, el("h2", {}, el("span", { class: "tag warn", text: "Customer configuration" }), " not data sources"), el("p", { text: "Deployed as lookup indices to both projects. Records are augmented with these when queried; the original record is never rewritten." })));
  body.append(el("table", { class: "table" }, el("thead", {}, el("tr", {}, ["Lookup", "Adds", "Owner"].map((h) => el("th", { text: h })))), el("tbody", {}, M.lookups.map((l) => el("tr", {}, el("td", {}, el("strong", { text: l.name }), el("div", {}, el("code", { text: l.index }))), el("td", { text: l.adds }), el("td", { text: l.owner }))))));
  return body;
}

function pipeline() {
  const body = el("div", { class: "page" });
  body.append(el("h1", { text: "How a record becomes an answer" }), el("p", { class: "muted" }, "Click a stage. Green is added by Elastic's own pipelines; amber is added at query time from the customer's configuration."));
  body.append(stageFlow());
  const cur = M.stages.find((s) => s.id === stageSel);
  const extra = [];
  if (stageSel === "ingest") extra.push(el("ul", {}, Object.entries(M.families).map(([k, v]) => el("li", {}, el("strong", { text: k + ": " }), rich(v)))));
  if (stageSel === "enrich") extra.push(el("table", { class: "table" }, el("tbody", {}, M.lookups.map((l) => el("tr", {}, el("td", {}, el("strong", { text: l.name })), el("td", { text: l.adds }))))));
  if (stageSel === "streams" && D.streams) extra.push(el("table", { class: "table" }, el("thead", {}, el("tr", {}, ["Data stream", "Side", "Records"].map((h) => el("th", { text: h })))), el("tbody", {}, Object.entries(D.streams).map(([k, v]) => el("tr", {}, el("td", {}, el("code", { text: k })), el("td", { text: side(v.project) }), el("td", { text: v.count === null ? "—" : v.count.toLocaleString("en-US") }))))));
  body.append(el("div", { class: "card" }, el("h3", { text: cur.label }), el("p", {}, rich(cur.what)), extra));
  body.append(el("h2", { text: "Follow one record through" }));
  const tabs = el("div", { class: "filters", role: "group", "aria-label": "Worked examples" });
  M.examples.forEach((ex) => tabs.append(el("button", { type: "button", "aria-pressed": String(exSel === ex.id), onclick: () => { exSel = ex.id; render(); } }, ex.title)));
  body.append(tabs);
  const ex = M.examples.find((e) => e.id === exSel), live = (D.examples || {})[ex.id];
  body.append(el("p", {}, rich(ex.narrative)));
  if (!live) body.append(el("div", { class: "empty" }, "No live record yet. Run ./demo guide-data after setup or reload and refresh this page."));
  else {
    const kv = (obj, cls) => el("dl", { class: "kv" }, Object.entries(obj || {}).map(([k, v]) => [el("dt", { text: k }), el("dd", { class: cls && cls(k) ? cls(k) : null, title: typeof v === "object" ? JSON.stringify(v) : String(v), text: short(typeof v === "object" ? JSON.stringify(v) : String(v)) })]));
    const isAdd = (k) => /\.geo\.|\.as\.|^related\.|^event\.(category|type|kind|outcome|ingested)$|^ecs\./.test(k);
    body.append(el("div", { class: "legend" }, el("span", { class: "tag plain", text: "raw" }), el("span", { class: "tag ok", text: "added by the integration pipeline" }), el("span", { class: "tag warn", text: "added at query time (customer configuration)" })));
    body.append(el("div", { class: "rec" },
      el("div", { class: "col" }, el("h3", {}, el("span", { class: "tag plain", text: "1 Raw" }), "as the source sends it"), live.raw ? [kv(live.raw.shown), el("small", { class: "muted", text: `${live.raw.fields} fields${live.raw.fields > Object.keys(live.raw.shown).length ? ", the first " + Object.keys(live.raw.shown).length + " shown" : ""}` })] : el("p", { class: "muted", text: "not available" })),
      el("div", { class: "col" }, el("h3", {}, el("span", { class: "tag ok", text: "2 Parsed" }), "in the data stream"), live.parsed ? kv(live.parsed, (k) => (isAdd(k) ? "add" : null)) : el("p", { class: "muted", text: "not available" })),
      el("div", { class: "col" }, el("h3", {}, el("span", { class: "tag warn", text: "3 Enriched" }), "when queried"), (live.joins || []).length ? live.joins.map((j) => el("div", {}, el("small", { class: "muted", text: "joined with " + j.lookup.replace("logs-ref_ai.", "") }), kv(j.row, () => true))) : el("p", { class: "muted", text: "not available" }))));
  }
  body.append(el("div", { class: "card" }, el("h3", { text: "What it feeds" }), el("ul", {}, ex.feeds.map((x) => el("li", { text: x }))), el("p", { class: "muted", text: `Serves chapter ${ex.question}: ${CHAPTERS[ex.question]}` })));
  return body;
}

function prompts() {
  const body = el("div", { class: "page" });
  body.append(el("h1", { text: "Advisor prompts" }), el("div", { class: "card" }, el("p", {}, rich(M.story.presenter_rule))));
  for (const [title, rx] of [["Presenter prompts", /^K\d/]]) {
    const rows = M.prompts.filter((p) => rx.test(p.id));
    body.append(el("h2", { text: title }), el("table", { class: "table" }, el("thead", {}, el("tr", {}, ["", "Ask this", "A good answer contains"].map((h) => el("th", { text: h })))), el("tbody", {}, rows.map((p) => el("tr", {}, el("td", {}, el("strong", { text: p.id })), el("td", {}, p.prompt, " ", copyBtn(p.prompt)), el("td", {}, rich(p.expect)))))));
  }
  body.append(el("details", { class: "card" }, el("summary", { text: "Behaviour and adversarial checks (run by ./demo agent-check, not for presenting)" }), el("table", { class: "table" }, el("tbody", {}, M.prompts.filter((p) => /^[BADJ]\d/.test(p.id)).map((p) => el("tr", {}, el("td", { text: p.id }), el("td", { text: p.prompt }), el("td", {}, rich(p.expect))))))));
  return body;
}

function assets() {
  const body = el("div", { class: "page" });
  body.append(el("h1", { text: "Deployed assets" }), el("p", { class: "muted" }, "Everything ./demo setup and ./demo reload deploy to the two projects, so you can say exactly what is running. All carry the tag shadow-ai; the dashboards also carry demo."));
  M.deployed.forEach((g) => body.append(el("h2", {}, g.kind, " ", el("span", { class: "tag plain", text: String(g.items.length) })),
    el("table", { class: "table" }, el("thead", {}, el("tr", {}, ["Name", "Project", "What"].map((h) => el("th", { text: h })))),
      el("tbody", {}, g.items.map((i) => el("tr", {}, el("td", {}, g.kind.startsWith("Advisor") ? el("code", { text: i.name }) : el("strong", { text: i.name })), el("td", { text: i.side }), el("td", { text: i.what })))))));
  const n = (D.figures || {}).alerts;
  body.append(el("h2", { text: "Alerts" }), el("p", {}, n === undefined || n === null ? "Alerts are raised by the detection rules above once the data is loaded (run ./demo guide-data for the live count)." : `${n.toLocaleString("en-US")} alerts are open from the detection rules above, attached to the six cases. They are produced by the rules, not deployed separately.`));
  body.append(el("h2", { text: "Workflows" }), el("p", { text: "None. The demo deploys no Elastic Workflows: the advisor reads and the rules alert, and nothing is automated." }));
  return body;
}

function limits() {
  return el("div", { class: "page" }, el("h1", { text: "Limits" }), el("p", { class: "muted" }, "State these openly when they are relevant."), el("ul", {}, M.story.limits.map((l) => el("li", {}, rich(l)))));
}

// ------------------------------------------------------------------ shell
const TABS = [["run", "Present"], ["prep", "Prepare"], ["backup", "Backup"]];
// Reference pages sit under Backup. The old addresses (#/data, #/pipeline ...) still open them.
const SUBS = [["demo", "Step notes"], ["data", "Data sources"], ["pipeline", "Pipeline"], ["assets", "Deployed assets"], ["prompts", "Prompts"], ["limits", "Limits"]];
function backup(sub) {
  const nav = el("nav", { class: "subnav", "aria-label": "Backup pages" }, SUBS.map(([id, label]) => el("a", { href: "#/backup/" + id, "aria-current": id === sub ? "page" : null, text: label })));
  return el("div", {}, el("p", { class: "muted" }, "Reference pages for questions from the room. To present, use Present."), nav, { demo, data, pipeline, assets, prompts, limits }[sub]());
}
function render() {
  const route = (location.hash.replace(/^#\/?/, "") || "run").split("/");
  const legacy = SUBS.find((s) => s[0] === route[0]);
  const view = legacy || route[0] === "backup" ? "backup" : (TABS.find((t) => t[0] === route[0]) ? route[0] : "run");
  const sub = legacy ? route[0] : (SUBS.find((s) => s[0] === route[1]) ? route[1] : "demo");
  document.body.classList.toggle("runview", view === "run");
  $("#tabs").replaceChildren(...TABS.map(([id, label]) => el("a", { href: "#/" + id, "aria-current": id === view ? "page" : null, text: label })));
  const node = view === "backup" ? backup(sub) : { run, prep }[view](route);
  $("#view").replaceChildren(node);
  document.title = "AI demo: " + TABS.find((t) => t[0] === view)[1] + (view === "backup" ? ", " + SUBS.find((s) => s[0] === sub)[1] : "");
  const fresh = $("#fresh");
  if (D.generated_at) {
    const mins = Math.round((Date.now() - Date.parse(D.generated_at)) / 60000);
    fresh.textContent = `Figures ${mins < 90 ? mins + " min" : Math.round(mins / 60) + " h"} old`;
    fresh.title = "Read from the live projects at " + D.generated_at.replace("T", " ").replace("Z", " UTC") + ". Run ./demo guide-data to refresh.";
    fresh.className = "pill " + (mins > 360 ? "stale" : "live");
  } else { fresh.textContent = "No live figures"; fresh.title = "Run ./demo guide-data"; fresh.className = "pill stale"; }
  const k = $("#kibana");
  if (/^https?:\/\//.test((D.kibana || {}).security || "")) { k.href = D.kibana.security; k.hidden = false; }
}
window.addEventListener("hashchange", () => { render(); window.scrollTo(0, 0); });
(async function boot() {
  try {
    M = await (await fetch("/api/model")).json();
    try { D = await (await fetch("/api/data")).json(); } catch (e) { D = {}; }
    render();
  } catch (e) {
    $("#view").replaceChildren(el("p", { class: "pad", text: "The console could not load its model (" + e + "). Run ./demo guide again." }));
  }
})();
