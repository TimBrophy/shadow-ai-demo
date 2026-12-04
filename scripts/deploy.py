#!/usr/bin/env python3
"""Deploy the demo's Kibana assets (dashboards, SLOs, rules) from elastic/ to the two Serverless projects. Idempotent: safe to re-run.

  python3 scripts/deploy.py                  # assets only
  python3 scripts/deploy.py --data           # load data, reset alerts/SLOs, deploy, wait for the rules to alert, create cases (~15 min, one command)
  python3 scripts/deploy.py --reset-alerts   # after a manual data reload: delete old alerts and cases
  python3 scripts/deploy.py --only security --cases-only   # (re)create cases and attach the current alerts
  python3 scripts/deploy.py --only observability|security
  python3 scripts/deploy.py --dry-run

Auth: per-project scoped keys (ES_API_KEY / OBS_ES_API_KEY) by default; Observability SLOs/rules fall back to the Cloud key on 403.
Asset ids come from file names (dashboards, rules) or the `id` field (SLOs), so a re-run updates in place.
"""
import argparse
import json
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from generator.load import Loader  # noqa: E402
from generator.run import read_env  # noqa: E402

sys.stdout.reconfigure(line_buffering=True)      # progress lines (SLO and alert waits) must appear immediately, also when output is redirected to a file
ENV = read_env()
PROJECTS = {"observability": (ENV["OBS_KIBANA_URL"], ENV["OBS_ES_API_KEY"]), "security": (ENV["KIBANA_URL"], ENV["ES_API_KEY"])}
FAILS = []


def call(base, key, method, path, body=None):
    h = {"Authorization": f"ApiKey {key}", "kbn-xsrf": "true", "Content-Type": "application/json", "Elastic-Api-Version": "2023-10-31"}
    req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        raw = e.read().decode()[:700]
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, raw


def with_fallback(project, method, path, body):
    base, key = PROJECTS[project]
    st, r = call(base, key, method, path, body)
    if st == 403:                                          # scoped key lacks a feature privilege: use the Cloud key for this call
        st, r = call(base, ENV["EC_API_KEY"], method, path, body)
    return st, r


def report(kind, name, st, r, ok=(200, 201, 204)):
    good = st in ok
    print(f"  [{'OK' if good else 'FAIL'}] {kind:9} {name}  -> HTTP {st}" + ("" if good else f"  {str(r)[:260]}"))
    if not good:
        FAILS.append(f"{kind} {name}")


def render_dashboard(path):
    """A dashboard file with its placeholders filled from the presenter's own .env: no committed file holds a project URL."""
    text = Path(path).read_text().replace("{{SECURITY_KIBANA_URL}}", ENV["KIBANA_URL"].rstrip("/")).replace("{{OBS_KIBANA_URL}}", ENV["OBS_KIBANA_URL"].rstrip("/"))
    return json.loads(text)


def deploy_dashboards(project, dry):
    for f in sorted((ROOT / "elastic" / project / "dashboards").glob("*.json")):
        body = render_dashboard(f)               # link-outs now point at the projects in THIS .env
        body.setdefault("tags", ["demo"])        # every demo dashboard carries the tag `demo`, so they are easy to find in Kibana
        if dry:
            print(f"  [dry] dashboard {f.stem}")
            continue
        st, r = with_fallback(project, "PUT", f"/api/dashboards/{f.stem}", body)
        report("dashboard", f.stem, st, r)


def deploy_slos(project, dry):
    for f in sorted((ROOT / "elastic" / project / "slos").glob("*.json")):
        body = json.loads(f.read_text())
        if dry:
            print(f"  [dry] slo {body['id']}")
            continue
        st, _ = with_fallback(project, "GET", f"/api/observability/slos/{body['id']}", None)
        if st == 200:
            upd = {k: v for k, v in body.items() if k != "id"}
            st, r = with_fallback(project, "PUT", f"/api/observability/slos/{body['id']}", upd)
        else:
            st, r = with_fallback(project, "POST", "/api/observability/slos", body)
        report("slo", body["id"], st, r)


