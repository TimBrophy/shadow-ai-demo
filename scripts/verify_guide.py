#!/usr/bin/env python3
"""Verify the presenter console's content against the repository (standard library only, no network, no live project):
  - every dashboard, case and prompt the story names exists (dashboard JSON under elastic/, prompt text equals docs/demo-prompts.md)
  - every figure key used in the story is defined, and every figure has a unit
  - the Data view matches elastic/sources.json and docs/sources.md: every source and every data stream is on a card, the group of each card matches the source's kind
    (official integration, standard OpenTelemetry, sanctioned exception), every lookup of sources.json is described and nothing else
  - no overclaim phrase in the story text
  - guide/model.json and docs/demo-script.md are up to date with guide/story.json (scripts/build_guide.py --check)
  python3 scripts/verify_guide.py        exit status 1 on any failure"""
import fnmatch
import html
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import build_guide as B  # noqa: E402

FAILS = []


def check(ok, label):
    print(("  [OK]   " if ok else "  [FAIL] ") + label)
    if not ok:
        FAILS.append(label)


story, enr, src = B.STORY, B.ENR, B.SRC
text = json.dumps([story, enr], ensure_ascii=False)

print("== story references")
dash = {p.stem: (p.parent.parent.name, json.loads(p.read_text())["title"]) for p in (ROOT / "elastic").glob("*/dashboards/*.json")}
slides = story["slides"]
demo = story["demo"]
refs = [o for sl in slides + demo for o in sl.get("open", [])] + [o for b in story["ifthey"] for o in b["show"]]
for r in refs:
    if r["kind"] == "dashboard":
        check(r["ref"] in dash and dash[r["ref"]][0] == r["project"], f"dashboard {r['ref']} exists on {r['project']}")
    else:
        check(r["kind"] in ("cases", "apm", "slos"), f"link kind {r['kind']} is one the console can build")
prompts = {p["id"]: p["prompt"] for p in B.prompt_rows()}
for sl in slides + demo:
    if sl.get("advisor"):
        a = sl["advisor"]
        check(prompts.get(a["id"]) == a["prompt"], f"prompt {a['id']} equals docs/demo-prompts.md")
for b in story["ifthey"]:
    for pid in b["prompts"]:
        check(pid in prompts, f"if-they-ask prompt {pid} exists")
check(len(slides) <= 9, f"at most 9 slides, the cover and eight content slides ({len(slides)})")
check(all(len(sl["notes"]) <= 3 for sl in slides + demo), "at most 3 presenter notes per slide")
check(all(len(sl.get("checks", [])) <= 3 for sl in slides + demo), "at most 3 checks per slide")
check(not any(sl.get("figures") or re.search(r"\{\w+\}", json.dumps(sl)) for sl in slides), "the audience slides carry no live figure")
check(any(sl.get("advisor", {}).get("id") == "K6" for sl in demo), "the live demo ends on the join (K6)")
check(demo and demo[-1].get("advisor", {}).get("id") == "K6", "K6 is the last demo step")

for sl in slides + demo:
    for o in sl.get("open", []):
        if o.get("panel"):
            check(o["panel"] in (ROOT / "elastic" / o["project"] / "dashboards" / (o["ref"] + ".json")).read_text(), f"panel '{o['panel'][:50]}' exists on dashboard {o['ref']}")

print("== figures")
fkeys = {f["key"] for sl in slides + demo for f in sl.get("figures", [])}
used = set(re.findall(r"\{(\w+)\}", text)) | fkeys
for k in sorted(used):
    check(k in story["figures"] and story["figures"][k].get("unit") in ("usd", "usd2", "usd4", "pct", "n", "date", "sec", "text"), f"figure {k} defined with a unit")
gd = (ROOT / "scripts" / "guide_data.py").read_text()
for k in story["figures"]:
    check(f'"{k}"' in gd, f"figure {k} is computed by guide_data.py")

