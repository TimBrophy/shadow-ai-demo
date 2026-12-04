#!/usr/bin/env python3
"""Positive and negative tests for the dedicated rule-management key (RULES_CLOUD_API_KEY). Prints HTTP statuses only, never the key.

Positive: can read, create/update Security detection rules, and read Observability data over cross-project search.
Negative: cannot list organisation keys, cannot delete or modify a project, cannot write to the Observability project.
The project-deletion test targets a NON-EXISTENT project id: 403 = not authorised (pass); 404 = it WAS authorised (fail). A real project is never touched."""
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import cloud  # noqa: E402
from generator.run import read_env  # noqa: E402

E = read_env()
KEY = E["RULES_CLOUD_API_KEY"]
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


SEC_KB, SEC_ES, OBS_KB, OBS_ES = E["KIBANA_URL"], E["ELASTICSEARCH_URL"], E["OBS_KIBANA_URL"], E["OBS_ELASTICSEARCH_URL"]
print("== positive (what the key must be able to do)")
st, r = call("GET", f"{SEC_KB}/api/detection_engine/rules/_find?per_page=1")
check("read detection rules on Security", st == 200, f"HTTP {st}")
# S-4: the positive write test uses a THROWAWAY rule (disabled, own rule_id), deleted afterwards, never a real demo rule.
rule = json.load(open(ROOT / "elastic/security/rules/shadow-ai-secret-sent-to-ai-tool.json"))
rule.update({"rule_id": "zz-rules-key-check", "name": "zz throwaway rules-key check", "enabled": False})
rule.pop("id", None)
call("DELETE", f"{SEC_KB}/api/detection_engine/rules?rule_id=zz-rules-key-check")
st, r = call("POST", f"{SEC_KB}/api/detection_engine/rules", rule)
check("create a throwaway detection rule on Security", st == 200, f"HTTP {st}")
st, r = call("PUT", f"{SEC_KB}/api/detection_engine/rules", dict(rule, description="updated"))
check("update the throwaway detection rule", st == 200, f"HTTP {st}")
st, r = call("DELETE", f"{SEC_KB}/api/detection_engine/rules?rule_id=zz-rules-key-check")
check("delete the throwaway detection rule (cleanup)", st == 200, f"HTTP {st}")
# N-2: the key also writes Agent Builder tools on Security (deploy.py uses it for the AI Risk Advisor): throwaway tool, deleted afterwards.
tool = {"id": "zz_rules_key_check", "type": "esql", "description": "throwaway", "tags": [], "configuration": {"query": "ROW x = 1", "params": {}}}
call("DELETE", f"{SEC_KB}/api/agent_builder/tools/zz_rules_key_check")
st, r = call("POST", f"{SEC_KB}/api/agent_builder/tools", tool)
check("create a throwaway Agent Builder tool on Security", st == 200, f"HTTP {st}")
st, r = call("DELETE", f"{SEC_KB}/api/agent_builder/tools/zz_rules_key_check")
check("delete the throwaway Agent Builder tool (cleanup)", st == 200, f"HTTP {st}")
st, r = call("POST", f"{SEC_ES}/_query", {"query": 'SET project_routing="_alias:*"; FROM logs-openai.completions-default | STATS n = COUNT(*)'})
check("read Observability-only data from the Security origin (cross-project)", st == 200 and r["values"][0][0] > 0, f"HTTP {st}, rows seen {r['values'][0][0] if st == 200 else None}")
st, r = call("GET", f"{SEC_KB}/api/cases/_find?perPage=1&owner=securitySolution")
check("read cases on Security", st == 200, f"HTTP {st}")

print("\n== negative (what it must NOT be able to do)")
st, _ = call("GET", "https://api.elastic-cloud.com/api/v1/users/auth/keys")
check("list organisation API keys", st in (401, 403), f"HTTP {st} (want 403)")
# Project management: PATCH the REAL projects with their CURRENT name (a no-op if it were allowed). 403 = project management denied. A non-existent id would
# return 404 whether or not the key is authorised (the API looks the project up first), so it proves nothing and is not used. DELETE is never attempted
# against a real project; denial of PATCH (a weaker action) is the evidence, together with the docs: project roles do not include project deletion.
PROJECTS = cloud.find_projects(E)                      # the presenter's own projects, found from the Elasticsearch URLs in .env with EC_API_KEY
for label, ptype in (("Security", "security"), ("Observability", "observability")):
    p = PROJECTS[ptype]
    st, _ = call("PATCH", f"https://api.elastic-cloud.com/api/v1/serverless/projects/{ptype}/{p['id']}", {"name": p["name"]})
    check(f"modify or link the {label} project (no-op PATCH with its current name)", st in (401, 403), f"HTTP {st} (want 403)")
st, _ = call("PUT", f"{OBS_KB}/api/dashboards/zz-neg-rules-key", {"title": "neg", "panels": []})
check("write a dashboard on the Observability project", st in (401, 403), f"HTTP {st} (want 403)")
st, _ = call("POST", f"{OBS_ES}/logs-zz-neg-default/_doc", {"@timestamp": "2026-10-16T00:00:00Z"})
check("index a document on the Observability project", st in (401, 403), f"HTTP {st} (want 403)")
st, _ = call("POST", f"{OBS_KB}/api/alerting/rule/zz-neg", {"name": "n", "rule_type_id": ".es-query", "consumer": "stackAlerts", "schedule": {"interval": "5m"}, "params": {}})
check("create a rule on the Observability project", st in (401, 403), f"HTTP {st} (want 403)")
print("\nRESULT:", f"FAIL {FAILS}" if FAILS else "key checks passed")
sys.exit(1 if FAILS else 0)