def deploy_detection_rules(project, dry):
    """Security detection rules. Created with the dedicated least-privilege CLOUD key (RULES_CLOUD_API_KEY, scripts/create_rules_key.py): a rule keeps the credential of its
    creator, and the cross-project rules (token budget) only see the linked project when they run under a Cloud key (docs: cross-project search and detection rules)."""
    base, _ = PROJECTS[project]
    # Which credential the rules are created (and therefore run) under: the dedicated least-privilege RULES_CLOUD_API_KEY (Rule author on Security, viewer on Observability, 30 days;
    # scripts/create_rules_key.py). The lookup indices are named logs-ref_ai.* because LOOKUP JOIN needs privileges the Security roles hold only on logs-*.
    # Override with RULES_KEY_ENV=EC_API_KEY (env var or .env) only to diagnose; scripts/rules_key_coverage.py shows which rules each key can run.
    import os
    key_name = os.environ.get("RULES_KEY_ENV") or ENV.get("RULES_KEY_ENV") or "RULES_CLOUD_API_KEY"
    key = ENV[key_name]
    print(f"  (detection rules are created under {key_name})")
    for f in sorted((ROOT / "elastic" / project / "rules").glob("*.json")):
        body = json.loads(f.read_text())
        rid = body["rule_id"]
        if dry:
            print(f"  [dry] detection rule {rid}")
            continue
        st, cur = call(base, key, "GET", f"/api/detection_engine/rules?rule_id={rid}")
        if st == 200:
            st, r = call(base, key, "PUT", "/api/detection_engine/rules", body)     # addressed by rule_id only (id and rule_id are mutually exclusive)
        else:
            st, r = call(base, key, "POST", "/api/detection_engine/rules", body)
        report("det-rule", rid, st, r)


def deploy_cases(project, dry):
    """Cases for the seeded stories, with the real alerts attached. Idempotent: a case is matched by its tag `shadow-ai-case:<key>`; only alerts not yet attached are attached."""
    base, _ = PROJECTS[project]
    key = ENV["EC_API_KEY"]
    es = Loader(ENV["ELASTICSEARCH_URL"], key)
    for f in sorted((ROOT / "elastic" / project / "cases").glob("*.json")):
        spec = json.loads(f.read_text())
        tag = f"shadow-ai-case:{spec['key']}"
        if dry:
            print(f"  [dry] case {spec['key']}")
            continue
        st, found = call(base, key, "GET", f"/api/cases/_find?tags={tag}&owner=securitySolution")
        cases = (found or {}).get("cases", []) if st == 200 else []
        if cases:
            cid = cases[0]["id"]
            st, upd = call(base, key, "PATCH", "/api/cases", {"cases": [{"id": cid, "version": cases[0]["version"], "title": spec["title"], "description": spec["description"], "severity": spec["severity"], "tags": spec["tags"]}]})
        else:
            st, upd = call(base, key, "POST", "/api/cases", {"title": spec["title"], "description": spec["description"], "tags": spec["tags"], "severity": spec["severity"], "owner": "securitySolution",
                                                           "connector": {"id": "none", "name": "none", "type": ".none", "fields": None}, "settings": {"syncAlerts": False}})
            cid = (upd or {}).get("id")
        unchanged = st == 406 and "identical" in str(upd)            # Kibana's way of saying an update is a no-op
        report("case", spec["key"] + (" (unchanged)" if unchanged else ""), 200 if unchanged else st, upd)
        if not cid:
            continue
        have = set()
        st, att = call(base, key, "GET", f"/api/cases/{cid}/alerts")
        if st == 200:
            have = {a["id"] for a in att}
        rs, res = es._req("POST", "/.alerts-security.alerts-*/_search", {"size": 200, "_source": ["kibana.alert.rule.name", "kibana.alert.rule.uuid"],
                                                                         "query": {"terms": {"kibana.alert.rule.rule_id": spec["alert_rules"]}}})
        hits = [h for h in (res or {}).get("hits", {}).get("hits", []) if h["_id"] not in have]
        if hits:
            body = {"type": "alert", "owner": "securitySolution", "alertId": [h["_id"] for h in hits], "index": [h["_index"] for h in hits],
                    "rule": {"id": hits[0]["_source"].get("kibana.alert.rule.uuid", ""), "name": hits[0]["_source"].get("kibana.alert.rule.name", "")}}
            st, r = call(base, key, "POST", f"/api/cases/{cid}/comments", body)
            report("case-alerts", f"{spec['key']} (+{len(hits)})", st, r)
        else:
            print(f"  [OK] case-alerts {spec['key']}: nothing new to attach ({len(have)} already attached)")