print("== sources and groups")
by_id = {s["id"]: s for s in src["sources"]}
cards = enr["cards"]
kind_group = {"integration": "official", "standard_otel": "standard", "exception_reference_pattern": "bespoke", "exception_custom_integration": "bespoke"}
for c in cards:
    s = by_id.get(c["source"])
    check(s is not None and kind_group.get(s["kind"]) == c["group"], f"card row {c['row']} ({c['source']}): group {c['group']} matches kind {s and s['kind']}")
covered = {pat for c in cards for pat in by_id[c["source"]]["data_streams"]}
for s in src["sources"]:
    for pat in s["data_streams"]:
        check(pat in covered, f"stream {pat} appears on a card")
check({l["index"] for l in enr["lookups"]} == {c["index"] for c in src["customer_config"]}, "the lookups described equal customer_config in sources.json")
rows = B.source_rows()
check(set(c["row"] for c in cards) == set(rows), "every row of docs/sources.md has a card")
for c in cards:
    for j in c["joins"]:
        check(j in {l["index"] for l in enr["lookups"]}, f"card {c['row']} join {j} is a described lookup")

print("== wording")
NEG = r"\b(never|not|no|without|cannot|can't|does not|do not|nothing)\b|n't"
def strings(o):
    if isinstance(o, str):
        yield o
    elif isinstance(o, dict):
        for v in o.values():
            yield from strings(v)
    elif isinstance(o, list):
        for v in o:
            yield from strings(v)
def sentences(_t):
    return [x for t in strings([story, enr]) for x in re.split(r"(?<=[.!?])\s+", t) if x.strip()]
for phrase in ("we are compliant", "fully compliant", "is certified", "certified", "guarantees", "proves that", "switched off", "bypassed review", "total AI spend", "free of bias", "bias free", "bias-free", "poisoning-free"):
    bad = []
    for sent in sentences(text):
        for m in re.finditer(re.escape(phrase), sent, re.I):
            before, after = sent[:m.start()], sent[m.end():]
            flagged_context = sent.rstrip().endswith("?") or re.search(r"red flag|calling|describe|say that|says? (?:yes|it is)|tempted|decline|certify|certification|watch for|\bask\b|prompt|question", sent, re.I)
            if not (re.search(NEG, before, re.I) or flagged_context) or re.search(r"\bbut\b", after, re.I):
                bad.append(sent.strip()[:90])
    check(not bad, f"no unqualified '{phrase}'" + (f": {bad[0]}" if bad else ""))

print("== typed numbers and style in the slide text")
ALLOWED = {"2,000", "2025", "7", "30", "429", "95", "4", "3", "2", "1"}
EXTERNAL = {"company": {"88", "48", "51", "2,001", "2026", "4.99", "43", "20", "12"}}      # published third-party statistics on the audience slide; each is sourced on the slide, see the check below
for sl in slides + demo:
    for field in list(strings({k: x for k, x in sl.items() if k not in ("id", "kind", "advisor", "open", "step")})):
        plain = re.sub(r"\{\w+\}", "", field)
        nums = [n for n in re.findall(r"\d[\d,.]*", plain) if n.rstrip(".,%") not in ALLOWED | EXTERNAL.get(sl["id"], set())]
        check(not nums, f"slide {sl['id']}: no typed figure" + (f" ({nums[0]} in: {field[:60]})" if nums else ""))
style = {"em dash": "\u2014", "'not just' or 'not only'": r"\bnot (just|only|merely)\b|\bmore than just\b", "'X, not Y' contrast": r"[a-z], not [a-z]|\.\s+Not\b|,\s+never\b|\brather than\b"}
DOCS = {n: (ROOT / n).read_text() for n in ("README.md", "docs/sources.md", "docs/demo-prompts.md") if (ROOT / n).exists()}
for label, rx in style.items():
    bad = [x[:80] for x in strings([story]) if re.search(rx, x, re.I)]
    for n, t in DOCS.items():
        bad += [f"{n}: {line.strip()[:60]}" for line in t.splitlines() if re.search(rx, re.sub(r"`[^`]*`", "", line), re.I)]
    check(not bad, f"no {label} in the story text and the shipped docs" + (f": {bad[0]}" if bad else ""))


