#!/usr/bin/env python3
"""Execute every Agent Builder tool directly (no model) and print the first rows. Used while building and by advisor_checks.py."""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import deploy

def run(tid, params=None, routing=None):
    body = {"tool_id": tid, "tool_params": params or {}}
    if routing:
        body["project_routing"] = routing
    for k in (deploy.search_key(), deploy.ENV["EC_API_KEY"]):
        st, r = deploy.call(deploy.PROJECTS["security"][0], k, "POST", "/api/agent_builder/tools/_execute", body)
        if st not in (401, 403):
            break
    return st, r

if __name__ == "__main__":
    ids = sys.argv[1:] or sorted(p.stem for p in (deploy.ROOT / "elastic/search/tools").glob("*.json"))
    for t in ids:
        st, r = run(t)
        res = (r or {}).get("results", []) if isinstance(r, dict) else []
        print(f"\n## {t}: HTTP {st}")
        for x in res:
            d = x.get("data", {})
            if "values" in d:
                print("  cols:", [c["name"] for c in d["columns"]]); [print("  ", v) for v in d["values"][:4]]; print("  rows:", len(d["values"]))
            else:
                print("  ", str(x)[:400])
        if not res:
            print("  ", str(r)[:500])