def _purge(L, index, query, label):
    """Delete matching alert documents and VERIFY none remain. A running rule updates its alerts, which causes version conflicts that
    `conflicts=proceed` silently skips, so loop until the count is zero."""
    import time
    left = None
    for attempt in range(1, 11):
        L._req("POST", f"/{index}/_delete_by_query?refresh=true&conflicts=proceed", {"query": query})
        st, r = L._req("POST", f"/{index}/_count", {"query": query})
        left = (r or {}).get("count") if st == 200 else None
        if left == 0:
            print(f"  [OK] {label}: all matching alerts deleted (attempt {attempt})")
            return True
        time.sleep(3)
    print(f"  [FAIL] {label}: {left} alert documents still present after 10 attempts")
    FAILS.append(f"purge {label}")
    return False


def reset_alerts(dry, include_observability=True):
    """After a data reload the old alerts and cases describe documents that no longer exist. Delete them; the rules re-alert on the fresh data at their next run (<= 5 min),
    then cases are re-created and the current alerts attached. The Security detection rules are deleted first (and redeployed by the normal deploy step) so no rule is
    updating alerts while they are purged."""
    key = ENV["EC_API_KEY"]
    base = PROJECTS["security"][0]
    es_s, es_o = Loader(ENV["ELASTICSEARCH_URL"], key), Loader(ENV["OBS_ELASTICSEARCH_URL"], key)
    if dry:
        print("  [dry] delete Shadow AI cases, detection rules and alerts")
        return
    st, found = call(base, key, "GET", "/api/cases/_find?tags=shadow-ai&owner=securitySolution&perPage=100")
    ids = [c["id"] for c in (found or {}).get("cases", [])] if st == 200 else []
    if ids:
        st, _ = call(base, key, "DELETE", "/api/cases?ids=" + json.dumps(ids).replace(" ", ""))
        print(f"  [{'OK' if st in (200, 204) else 'FAIL'}] deleted {len(ids)} cases -> HTTP {st}")
    gone = 0
    for f in sorted((ROOT / "elastic" / "security" / "rules").glob("*.json")):
        st, _ = call(base, key, "DELETE", f"/api/detection_engine/rules?rule_id={json.loads(f.read_text())['rule_id']}")
        gone += st in (200, 204)
    print(f"  [OK] deleted {gone} detection rules (redeployed next)")
    _purge(es_s, ".alerts-security.alerts-*", {"prefix": {"kibana.alert.rule.name": "Shadow AI"}}, "security alerts")
    if include_observability:       # a Security-only reset must not purge Observability alerts: those rules are not redeployed, so they would stay silent until their next schedule
        _purge(es_o, ".alerts-stack.alerts-*,.alerts-observability.*.alerts-*", {"prefix": {"kibana.alert.rule.name": "AI "}}, "observability alerts")


def wait_for_alerts(expected_rules=None, timeout=900):
    """Block until every Shadow AI detection rule has raised its first alerts (rules run every 5 minutes), so cases can attach them."""
    import time
    expected_rules = expected_rules or len(list((ROOT / "elastic" / "security" / "rules").glob("*.json")))
    es = Loader(ENV["ELASTICSEARCH_URL"], ENV["EC_API_KEY"])
    t0 = time.time()
    while time.time() - t0 < timeout:
        st, r = es._req("POST", "/_query", {"query": 'FROM .alerts-security.alerts-* | WHERE kibana.alert.rule.name LIKE "Shadow AI*" | STATS rules = COUNT_DISTINCT(kibana.alert.rule.rule_id)'})
        if st == 200 and r["values"][0][0] >= expected_rules:
            print(f"  [OK] all {expected_rules} rules have alerted after {int(time.time() - t0)} s")
            return True
        time.sleep(20)
    print(f"  [WARN] only some rules alerted within {timeout} s; run `deploy.py --only security --cases-only` later")
    return False