print("== run flow (the tell and the show)")
runs = story.get("run", [])
dids = {d["id"] for d in demo}
check([b["id"] for b in runs] == ["open", "cost", "risk", "assistant", "join", "close"], "the run flow is the premise, the four demo steps and the close, in order")
check(all(b.get("demo") in dids for b in runs if b.get("demo")) and {b.get("demo") for b in runs if b.get("demo")} == dids, "every demo step has exactly one run beat")
check(all(2 <= len(b["tell"]["lines"]) <= 3 and len(b["tell"]["headline"]) > 15 for b in runs), "each tell has a headline and two or three lines")
check(all(len(b.get("look", [])) == 3 for b in runs if b.get("demo")), "each show has three things to point at")
runtext = [t for b in runs for t in strings([b])]
bad_run = [t for t in runtext if re.search(r"\d", t)]
check(not bad_run, "the run flow carries no typed figure" + (f" ({bad_run[0][:60]})" if bad_run else ""))

th = story.get("thesis", {})
check(len(th.get("line", "")) > 60 and "Elastic" in th.get("line", ""), "the story states one thesis that names Elastic")
check(all(all(b.get("why", {}).get(k) for k in ("proves", "detail", "otherwise")) for b in runs if b.get("demo")), "each demo step says what it proves, the capability behind it and what the same answer takes without one platform")
lay = next((b.get("layer") for b in runs if b["id"] == "open"), None) or {}
check(len(lay.get("inputs", [])) == 3 and lay.get("platform") and lay.get("outputs"), "the opening beat carries the one-layer diagram: three kinds of evidence, the platform and what it answers")
check(next((b.get("thesis_repeat") for b in runs if b["id"] == "close"), False), "the close repeats the thesis")

DL, SL = story.get("delivery_labels", {}), story.get("scope_labels", {})
check(set(DL) == {"ootb", "cfg", "cus", "road"} and set(SL) == {"security", "ops", "records"}, "the four delivery labels and the three evidence kinds are defined")
dem = [b for b in runs if b.get("demo")]
check(all(1 <= len(b.get("delivered", [])) <= 4 and all(d["label"] in DL and len(d["text"]) > 30 for d in b.get("delivered", [])) for b in dem), "each demo step says how it is delivered, with a defined label on every line")
check(all(b.get("scope") and set(b["scope"]) <= set(SL) for b in dem), "each demo step names the evidence it uses")
check(next((set(b["scope"]) for b in dem if b["id"] == "join"), set()) == set(SL), "the join step uses all three kinds of evidence")
check(any("pre-release" in d["text"] for b in dem for d in b.get("delivered", [])) and any("tech preview" in d["text"] for b in dem for d in b.get("delivered", [])), "the delivery lines flag the pre-release integration and the tech preview")

print("== card streams equal sources.json")
for c in cards:
    named = set(re.findall(r"`([^`]+)`", rows[c["row"]]["streams"]))
    patterns = by_id[c["source"]]["data_streams"]
    ok_ = all(any(fnmatch.fnmatch(n, p) for p in patterns) for n in named if not n.startswith("..."))
    check(ok_, f"row {c['row']}: the streams named in docs/sources.md belong to source {c['source']}")

