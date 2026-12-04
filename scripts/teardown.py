#!/usr/bin/env python3
"""Remove the demo's Kibana assets (the ids in elastic/) from both projects. Add --data to also delete the demo data streams and lookups."""
import argparse
import sys
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))
import json  # noqa: E402

import deploy  # noqa: E402
from generator.load import Loader  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--data", action="store_true")
ap.add_argument("--revoke-rules-key", action="store_true", help="also revoke RULES_CLOUD_API_KEY (implied by --data). Revocation can lag: a revoked Cloud key kept authenticating for hours in testing.")
a = ap.parse_args()
for project in ("observability", "security"):
    print(f"== {project}")
    for kind, sub, path in (("rule", "rules", "/api/alerting/rule/{id}"), ("slo", "slos", "/api/observability/slos/{id}"), ("dashboard", "dashboards", "/api/dashboards/{id}")):
        for f in sorted((ROOT / "elastic" / project / sub).glob("*.json")) if (ROOT / "elastic" / project / sub).exists() else []:
            i = json.loads(f.read_text())["id"] if kind == "slo" else f.stem
            st, _ = deploy.with_fallback(project, "DELETE", path.format(id=i), None)
            print(f"  {kind:9} {i}: HTTP {st}")
print("== search (Agent Builder)")
for sub, api in (("agents", "/api/agent_builder/agents"), ("tools", "/api/agent_builder/tools")):
    for f in sorted((ROOT / "elastic" / "search" / sub).glob("*.json")) if (ROOT / "elastic" / "search" / sub).exists() else []:
        i = json.loads(f.read_text())["id"]
        st, _ = deploy.call(deploy.PROJECTS["security"][0], deploy.search_key(), "DELETE", f"{api}/{i}")
        if st in (401, 403):
            st, _ = deploy.call(deploy.PROJECTS["security"][0], deploy.ENV["EC_API_KEY"], "DELETE", f"{api}/{i}")
        print(f"  {sub[:-1]:9} {i}: HTTP {st}")
if a.data:
    env = deploy.ENV
    for name, url, key, streams in (("security", env["ELASTICSEARCH_URL"], env["ES_API_KEY"], None), ("observability", env["OBS_ELASTICSEARCH_URL"], env["OBS_ES_API_KEY"], None)):
        L = Loader(url, key)
        for idx in ("logs-ref_ai.catalogue", "logs-ref_ai.budgets", "logs-ref_ai.pricing"):
            print(f"  {name} lookup {idx}: HTTP {L._req('DELETE', '/' + idx)[0]}")
    from generator.run import SOURCES
    for n, (proj, idx, _) in SOURCES.items():
        L = Loader(env["ELASTICSEARCH_URL"], env["ES_API_KEY"]) if proj == "security" else Loader(env["OBS_ELASTICSEARCH_URL"], env["OBS_ES_API_KEY"])
        print(f"  {proj} data stream {idx}: HTTP {L.delete_data_stream(idx)}")
if a.data or a.revoke_rules_key:
    import urllib.request
    for label, var in (("rules key", "RULES_CLOUD_API_KEY_ID"), ("read-only checker key", "READONLY_CLOUD_API_KEY_ID")):
        kid = deploy.ENV.get(var)
        if not kid:
            print(f"  {label}: {var} not in .env (revoke it in the Cloud console, Organization > API keys, if it exists)")
            continue
        req = urllib.request.Request(f"https://api.elastic-cloud.com/api/v1/users/auth/keys/{kid}", method="DELETE", headers={"Authorization": f"ApiKey {deploy.ENV['EC_API_KEY']}"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                print(f"  {label} {kid}: revoked, HTTP {r.status} (it may keep authenticating for a while; run create_rules_key.py and deploy again before the next demo)")
        except urllib.error.HTTPError as e:
            print(f"  {label} {kid}: HTTP {e.code}")