def wait_for_obs_alerts(expected=5, timeout=600):
    """N-1: the five Observability query rules (token budget, cost budget, cost forecast, model drift, Claims Assistant slow or failing) also alert on the first run; the AI Risk Advisor's open-alerts answer needs them. Burn-rate rules cannot fire on replayed history."""
    import time
    es = Loader(ENV["OBS_ELASTICSEARCH_URL"], ENV["EC_API_KEY"])
    q = 'FROM .alerts-stack.alerts-*, .alerts-observability.*.alerts-* | WHERE kibana.alert.rule.name LIKE "AI budget*" OR kibana.alert.rule.name LIKE "AI model drift*" OR kibana.alert.rule.name LIKE "AI service*" | STATS rules = COUNT_DISTINCT(kibana.alert.rule.uuid)'
    t0 = time.time()
    while time.time() - t0 < timeout:
        st, r = es._req("POST", "/_query", {"query": q})
        if st == 200 and r["values"][0][0] >= expected:
            print(f"  [OK] all {expected} Observability rules have alerted after {int(time.time() - t0)} s")
            return True
        time.sleep(15)
    print(f"  [WARN] fewer than {expected} Observability rules alerted within {timeout} s")
    return False


def wait_for_slos(expected=9, timeout=600):
    """Block until every Shadow AI SLO has a REAL summary document (isTempDoc == false in .slo-observability.summary-v3.*). Right after a reset the summary index holds only
    temporary NO_DATA placeholders, and dashboards that read SLO state show an empty table. Prints progress; returns False (and records a failure) on timeout."""
    import time
    es = Loader(ENV["OBS_ELASTICSEARCH_URL"], ENV["EC_API_KEY"])
    q = 'FROM .slo-observability.summary-v3.* | WHERE slo.id LIKE "shadow-ai-slo-*" | STATS real = COUNT_DISTINCT(slo.id) WHERE isTempDoc == false, temp = COUNT_DISTINCT(slo.id) WHERE isTempDoc == true'
    t0, last = time.time(), None
    while time.time() - t0 < timeout:
        st, r = es._req("POST", "/_query", {"query": q})
        real, temp = (r["values"][0] if st == 200 and r.get("values") else (0, 0))
        if (real, temp) != last:
            print(f"  [..] SLO summaries: {real} of {expected} real, {temp} temporary placeholder(s)  (t+{int(time.time() - t0)} s)")
            last = (real, temp)
        if real >= expected:
            print(f"  [OK] all {expected} SLOs have real summary documents after {int(time.time() - t0)} s")
            return True
        time.sleep(15)
    print(f"  [FAIL] timed out after {timeout} s: only {last[0] if last else 0} of {expected} SLOs have real summary documents. Check the SLO transforms (GET _transform/slo-*/_stats) and re-run `deploy.py --reset-slos`.")
    FAILS.append("SLO summaries not ready")
    return False


def reset_slos(project, dry):
    """After a data reload the SLO transforms still hold the old SLI documents: reset recomputes them from the current source data."""
    for f in sorted((ROOT / "elastic" / project / "slos").glob("*.json")):
        sid = json.loads(f.read_text())["id"]
        if dry:
            print(f"  [dry] reset slo {sid}")
            continue
        st, r = with_fallback(project, "POST", f"/api/observability/slos/{sid}/_reset", None)
        report("slo-reset", sid, st, r)