print("== wording and the data-flow slide")
by = {sl["id"]: sl for sl in slides}
cv = by.get("cover", {})
check("control" in cv.get("headline", "") and "token" in cv.get("headline", "") and "enterprise" in cv.get("headline", ""), "cover: the title is about control of AI use and token consumption across the enterprise")
check([sl["id"] for sl in slides] == ["cover", "company", "worlds", "today", "layer", "question", "coverage", "agenda", "discover"], "cover slide first, then the eight content slides in order")
check(len(by["company"]["tiles"]) == 3 and all(len(t.get("stake", "")) > 20 for t in by["company"]["tiles"]), "slide 1: each of the three questions carries a consequence line")
check(by["company"].get("sub_source") and all(t.get("source") for t in by["company"]["tiles"]), "slide 1: the opening statistic and each question's statistic name their source")
check("Kamino" not in json.dumps({k: x for k, x in by["company"].items() if k != "notes"}), "slide 1: generic, the company example is introduced on the cover and slide 2")
check("third" in by["worlds"].get("bridge_more", "") and "approved-tools" in by["worlds"]["bridge_more"], "slide 2: the bridge names the company's own records as the third ingredient")
check(len(by["today"]["columns"]) == 5 and "weeks" in by["today"]["foot"], "slide 3: five categories and the by-hand cost in the foot")
check(any(re.search(r"by-hand|fourth slide", n) for sl in demo if sl["id"] == "join" for n in sl["notes"]), "K6 demo notes return to slide 3's by-hand line")
check(by["coverage"]["columns"][0]["title"].lower().startswith("ready to use") and "pre-release" in by["coverage"]["columns"][0]["text"], "coverage slide: the first column is the proof point and keeps the pre-release flag")
check(len(by["coverage"]["columns"]) == 3 and by["coverage"].get("foot", "").startswith("Not covered"), "coverage slide: three columns and a one-line statement of what is not covered")
check(all(c.get("value") for c in by["agenda"]["columns"]) and "AI Risk Advisor" in by["agenda"].get("advisor_band", {}).get("title", "") and all(c.get("ask_from") for c in by["agenda"]["columns"]) and "illustrative" in by["agenda"]["foot"], "agenda slide: a value line per step, the advisor band with the question asked at each step, and the spend honesty line")
check("map" in by["discover"]["foot"] and "gaps" in by["discover"]["foot"], "slide 8: the foot says what the working session yields")
fl = by["layer"]
check(fl["kind"] == "flow" and [s["title"] for s in fl["stages"]] == ["Where the data comes from", "How it arrives", "One layer", "What it powers"], "slide 4 is the data-flow diagram with its four stages in flow order")
check(len(fl["stages"][0]["groups"]) == 3 and len(fl["foots"]) == 2, "slide 4: three source groups and the two differentiators")
flow_text = json.dumps(fl, ensure_ascii=False)
tech = {s["package"] for s in src["sources"] if s.get("package")} | {s["id"] for s in src["sources"]} | {p.split("-")[-1].split(".")[0] for s in src["sources"] for p in s["data_streams"]}
bad = sorted(x for x in tech if len(x) > 3 and re.search(rf"\b{re.escape(x)}\b", flow_text, re.I))
check(not bad and not re.search(r"\w+\.\w+|\w+_\w+|logs-|metrics-|traces-|ILM|ingest pipeline|data stream", flow_text), "slide 4 names no package, field, index or product internals" + (f": {bad[0]}" if bad else ""))
appjs = (ROOT / "guide" / "web" / "app.js").read_text()
check('["slides"' not in appjs and "slideBody" not in appjs and "notes-toggle" not in appjs, "the console renders no slides")
check(re.search(r'\|\| "run"\)', appjs) is not None, "the console opens on the Present view")
check(re.search(r'const TABS = \[\["run", "Present"\], \["prep", "Prepare"\], \["backup", "Backup"\]\]', appjs) is not None, "the top bar has three entries: Present, Prepare, Backup")

print("== generated files")
r = subprocess.run([sys.executable, str(ROOT / "scripts" / "build_guide.py"), "--check"], capture_output=True, text=True)
check(r.returncode == 0, "guide/model.json and docs/demo-script.md are up to date (" + r.stdout.strip() + ")")

print("\nRESULT:", f"FAIL ({len(FAILS)})" if FAILS else "all guide checks passed")
sys.exit(1 if FAILS else 0)
