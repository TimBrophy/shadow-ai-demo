#!/usr/bin/env python3
"""Re-runnable live probe of both Serverless projects.

Prints only HTTP status codes, counts, versions and names. Never prints secrets.
Reads credentials from .env in the repo root (gitignored):
  EC_API_KEY                         Cloud API key (cross-project, rules)
  KIBANA_URL / ELASTICSEARCH_URL     Security project (origin)
  OBS_KIBANA_URL / OBS_ELASTICSEARCH_URL   Observability project
  ES_API_KEY / OBS_ES_API_KEY        scoped per-project Elasticsearch keys (optional)

Usage:
  python3 scripts/probe_projects.py            # read-only
  python3 scripts/probe_projects.py --cps-test # also writes then deletes one test doc in the Observability project
Exit code is non-zero if any required check fails.
"""
import argparse
import collections
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from generator import home  # noqa: E402
FAILS = []


def load_env():
    return home.read_env()                      # .env lives in SHADOW_AI_HOME


def call(method, url, key, body=None):
    headers = {"Authorization": f"ApiKey {key}", "kbn-xsrf": "true", "Content-Type": "application/json"}
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, None
    except Exception as e:  # network error
        return 0, {"error": str(e)[:120]}


def check(name, ok, detail=""):
    print(f"  [{'OK' if ok else 'FAIL'}] {name} {detail}")
    if not ok:
        FAILS.append(name)


def probe_kibana(label, kb, key, expect):
    """expect: dict path -> expected status, e.g. {'api/observability/slos?perPage=1': 200}"""
    print(f"\n== {label} Kibana")
    st, d = call("GET", f"{kb}/api/status", key)
    check("status", st == 200, f"http {st} version {(d or {}).get('version', {}).get('number')}")
    for path, want in expect.items():
        st, _ = call("GET", f"{kb}/{path}", key)
        check(path, st == want, f"http {st} (expected {want})")
    st, rt = call("GET", f"{kb}/api/alerting/rule_types", key)
    if st == 200:
        by = collections.defaultdict(list)
        for t in rt:
            by[t["producer"]].append(t["id"])
        for p, ids in sorted(by.items()):
            print(f"    rule types [{p}] {len(ids)}: {', '.join(ids[:8])}{' ...' if len(ids) > 8 else ''}")
    return {t["id"] for t in rt} if st == 200 else set()


def installed_packages(kb, key):
    st, d = call("GET", f"{kb}/api/fleet/epm/packages/installed?perPage=100", key)
    items = (d or {}).get("items", []) if st == 200 else []
    pk = {i["name"]: i.get("version") or i.get("installationInfo", {}).get("version") for i in items}
    print(f"    installed packages ({len(pk)}): " + ", ".join(f"{n} {v}" for n, v in sorted(pk.items())))
    return pk


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cps-test", action="store_true")
    args = ap.parse_args()
    env = load_env()
    need = ["EC_API_KEY", "KIBANA_URL", "ELASTICSEARCH_URL", "OBS_KIBANA_URL", "OBS_ELASTICSEARCH_URL"]
    missing = [k for k in need if not env.get(k)]
    if missing:
        sys.exit(f"missing in .env: {', '.join(missing)}")
    ec = env["EC_API_KEY"]
    print("Credentials present (names only):", ", ".join(k for k in need + ["ES_API_KEY", "OBS_ES_API_KEY"] if env.get(k)))

    # Security project (origin): detection engine yes, SLO/APM no
    sec_rules = probe_kibana("Security (origin)", env["KIBANA_URL"], ec, {
        "api/detection_engine/rules/prepackaged/_status": 200,
        "api/cases/configure": 200,
        "api/agent_builder/agents": 200,
        "api/agent_builder/tools": 200,
        "api/observability/slos?perPage=1": 404,
    })
    check("security has siem.esqlRule", "siem.esqlRule" in sec_rules)
    check("security has NO slo burn-rate rule", "slo.rules.burnRate" not in sec_rules)
    print("  Security installed packages:")
    installed_packages(env["KIBANA_URL"], ec)

    # Observability project: SLO/APM yes, detection engine no
    obs_rules = probe_kibana("Observability", env["OBS_KIBANA_URL"], ec, {
        "api/observability/slos?perPage=1": 200,
        "api/synthetics/monitors": 200,
        "api/cases/configure": 200,
        "api/agent_builder/agents": 200,
        "api/agent_builder/tools": 200,
        "api/detection_engine/rules/prepackaged/_status": 404,
    })
    check("observability has slo.rules.burnRate", "slo.rules.burnRate" in obs_rules)
    check("observability has custom_threshold", "observability.rules.custom_threshold" in obs_rules)
    check("observability has NO siem rules", not any(r.startswith("siem.") for r in obs_rules))

    # ES versions
    for label, es, key in (("Security", env["ELASTICSEARCH_URL"], ec), ("Observability", env["OBS_ELASTICSEARCH_URL"], ec)):
        st, d = call("GET", f"{es}/", key)
        check(f"{label} ES version", st == 200, f"http {st} {(d or {}).get('version', {}).get('number')} {(d or {}).get('version', {}).get('build_flavor')}")

    # Link state (Cloud API) needs project ids; derive via metadata is not possible without ids, so check CPS functionally.
    # F6 residue checks
    print("\n== Test residue (F6)")
    st, d = call("GET", f"{env['OBS_ELASTICSEARCH_URL']}/_data_stream/logs-cpstest-default", ec)
    check("logs-cpstest-default absent in Observability", st == 404, f"http {st}")
    st, d = call("POST", f"{env['KIBANA_URL']}/api/detection_engine/signals/search", ec,
                 {"size": 0, "query": {"term": {"kibana.alert.rule.uuid": "59685474-5c89-4c06-8027-e567c2ac1890"}}})
    n = ((d or {}).get("hits", {}).get("total", {}) or {}).get("value") if st == 200 else None
    print(f"  residual cps-test alert docs: {n} (http {st}); expected 0 once cleaned up")

    if args.cps_test:
        print("\n== Cross-project query test (Cloud API key)")
        obs_es, sec_es = env["OBS_ELASTICSEARCH_URL"], env["ELASTICSEARCH_URL"]
        marker = "probe-cps-test"
        st, _ = call("POST", f"{obs_es}/logs-probecps-default/_doc?refresh=true", ec,
                     {"@timestamp": "2026-10-15T13:00:00Z", "message": marker,
                      "data_stream": {"type": "logs", "dataset": "probecps", "namespace": "default"}})
        check("write test doc in Observability", st in (200, 201), f"http {st}")
        try:
            import time
            time.sleep(3)
            st, d = call("POST", f"{sec_es}/_query", ec,
                         {"query": 'SET project_routing="_alias:*"; FROM logs-probecps-default | STATS n=COUNT(*)'})
            val = (d or {}).get("values", [[None]])[0][0] if st == 200 else None
            check("Security origin sees Observability doc over CPS", st == 200 and val == 1, f"http {st} n={val}")
        finally:
            st, _ = call("DELETE", f"{obs_es}/_data_stream/logs-probecps-default", ec)
            check("test data stream deleted", st in (200, 404), f"http {st}")

    print("\nRESULT:", "FAIL " + ", ".join(FAILS) if FAILS else "all required checks passed")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