def deploy_rules(project, dry):
    for f in sorted((ROOT / "elastic" / project / "rules").glob("*.json")):
        body = json.loads(f.read_text())
        rid = f.stem
        if dry:
            print(f"  [dry] rule {rid}")
            continue
        st, _ = with_fallback(project, "GET", f"/api/alerting/rule/{rid}", None)
        if st == 200:
            upd = {k: v for k, v in body.items() if k not in ("rule_type_id", "consumer")}
            st, r = with_fallback(project, "PUT", f"/api/alerting/rule/{rid}", upd)
        else:
            st, r = with_fallback(project, "POST", f"/api/alerting/rule/{rid}", body)
        report("rule", rid, st, r)


def search_key():
    """Agent Builder tools and the agent are Security-project objects: created under the least-privilege RULES_CLOUD_API_KEY, falling back to the org Cloud key if that lacks the privilege."""
    return ENV.get("RULES_CLOUD_API_KEY") or ENV["EC_API_KEY"]


def deploy_search(project, dry):
    base, _ = PROJECTS[project]
    keys = [search_key()] + ([ENV["EC_API_KEY"]] if search_key() != ENV["EC_API_KEY"] else [])

    def req(method, path, body=None):
        for k in keys:
            st, r = call(base, k, method, path, body)
            if st not in (401, 403):
                break
        return st, r
    for sub, api in (("tools", "/api/agent_builder/tools"), ("agents", "/api/agent_builder/agents")):
        d = ROOT / "elastic" / "search" / sub
        for f in sorted(d.glob("*.json")) if d.exists() else []:
            body = json.loads(f.read_text())
            if dry:
                print(f"  [dry] {sub[:-1]} {body['id']}")
                continue
            st, _ = req("GET", f"{api}/{body['id']}")
            if st == 200:
                upd = {k: v for k, v in body.items() if k != "id" and k != "type"}
                st, r = req("PUT", f"{api}/{body['id']}", upd)
            else:
                st, r = req("POST", api, body)
            report("search-" + sub[:-1], body["id"], st, r)

# Assets of earlier versions of the demo. A reload removes them from the projects so nothing stale remains next to the current story. Only these exact ids are ever deleted.
RETIRED = {
    "dashboards": {"observability": ["shadow-ai-usage-trends", "shadow-ai-budget", "shadow-ai-llm-observability", "shadow-ai-spend", "shadow-ai-audit", "shadow-ai-model-mix", "shadow-ai-assurance-service"],
                   "security": ["shadow-ai-exec-overview", "shadow-ai-ceo-overview", "shadow-ai-unapproved-tools", "shadow-ai-sensitive-data", "shadow-ai-model-jurisdiction", "shadow-ai-agent-mcp", "shadow-ai-assurance"]},
    "slos": ["shadow-ai-slo-assistant-grounded", "shadow-ai-slo-assistant-guardrail"],
    "rules": ["shadow-ai-rule-assistant-grounded", "shadow-ai-rule-assistant-guardrail", "shadow-ai-rule-assistant-grounded-esql"],
    "detection_rules": ["shadow-ai-knowledge-source-settings-changed", "shadow-ai-jailbreak-probing", "shadow-ai-jailbreak-not-filtered", "shadow-ai-guardrail-intervention-surge",
                        "shadow-ai-groundedness-score-drop", "shadow-ai-fairness-parity-drop", "shadow-ai-xlane-knowledge-change-then-assurance-drop"],
    "tools": ["shadow_ai_ai_act_evidence", "shadow_ai_knowledge_source_audit", "shadow_ai_assurance_guardrails", "shadow_ai_assurance_jailbreaks", "shadow_ai_assurance_evaluations",
              "shadow_ai_cost_by_project", "shadow_ai_customer_assistant_cost", "shadow_ai_telemetry_coverage"],
}


