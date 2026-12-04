#!/usr/bin/env python3
"""Live asset inventory per project (what actually exists in Kibana, not what the files say)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import deploy  # noqa: E402

out = {}
for project in ("observability", "security"):
    inv = {}
    base, _ = deploy.PROJECTS[project]
    cloud = deploy.ENV["EC_API_KEY"]            # the scoped key cannot list stack-rule consumers; inventory is read-only
    st, r = deploy.call(base, cloud, "GET", "/api/dashboards?page=1&per_page=100")
    inv["dashboards"] = sorted(i["id"] for i in (r or {}).get("data", []) if i["id"].startswith("shadow-ai-")) if st == 200 else f"HTTP {st}"
    st, r = deploy.call(base, cloud, "GET", "/api/observability/slos?perPage=100")
    inv["slos"] = sorted(i["id"] for i in (r or {}).get("results", []) if i["id"].startswith("shadow-ai-")) if st == 200 else f"HTTP {st}"
    st, r = deploy.call(base, cloud, "GET", "/api/alerting/rules/_find?per_page=100")
    inv["rules"] = sorted(i["id"] for i in (r or {}).get("data", []) if "shadow-ai" in i.get("tags", [])) if st == 200 else f"HTTP {st}"
    if project == "security":
        st, r = deploy.call(base, cloud, "GET", "/api/detection_engine/rules/_find?per_page=100&filter=alert.attributes.tags:%22shadow-ai%22")
        inv["detection_rules"] = sorted(i["rule_id"] for i in (r or {}).get("data", [])) if st == 200 else f"HTTP {st}"
        st, r = deploy.call(base, cloud, "GET", "/api/cases/_find?tags=shadow-ai&owner=securitySolution&perPage=100")
        inv["cases"] = sorted(f"{c['title'][:48]} [{c['severity']}, {c['totalAlerts']} alerts]" for c in (r or {}).get("cases", [])) if st == 200 else f"HTTP {st}"
    out[project] = inv
print(json.dumps(out, indent=1))
