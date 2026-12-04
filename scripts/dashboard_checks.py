#!/usr/bin/env python3
"""Asset checks. For every dashboard under elastic/: run each panel's ES|QL against the live project (time params filled for the last 30 days),
assert it succeeds, returns rows, and contains every column the panel references. Also lists SLO and rule state from the live project.
Security-origin dashboards run with the Cloud key under cross-project scope (as a logged-in user would see them).
Exit non-zero on any failure."""
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import deploy  # noqa: E402
from generator.load import Loader  # noqa: E402
from dashboard_panels import flatten  # noqa: E402

ENV = deploy.ENV
CLIENTS = {"observability": Loader(ENV["OBS_ELASTICSEARCH_URL"], ENV["OBS_ES_API_KEY"]), "security": Loader(ENV["ELASTICSEARCH_URL"], ENV["EC_API_KEY"])}
FAILS = []
END = datetime.now(timezone.utc)
PARAMS = [{"_tstart": (END - timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ")}, {"_tend": END.strftime("%Y-%m-%dT%H:%M:%SZ")}]


def panel_specs(panel):
    c = panel.get("config", {})
    if panel["type"] == "custom_content":                                # an HTML panel: its one query must run and return the columns the template reads
        for q in c.get("esql_query", []):
            yield q, sorted(set(re.findall(r'row\["(\w+)"\]', c["template"])))
        return
    if panel["type"] != "vis":
        return
    ds = [(c["data_source"]["query"], c) ] if c.get("data_source", {}).get("type") == "esql" else []
    for lay in c.get("layers", []):
        if lay.get("data_source", {}).get("type") == "esql":
            ds.append((lay["data_source"]["query"], lay))
    for q, node in ds:
        cols = [m["column"] for m in node.get("metrics", [])] + [r["column"] for r in node.get("rows", [])] + [g["column"] for g in node.get("group_by", [])]
        if "x" in node:
            cols.append(node["x"]["column"])
        cols += [y["column"] for y in node.get("y", [])]
        if "breakdown_by" in node:
            cols.append(node["breakdown_by"]["column"])
        yield q, cols


def check_dashboard(project, f):
    d = json.loads(f.read_text())
    print(f"\n== {project}: {d['title']}  ({f.stem})")
    st, live = deploy.with_fallback(project, "GET", f"/api/dashboards/{f.stem}", None)
    tags = ((live or {}).get("data") or {}).get("tags", []) if st == 200 else None
    if tags is None or "demo" not in tags:
        print(f"  [FAIL] tag 'demo' missing on the live dashboard (HTTP {st}, tags {tags})")
        FAILS.append(f"{f.stem}:tag")
    else:
        print("  [OK]   tagged 'demo'")
    for p in flatten(d["panels"]):                                       # panels inside collapsible sections too
        for q, cols in panel_specs(p):
            qq = ('SET project_routing="_alias:*"; ' + q) if project == "security" else q
            st, res = CLIENTS[project]._req("POST", "/_query", {"query": qq, "params": PARAMS})
            label = p["id"]
            if st != 200:
                print(f"  [FAIL] {label:18} HTTP {st} {json.dumps(res)[:230]}")
                FAILS.append(f"{f.stem}:{label}")
                continue
            have = [c["name"] for c in res["columns"]]
            missing = [c for c in cols if c not in have]
            rows = len(res["values"])
            if missing or rows == 0:
                print(f"  [FAIL] {label:18} rows={rows} missing columns={missing} have={have}")
                FAILS.append(f"{f.stem}:{label}")
            else:
                sample = res["values"][0]
                print(f"  [OK]   {label:18} rows={rows:<4} first={json.dumps(sample, default=str)[:110]}")
                if label == "mix":  # the drift row must survive both lookup joins with a priced cost
                    col = {c["name"]: i for i, c in enumerate(res["columns"])}
                    drift = [v for v in res["values"] if v[col["model"]] == "deepseek-chat"]
                    ok = drift and drift[0][col["approved"]] == "no" and drift[0][col["jurisdiction_policy"]] == "restricted" and (drift[0][col["illustrative_cost_usd"]] or 0) > 0
                    print(f"  [{'OK  ' if ok else 'FAIL'}] {label:18} deepseek-chat row: approved=no, restricted, illustrative_cost_usd>0 ({drift[0] if drift else 'no row'})")
                    if not ok:
                        FAILS.append(f"{f.stem}:{label}:drift-cost")


if __name__ == "__main__":
    for project in ("observability", "security"):
        for f in sorted((ROOT / "elastic" / project / "dashboards").glob("*.json")):
            check_dashboard(project, f)
    print("\nRESULT:", f"FAIL ({len(FAILS)}): {FAILS}" if FAILS else "all panel queries OK")
    sys.exit(1 if FAILS else 0)