def prune(project, dry):
    """Delete the retired assets of this project. A missing asset (404) is fine."""
    def gone(kind, name, st):
        if st in (200, 204):
            print(f"  [OK] retired {kind} {name} removed")
        elif st not in (404,):
            print(f"  [WARN] retired {kind} {name}: HTTP {st}")
    for did in RETIRED["dashboards"].get(project, []):
        if dry:
            print(f"  [dry] remove retired dashboard {did}")
            continue
        st, _ = with_fallback(project, "DELETE", f"/api/dashboards/{did}", None)
        if st not in (200, 204, 404):
            st, _ = with_fallback(project, "DELETE", f"/api/saved_objects/dashboard/{did}", None)
        gone("dashboard", did, st)
    if project == "observability":
        for sid in RETIRED["slos"]:
            if not dry:
                gone("slo", sid, with_fallback(project, "DELETE", f"/api/observability/slos/{sid}", None)[0])
        for rid in RETIRED["rules"]:
            if not dry:
                gone("rule", rid, with_fallback(project, "DELETE", f"/api/alerting/rule/{rid}", None)[0])
    if project == "security":
        base, _ = PROJECTS[project]
        import os
        key = ENV[os.environ.get("RULES_KEY_ENV") or ENV.get("RULES_KEY_ENV") or "RULES_CLOUD_API_KEY"]
        for rid in RETIRED["detection_rules"]:
            if not dry:
                gone("detection rule", rid, call(base, key, "DELETE", f"/api/detection_engine/rules?rule_id={rid}")[0])
        keys = [search_key()] + ([ENV["EC_API_KEY"]] if search_key() != ENV["EC_API_KEY"] else [])
        for tid in RETIRED["tools"]:
            if dry:
                continue
            for k in keys:
                st, _ = call(base, k, "DELETE", f"/api/agent_builder/tools/{tid}")
                if st not in (401, 403):
                    break
            gone("advisor tool", tid, st)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", action="store_true")
    ap.add_argument("--workers", type=int, default=0, help="with --data: load this many sources concurrently (default: generator.run default, sequential)")
    ap.add_argument("--reset-slos", action="store_true", help="recompute SLOs from current data (implied by --data)")
    ap.add_argument("--reset-alerts", action="store_true", help="delete Shadow AI alerts and cases (use after a data reload)")
    ap.add_argument("--cases-only", action="store_true", help="only (re)create cases and attach the current alerts")
    ap.add_argument("--only", choices=list(PROJECTS))
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    if a.data and not a.dry_run:
        subprocess.run([sys.executable, "-m", "generator.run", "--load", *(["--workers", str(a.workers)] if a.workers else [])], cwd=ROOT, check=True)
    if a.cases_only:
        print("\n== security (cases only)")
        deploy_cases("security", a.dry_run)
        print("\nRESULT:", f"FAIL {FAILS}" if FAILS else "cases deployed")
        sys.exit(1 if FAILS else 0)
    if a.reset_alerts or a.data:
        print("\n== reset alerts and cases")
        reset_alerts(a.dry_run, include_observability=a.only != "security")
    for project in ([a.only] if a.only else ["observability", "security"]):
        print(f"\n== {project}")
        deploy_dashboards(project, a.dry_run)
        if (ROOT / "elastic" / project / "slos").exists():
            deploy_slos(project, a.dry_run)
            if a.data or a.reset_slos:
                reset_slos(project, a.dry_run)
        if (ROOT / "elastic" / project / "rules").exists():
            (deploy_detection_rules if project == "security" else deploy_rules)(project, a.dry_run)
        if (ROOT / "elastic" / project / "cases").exists():
            deploy_cases(project, a.dry_run)
        if project == "security" and (ROOT / "elastic" / "search").exists():
            deploy_search(project, a.dry_run)
        prune(project, a.dry_run)
    if (a.data or a.reset_slos) and not a.dry_run and not a.only == "security":
        print("\n== waiting for the SLO summaries")
        wait_for_slos()
    if a.data and not a.dry_run:
        print("\n== waiting for the detection rules to alert, then creating cases")
        wait_for_alerts()
        if a.only != "security":
            wait_for_obs_alerts()
        deploy_cases("security", False)
    print("\nRESULT:", f"FAIL {FAILS}" if FAILS else "all assets deployed")
    sys.exit(1 if FAILS else 0)
