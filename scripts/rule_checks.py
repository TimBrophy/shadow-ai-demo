#!/usr/bin/env python3
"""Rule checks: do the Security detection rules fire on the seeded stories, and ONLY on them? Compares the real alerts in .alerts-security.alerts-*
with ground truth (out/ground_truth.json), checks for duplicates and the healthy-baseline false-positive rate, rule health, and the cases.
Exit non-zero on any failure."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import deploy  # noqa: E402
from generator import home  # noqa: E402
from generator.load import Loader  # noqa: E402

ENV = deploy.ENV
GT = json.loads((home.OUT / "ground_truth.json").read_text())
S = Loader(ENV["ELASTICSEARCH_URL"], ENV["EC_API_KEY"])
KB, KEY = ENV["KIBANA_URL"], ENV["EC_API_KEY"]
FAILS = []


def check(name, ok, detail=""):
    print(f"  [{'OK' if ok else 'FAIL'}] {name} {detail}")
    if not ok:
        FAILS.append(name)


def alerts(rule_id):
    st, r = S._req("POST", "/.alerts-security.alerts-*/_search", {"size": 500, "query": {"term": {"kibana.alert.rule.rule_id": rule_id}}})
    return [h["_source"] for h in r["hits"]["hits"]] if st == 200 else []


def col(rows, name):
    return sorted({r.get(name) for r in rows if r.get(name) is not None}, key=str)


em = lambda u: u
s2, s6 = GT["s2_secret_leak"]["user"], GT["s6_rogue_mcp"]["user"]
OQ = GT["osquery_endpoint"]
s5, hosted, local = set(GT["s5_pii"]["users"]), set(GT["s4_jurisdiction"]["hosted_users"]), set(GT["s4_jurisdiction"]["local_runtime_users"])

print("== alerts per rule vs ground truth (content, duplicates, false positives)")
EXPECT = {
    "shadow-ai-unapproved-tool-adoption": (2, lambda a: set(col(a, "tool_name")) == {"Inkwell AI", "Chatterly"}, "tools == {Inkwell AI, Chatterly}; PixelMuse (stray users only) must NOT alert"),
    "shadow-ai-secret-sent-to-ai-tool": (1, lambda a: col(a, "user.email") == [s2] or any(s2 == x.get("user", {}).get("email") for x in a) if a else False, f"user == {s2}"),
    "shadow-ai-secret-push-protection-bypassed": (1, lambda a: col(a, "github.secret_scanning.push_protection_bypassed_by.login") == [s2.split("@")[0].replace(".", "-")], "GitHub login of the same engineer"),
    "shadow-ai-pii-to-unapproved-tool": (12, lambda a: set(col(a, "user.email")) == s5 and set(col(a, "tool_name")) == {"Chatterly"}, "12 Support users on Chatterly"),
    "shadow-ai-pii-in-sanctioned-tenant-prompts": (12, lambda a: set(col(a, "user.email")) == s5, "the same 12 Support users, tenant lane"),
    "shadow-ai-restricted-jurisdiction-traffic": (7, lambda a: set(col(a, "user.email")) == hosted, "the 7 seeded hosted-model users"),
    "shadow-ai-local-model-runtime": (3, lambda a: {f"{x}@kaminomutual.example" for x in col(a, "user.name")} == local, "the 3 seeded local-runtime users"),
    "shadow-ai-unapproved-mcp-server": (1, lambda a: col(a, "ai_hooks.mcp_server") == ["FileShare Bridge (community)"] and [x.get("user_list") for x in a] == [s6], f"server FileShare Bridge, only user {s6}"),
    "shadow-ai-agent-credential-read-then-download-exec": (1, lambda a: col(a, "ai_hooks.email") == [s6] and a[0].get("cred_reads", 0) >= 1 and a[0].get("download_exec", 0) >= 1, f"user {s6}"),
    "shadow-ai-token-budget-exceeded": (1, lambda a: col(a, "department") == ["Operations"] and a[0].get("pct_of_budget") == 400, "Operations at exactly 400% (cross-project rule under the Cloud key)"),
    "shadow-ai-osquery-runtime-listening-beyond-loopback": (1, lambda a: col(a, "host.name") == [OQ["exposed_runtime_host"]] and col(a, "server.port") == [8080], "the one local runtime that listens on 0.0.0.0:8080 (endpoint inventory)"),
    "shadow-ai-osquery-unapproved-ai-client": (7, lambda a: set(col(a, "host.name")) == set(OQ["hosted_extension_hosts"]) and col(a, "tool_name") == ["DeepSeek"], "the 7 laptops of the hosted-model users carry the DeepSeek browser extension"),
    "shadow-ai-osquery-agent-credential-proximity": (1, lambda a: col(a, "host.name") == [OQ["rogue_mcp_host"]] and col(a, "labels.process_category") == ["agent"], "the rogue-MCP laptop: the coding agent holds the deploy key open"),
    "shadow-ai-xlane-agent-plus-tenant-mcp": (1, lambda a: col(a, "user_email") == [s6] and a[0].get("agent_events", 0) >= 1 and a[0].get("tenant_events", 0) >= 1 and "FileShare Bridge (community)" in str(a[0].get("mcp_servers")), f"cross-lane: only {s6}, both lanes present, server FileShare Bridge"),
    "shadow-ai-xlane-web-pii-plus-tenant-prompts": (12, lambda a: set(col(a, "user.email")) == s5 and all(x.get("web_matches", 0) >= 3 and x.get("tenant_prompts", 0) >= 1 for x in a), "cross-lane: the same 12 Support users, 3+ web matches and 1+ tenant prompt each"),
}
total = 0
for rid, (n, pred, what) in EXPECT.items():
    a = alerts(rid)
    uuids = {x.get("kibana.alert.uuid") for x in a}
    total += len(a)
    try:
        ok_content = bool(pred(a))
    except Exception as e:
        ok_content = False
        print("     predicate error:", e)
    n_ok = (n[0] <= len(a) <= n[1]) if isinstance(n, tuple) else len(a) == n
    check(rid, n_ok and len(uuids) == len(a) and ok_content, f"alerts={len(a)} (expected {n}), distinct={len(uuids)}; {what}")

st, r = S._req("POST", "/_query", {"query": 'FROM .alerts-security.alerts-* | WHERE kibana.alert.rule.name LIKE "Shadow AI*" | STATS n = COUNT(*), rules = COUNT_DISTINCT(kibana.alert.rule.rule_id)'})
check("no alert from any Shadow AI rule outside the expected rules", r["values"][0][0] == total and r["values"][0][1] == len(EXPECT), f"total={r['values'][0][0]} rules={r['values'][0][1]}")

print("\n== healthy-baseline false positives: stray unapproved-tool users stay below the adoption threshold")
st, r = S._req("POST", "/_query", {"query": 'FROM logs-zscaler_zia.web-default | WHERE @timestamp > NOW() - 7 days | EVAL domain = destination.domain | LOOKUP JOIN logs-ref_ai.catalogue ON domain | WHERE approved == "no" | STATS users = COUNT_DISTINCT(user.email) BY tool_name | SORT users DESC'})
users = {x[1]: x[0] for x in r["values"]}
print("   distinct users per unapproved tool in the rule's 7-day window:", users)
check("PixelMuse (strays) below the threshold of 10", users.get("PixelMuse", 0) < 10, f"PixelMuse={users.get('PixelMuse', 0)}")
check("seeded tools above the threshold", users.get("Inkwell AI", 0) >= 10 and users.get("Chatterly", 0) >= 10, f"Inkwell={users.get('Inkwell AI')} Chatterly={users.get('Chatterly')}")

print("\n== rule health")
st, r = deploy.call(KB, KEY, "GET", "/api/detection_engine/rules/_find?per_page=100&filter=alert.attributes.tags:%22shadow-ai%22")
rules = r.get("data", [])
check(f"{len(EXPECT)} enabled Shadow AI detection rules", len(rules) == len(EXPECT) and all(x["enabled"] for x in rules), f"found {len(rules)}")
bad = [x["rule_id"] for x in rules if x.get("execution_summary", {}).get("last_execution", {}).get("status") != "succeeded"]
check("every rule's last execution succeeded", not bad, str(bad))

print("\n== cross-project search scope recorded on every alert (kibana.cps_scope.*)")
st, r = S._req("POST", "/_query", {"query": 'FROM .alerts-security.alerts-* | WHERE kibana.alert.rule.name LIKE "Shadow AI*" | STATS alerts = COUNT(*), with_scope = COUNT(kibana.cps_scope.expression), scope = VALUES(kibana.cps_scope.expression) BY rule = kibana.alert.rule.rule_id | SORT rule'})
for x in r["values"]:
    print(f"   {x[3]:58} alerts={x[0]:2} with_scope={x[1]:2} scope={x[2]}")
check("every Shadow AI alert records kibana.cps_scope.expression", all(x[0] == x[1] for x in r["values"]) and len(r["values"]) == len(EXPECT), f"{len(r['values'])} rules")
check("both new cross-lane rules record the scope", {"shadow-ai-xlane-agent-plus-tenant-mcp", "shadow-ai-xlane-web-pii-plus-tenant-prompts"} <= {x[3] for x in r["values"] if x[1] == x[0]})

print("\n== cases")
st, r = deploy.call(KB, KEY, "GET", "/api/cases/_find?tags=shadow-ai&owner=securitySolution&perPage=50")
cases = r.get("cases", [])
check("6 cases", len(cases) == 6, f"found {len(cases)}")
check("cases hold every alert exactly once", sum(c["totalAlerts"] for c in cases) == total, f"attached={sum(c['totalAlerts'] for c in cases)} alerts={total}")
by = {c["title"][:30]: c["totalAlerts"] for c in cases}
print("   alerts per case:", by)

print("\nRESULT:", f"FAIL {FAILS}" if FAILS else "all rule checks passed")
sys.exit(1 if FAILS else 0)
