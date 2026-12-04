#!/usr/bin/env python3
"""Build the presenter console's model and the printable script from their sources (standard library only, no network):

  guide/story.json        the narrative (the single source of truth for the story)
  guide/enrichment.json   groups, stages, worked examples and which lookups enrich which source
  docs/sources.md         what each source tells us, how it is fed live and its limits (verbatim)
  docs/demo-prompts.md    the advisor prompts and what a good answer contains
  elastic/sources.json    packages, versions, data streams, customer configuration

writes  guide/model.json       everything the console needs (served by scripts/guide_server.py)
        docs/demo-script.md    the printable cheat sheet, regenerated from story.json (edit the story, not this file)

  python3 scripts/build_guide.py            write both files
  python3 scripts/build_guide.py --check    exit 1 if either file is out of date (used by verify_guide.py)"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STORY = json.loads((ROOT / "guide" / "story.json").read_text())
ENR = json.loads((ROOT / "guide" / "enrichment.json").read_text())
SRC = json.loads((ROOT / "elastic" / "sources.json").read_text())


def table_rows(path, first_col):
    out = []
    for line in path.read_text().splitlines():
        if line.startswith("|") and not line.startswith("|---"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if cells and re.fullmatch(first_col, cells[0]):
                out.append(cells)
    return out


def source_rows():
    rows = {}
    for c in table_rows(ROOT / "docs" / "sources.md", r"\d+"):
        rows[int(c[0])] = {"row": int(c[0]), "concern": c[1], "name": c[2], "package": c[3], "streams": c[4], "project": c[5], "key_fields": c[6], "simulated": c[7], "live": c[8], "limits": c[9]}
    return rows


def prompt_rows():
    out = []
    for c in table_rows(ROOT / "docs" / "demo-prompts.md", r"[A-Z]\d+"):
        out.append({"id": c[0], "prompt": c[1], "expect": c[2], "screen": c[3] if len(c) > 3 else ""})
    return out


def first_sentence(text, n=140):
    t = re.sub(r"\s+", " ", text or "").strip()
    m = re.match(r"(.+?\.)(\s|$)", t)
    t = m.group(1) if m else t
    return t if len(t) <= n else t[: n - 1].rstrip() + "…"


def deployed():
    """The named assets setup deploys, read from elastic/ so the list cannot drift from what is deployed."""
    def load(pattern):
        return [json.loads(f.read_text()) for f in sorted((ROOT / "elastic").glob(pattern))]
    side = {"security": "Security", "observability": "Observability", "search": "Security"}
    out = []
    dash = [{**d, "side": "Security"} for d in load("security/dashboards/*.json")] + [{**d, "side": "Observability"} for d in load("observability/dashboards/*.json")]
    out.append({"kind": "Dashboards", "items": [{"name": d["title"], "side": d["side"], "what": first_sentence(d.get("description"))} for d in dash]})
    agents = load("search/agents/*.json")
    tools = load("search/tools/*.json")
    out.append({"kind": "Agent", "items": [{"name": a["name"], "side": "Security", "what": first_sentence(a.get("description"), 220)} for a in agents]})
    out.append({"kind": "Advisor tools (read-only ES|QL)", "items": [{"name": t["id"], "side": "Security", "what": first_sentence(t.get("description"))} for t in tools]})
    out.append({"kind": "Detection rules (Security)", "items": [{"name": r["name"], "side": "Security", "what": f'{r["severity"]} severity, runs every {r["interval"]}'} for r in load("security/rules/*.json")]})
    out.append({"kind": "Alerting rules (Observability)", "items": [{"name": r["name"], "side": "Observability", "what": ("SLO burn rate" if r["rule_type_id"] == "slo.rules.burnRate" else "custom threshold" if r["rule_type_id"].endswith("custom_threshold") else r["rule_type_id"]) + f', checks every {r["schedule"]["interval"]}'} for r in load("observability/rules/*.json")]})
    out.append({"kind": "SLOs (Observability)", "items": [{"name": o["name"], "side": "Observability", "what": f'target {o["objective"]["target"] * 100:g}% over {o["timeWindow"]["duration"]}'} for o in load("observability/slos/*.json")]})
    out.append({"kind": "Cases (Security)", "items": [{"name": c["title"], "side": "Security", "what": f'{c["severity"]} severity, alerts attached'} for c in load("security/cases/*.json")]})
    return out


def model():
    rows = source_rows()
    by_id = {s["id"]: s for s in SRC["sources"]}
    cards = []
    for c in ENR["cards"]:
        r = rows[c["row"]]
        s = by_id[c["source"]]
        cards.append({**r, **c, "kind": s.get("kind"), "package_name": s.get("package"), "package_version": s.get("version"), "data_streams": s["data_streams"], "where": s["project"]})
    def count(pattern):
        return len(list((ROOT / "elastic").glob(pattern)))
    built = [{"label": "Dashboards", "n": count("*/dashboards/*.json"), "what": "all tagged `demo`: the AI Overview (Security), AI Spend (priced model usage) and the Claims Assistant service view (Observability)"},
             {"label": "Detection rules (Security)", "n": count("security/rules/*.json"), "what": "ES|QL rules, including two cross-lane rules that join two sources"},
             {"label": "Alerting rules and SLO burn rates (Observability)", "n": count("observability/rules/*.json"), "what": "budget and model-drift rules, a Claims Assistant slow-or-failing rule, and one burn-rate rule per SLO"},
             {"label": "SLOs", "n": count("observability/slos/*.json"), "what": "token budget burn, in-house LLM reliability, Claims Assistant availability and response time"},
             {"label": "Cases", "n": count("security/cases/*.json"), "what": "one per story, with the alerts attached"},
             {"label": "Advisor tools", "n": count("search/tools/*.json"), "what": "read-only ES|QL tools behind the AI Risk Advisor, plus one agent"},
             {"label": "Customer-configuration lookups", "n": len(ENR["lookups"]), "what": "catalogue, budgets, price list, MCP servers, use areas"},
             {"label": "Replay generator", "n": 1, "what": "seeded raw events for every source, replayed through the real entry points"}]
    return {"story": STORY, "built": built, "deployed": deployed(), "bespoke_note": ENR.get("bespoke_note", ""), "groups": ENR["groups"], "families": ENR["pipeline_families"], "lookups": ENR["lookups"], "cards": cards, "examples": ENR["examples"], "stages": ENR["stages"],
            "prompts": prompt_rows(), "customer_config": SRC["customer_config"]}


# ------------------------------------------------------------------ the printable cheat sheet
def fig(text):
    """Figures are live in the console; the printable sheet shows the label instead of a number, so it can never go stale."""
    def label(m):
        f = STORY["figures"].get(m.group(1))
        if not f:
            return m.group(0)
        return "\u2039" + f["label"] + (" (seeded by the generator)" if f.get("basis") == "seeded" else "") + "\u203a"
    return re.sub(r"\{(\w+)\}", label, text)


def script():
    S = STORY
    c = S["company"]
    L = ["<!-- Generated from guide/story.json by scripts/build_guide.py. Edit the story, not this file. -->", "",
         f"# Demo cheat sheet: {S['title']}", "",
         "This is the printable form of the presenter console (`./demo guide`). The slides carry no live figures. The console's Live demo tab shows the live figures; here a figure appears as a label in angle quotes, so this page can never show a stale number.", "",
         f"**{c['name']}.** {c['what']} {c['adopted']} Cast: {c['cast']} {c['tension']}", "", f"**Tone:** {S['tone']}", "", "## Before you present", ""]
    for i, p in enumerate(S["preflight"], 1):
        L.append(f"{i}. {p['text']}" + (f" `{p['command']}`" if p.get("command") else ""))
    L += ["", "**Presenter rule.** " + S["presenter_rule"], "", "---", ""]
    def body(sl):
        if sl.get("sub"):
            L.extend([fig(sl["sub"]), ""])
        for col in sl.get("columns", []):
            L.append("- **" + col["title"] + "**" + (": " + col["text"].rstrip(".") if col.get("text") else "") + "".join("; " + i for i in col.get("items", [])) + (". Gain: " + col["value"] if col.get("value") else ""))
        if sl.get("columns"):
            L.append("")
        for st in sl.get("stages", []):
            L.append("- **" + st["title"] + "**: " + "; ".join((g["title"] + " (" + ", ".join(g["items"]) + ")") if g["title"] else ", ".join(g["items"]) for g in st["groups"]))
        if sl.get("stages"):
            L.append("")
        if sl.get("bridge"):
            L.extend([sl["bridge"] + (" " + sl["bridge_more"] if sl.get("bridge_more") else ""), ""])
        if sl.get("quote"):
            L.extend([f"> {sl['quote']}", ""] + [f"- **{x['title']}**: {x['text']}" for x in sl["labels"]] + [""])
        if sl.get("tiles"):
            L.extend([f"- **{t['title']}**: {t['text']} {t['stake']}" + (f" ({t['source']})" if t.get("source") else "") for t in sl["tiles"]] + [""])
        if sl.get("figures"):
            L.extend(["**Figures:** " + "; ".join(S["figures"][f["key"]]["label"] for f in sl["figures"]), ""])
        for f in [sl.get("foot"), sl.get("foot2")] + sl.get("foots", []):
            if f:
                L.extend([fig(f), ""])
        if sl.get("advisor"):
            L.extend([f"**Ask the advisor ({sl['advisor']['id']}):** \"{sl['advisor']['prompt']}\"", ""])
        if sl.get("open"):
            L.extend(["**Then show:** " + "; ".join(f"**{o['label']}**" for o in sl["open"]), ""])
        L.extend(["**Notes:**"] + [f"- {fig(x)}" for x in sl["notes"]])
        if sl.get("checks"):
            L.extend(["", "**A good answer contains:**"] + [f"- {x}" for x in sl["checks"]])
        if sl.get("watch"):
            L.extend(["", f"**Watch out:** {sl['watch']}"])
        L.extend(["", "---", ""])
    L.extend(["## The slides (about eight minutes)", ""])
    for n, sl in enumerate(S["slides"], 1):
        L.extend([f"### {n}. {sl['headline']}", "", f"*{sl['chapter']}*", ""])
        body(sl)
    L.extend(["## The live demo (in this order)", ""])
    for n, sl in enumerate(S["demo"], 1):
        L.extend([f"### Demo {n}. {sl['headline']}", "", f"*{sl['chapter']}*", ""])
        body(sl)
    L += ["## If they ask", "", "| If they ask... | Ask the advisor | Show | Note |", "|---|---|---|---|"]
    for b in S["ifthey"]:
        L.append(f"| {b['ifthey']} | {', '.join(b['prompts'])} | {'; '.join('**' + i['label'] + '**' for i in b['show'])} | {fig(b['note'])} |")
    L += ["", "## Limits to state openly (when relevant)", ""] + [f"- {x}" for x in S["limits"]]
    L += ["", "## If something goes wrong", ""] + [f"- {x}" for x in S["recovery"]]
    return "\n".join(L) + "\n"


def main():
    model_text = json.dumps(model(), indent=1, ensure_ascii=False) + "\n"
    files = {ROOT / "guide" / "model.json": model_text, ROOT / "docs" / "demo-script.md": script()}
    if "--check" in sys.argv:
        stale = [str(p.relative_to(ROOT)) for p, t in files.items() if not p.exists() or p.read_text() != t]
        print("up to date" if not stale else "out of date: " + ", ".join(stale))
        return 1 if stale else 0
    for p, t in files.items():
        p.write_text(t)
        print("wrote", p.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
