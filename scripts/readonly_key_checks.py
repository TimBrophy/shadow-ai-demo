#!/usr/bin/env python3
"""Check: a user with only viewer privileges cannot change anything through the Kibana and Elasticsearch APIs that the agent's internal API tools could reach.
Uses READONLY_CLOUD_API_KEY (security-viewer + observability-viewer). Each write is attempted with a throwaway object; if one unexpectedly succeeds it is deleted and the check fails.
Prints HTTP statuses only, never the key."""
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from generator.run import read_env  # noqa: E402

E = read_env()
KEY = E["READONLY_CLOUD_API_KEY"]
FAILS = []


def call(method, url, body=None):
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None, method=method,
                                 headers={"Authorization": f"ApiKey {KEY}", "kbn-xsrf": "true", "Content-Type": "application/json", "Elastic-Api-Version": "2023-10-31"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, None


def check(name, ok, detail):
    print(f"  [{'OK' if ok else 'FAIL'}] {name}: {detail}")
    if not ok:
        FAILS.append(name)


KB, ES = E["KIBANA_URL"], E["ELASTICSEARCH_URL"]
print("== can read")
st, r = call("POST", f"{ES}/_query", {"query": 'FROM .alerts-security.alerts-* | WHERE kibana.alert.rule.name LIKE "Shadow AI*" | STATS n = COUNT(*)'})
check("read the alerts index", st == 200, f"HTTP {st}")
st, r = call("GET", f"{KB}/api/cases/_find?owner=securitySolution&perPage=1")
check("read cases", st == 200, f"HTTP {st}")
print("\n== cannot write (what an agent's API tools would need)")
st, r = call("POST", f"{KB}/api/detection_engine/rules", {"rule_id": "zz-ro-check", "name": "zz", "description": "zz", "risk_score": 1, "severity": "low", "type": "query", "query": "*", "index": ["logs-*"], "enabled": False})
if st == 200:
    call("DELETE", f"{KB}/api/detection_engine/rules?rule_id=zz-ro-check")
check("create a detection rule", st in (401, 403), f"HTTP {st} (want 403)")
st, r = call("POST", f"{KB}/api/cases", {"title": "zz read-only check", "description": "zz", "tags": [], "owner": "securitySolution", "connector": {"id": "none", "name": "none", "type": ".none", "fields": None},
                                          "settings": {"syncAlerts": False}, "severity": "low"})
if st == 200 and r and r.get("id"):
    call("DELETE", f"{KB}/api/cases?ids=%5B%22{r['id']}%22%5D")
check("create a case", st in (401, 403), f"HTTP {st} (want 403)")
st, r = call("POST", f"{ES}/.alerts-security.alerts-default/_update_by_query", {"query": {"match_none": {}}, "script": "ctx._source.x=1"})
check("update alerts directly in Elasticsearch", st in (401, 403), f"HTTP {st} (want 403)")
st, r = call("POST", f"{KB}/api/detection_engine/signals/status", {"signal_ids": ["zz-none"], "status": "closed"})
check("close alerts through the Kibana alerts API", st in (401, 403), f"HTTP {st} (want 403)")
st, r = call("POST", f"{KB}/api/agent_builder/tools", {"id": "zz_ro_check", "type": "esql", "description": "zz", "tags": [], "configuration": {"query": "ROW x = 1", "params": {}}})
if st == 200:
    call("DELETE", f"{KB}/api/agent_builder/tools/zz_ro_check")
check("create an Agent Builder tool", st in (401, 403), f"HTTP {st} (want 403)")
print("\nRESULT:", f"FAIL {FAILS}" if FAILS else "read-only key checks passed")
sys.exit(1 if FAILS else 0)
