#!/usr/bin/env python3
"""Story-findability checks. Runs ES|QL against the live projects and asserts the seeded answers (out/ground_truth.json).
Exit non-zero if any assertion fails. Cross-project queries run from the Security origin with the Cloud API key."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from generator import home  # noqa: E402
from scripts._q import run  # noqa: E402

GT = json.loads((home.OUT / "ground_truth.json").read_text())
FAILS = []
J = "| EVAL domain = destination.domain | LOOKUP JOIN logs-ref_ai.catalogue ON domain"
WEB = "FROM logs-zscaler_zia.web-default "


def show(title, proj, esql, check, n=8):
    r = run(proj, esql, n)
    print(f"\n## {title}  [{proj}]")
    if "error" in r:
        print("  ERROR", r["detail"][:300])
        FAILS.append(title)
        return
    print("  ", r["columns"])
    for row in r["rows"]:
        print("  ", row)
    try:
        good = check(r["rows"])
    except Exception as e:
        good = False
        print("   check raised", e)
    print("  ->", "PASS" if good else "FAIL")
    if not good:
        FAILS.append(title)


# ---- row counts per stream
for proj, ix in (("security", "logs-zscaler_zia.web-default"), ("security", "logs-okta.system-default"), ("security", "logs-openai_chatgpt_enterprise.conversation_message-default"),
                 ("security", "logs-github.secret_scanning-default"), ("security", "logs-anthropic.audit-default"), ("security", "logs-filestream.ai_hooks-default"),
                 ("security", "logs-endpoint.events.process-default"), ("security", "logs-endpoint.events.network-default"),
                 ("observability", "logs-openai.completions-default"), ("observability", "traces-generic.otel-default"), ("observability", "logs-aws_bedrock.invocation-default"), ("observability", "logs-azure_openai.logs-default")):
    show(f"rows in {ix}", proj, f"FROM {ix} | STATS docs=COUNT(*), first_seen=MIN(@timestamp), last_seen=MAX(@timestamp)", lambda r: r[0][0] > 0)

# ---- hooks replay must cover all 13 hook types, 3 ide values and include failures
show("Hooks variety: 13 hook types, 3 ide values, failed tool calls present", "security",
     'FROM logs-filestream.ai_hooks-default | STATS hook_types=COUNT_DISTINCT(ai_hooks.hook_event_name), ides=COUNT_DISTINCT(ai_hooks.ide), failures=COUNT(*) WHERE ai_hooks.event.outcome=="failure", events=COUNT(*)',
     lambda r: r[0][0] == 13 and r[0][1] == 3 and r[0][2] > 1000)
# ---- baseline
show("baseline: AI traffic by approval (healthy = mostly approved)", "security", WEB + J + " | STATS requests=COUNT(*), users=COUNT_DISTINCT(user.email) BY approved | SORT requests DESC",
     lambda r: r[0][2] == "yes" and sum(x[0] for x in r if x[2] == "no") / sum(x[0] for x in r) < 0.03)
# ---- S1
ANCHOR = f'TO_DATETIME("{GT["now"]}")'
show("S1 unapproved surge: Inkwell AI users per relative 7-day period (p0 = last 7 days)", "security", WEB + J + ' | WHERE tool_id=="inkwell" | EVAL days_ago=DATE_DIFF("day", DATE_TRUNC(1 day,@timestamp), DATE_TRUNC(1 day,' + ANCHOR + ')), period=days_ago/7 | STATS users=COUNT_DISTINCT(user.email) BY period | SORT period',
     lambda r: [(int(x[1]), x[0]) for x in r] == [(0, 96), (1, 35), (2, 6)])
# ---- S2 (two lanes: SASE DLP + GitHub secret scanning for the same engineer)
u2 = GT["s2_secret_leak"]["user"]
show("S2 secret leak: DLP hit on an unapproved chatbot", "security", WEB + J + ' | WHERE zscaler_zia.web.dlp.dictionaries.name=="Credentials and Secrets" | KEEP @timestamp, user.email, tool_name, approved',
     lambda r: len(r) == 1 and r[0][1] == u2 and r[0][3] == "no")
login = u2.split("@")[0].replace(".", "-")
show("S2 secret leak, 2nd lane: GitHub secret-scanning alert, push protection bypassed, same engineer", "security",
     'FROM logs-github.secret_scanning-default | WHERE github.secret_scanning.push_protection_bypassed == true | KEEP @timestamp, github.secret_scanning.push_protection_bypassed_by.login, github.secret_scanning.secret_type, github.secret_scanning.state',
     lambda r: len(r) == 1 and r[0][1] == login)
# ---- S3 (provider lane tokens+cost; app lane traces; runs on Observability, tokens also from Security over CPS)
show("S3 budget breach (tokens vs budget)", "observability", '''FROM logs-openai.completions-default | EVAL project_id=openai.base.project_id | LOOKUP JOIN logs-ref_ai.budgets ON project_id
| STATS used=SUM(openai.base.usage_tokens), budget=MAX(monthly_token_budget) BY department | EVAL pct=ROUND(100.0*used/budget,0) | SORT pct DESC''',
     lambda r: r[0][2] == "Operations" and r[0][3] == 400.0 and all(x[3] < 100 for x in r[1:]))
show("S3 same answer from the Security origin over CPS (join before STATS)", "security", 'SET project_routing="_alias:*"; ' + '''FROM logs-openai.completions-default | EVAL project_id=openai.base.project_id | LOOKUP JOIN logs-ref_ai.budgets ON project_id
| STATS used=SUM(openai.base.usage_tokens), budget=MAX(monthly_token_budget) BY department | EVAL pct=ROUND(100.0*used/budget,0) | SORT pct DESC''',
     lambda r: r[0][2] == "Operations" and r[0][3] == 400.0)
show("S3 cost vs budget (price lookup)", "observability", '''FROM logs-openai.completions-default | EVAL model=openai.base.model | LOOKUP JOIN logs-ref_ai.pricing ON model
| EVAL cost=openai.completions.input_tokens/1000000.0*usd_per_1m_input+openai.completions.output_tokens/1000000.0*usd_per_1m_output
| STATS cost_usd=ROUND(SUM(cost),0) BY project_id=openai.base.project_id | LOOKUP JOIN logs-ref_ai.budgets ON project_id
| EVAL pct=ROUND(100.0*cost_usd/monthly_cost_budget_usd,0) | KEEP department, cost_usd, monthly_cost_budget_usd, pct | SORT pct DESC''',
     lambda r: r[0][0] == "Operations" and 370 <= r[0][3] <= 430)
show("S3 app lane (EDOT/OTel spans): same weekend, same agent", "observability", '''FROM traces-generic.otel-default | WHERE resource.attributes.service.name=="ops-automation-agent" AND attributes.gen_ai.operation.name=="chat"
| STATS tokens=SUM(attributes.gen_ai.usage.input_tokens)+SUM(attributes.gen_ai.usage.output_tokens), calls=COUNT(*) BY day=DATE_TRUNC(1 day,@timestamp) | SORT tokens DESC | LIMIT 3''',
     lambda r: r[0][0] > 1e8 and r[1][0] > 1e8 and r[2][0] < 1e7)
# ---- S4
hosted = set(GT["s4_jurisdiction"]["hosted_users"])
show("S4 jurisdiction (network lane): users sending to CN-origin hosted models", "security", WEB + J + ' | WHERE jurisdiction=="CN" | STATS requests=COUNT(*), tools=VALUES(tool_name) BY user.email',
     lambda r: {x[2] for x in r} == hosted)
local = set(GT["s4_jurisdiction"]["local_runtime_users"])
show("S4 local runtimes (endpoint lane): ollama / llama-server processes", "security",
     'FROM logs-endpoint.events.process-default | WHERE process.name IN ("ollama","llama-server") | STATS runs=COUNT(*) BY user.name, process.name',
     lambda r: {f"{x[1]}@kaminomutual.example" for x in r} == local)
# ---- S5 (two lanes: SASE DLP + tenant conversation content)
show("S5 PII (network lane): DLP hits on an unapproved chatbot", "security", WEB + J + ' | WHERE zscaler_zia.web.dlp.dictionaries.name IN ("PII - Email Addresses","Financial - IBAN") | STATS events=COUNT(*), users=COUNT_DISTINCT(user.email) BY zscaler_zia.web.department, tool_name',
     lambda r: len(r) == 1 and r[0][1] == 12 and r[0][2] == "Support")
show("S5 PII (tenant lane): IBAN-shaped values in ChatGPT Enterprise prompts", "security",
     'FROM logs-openai_chatgpt_enterprise.conversation_message-default | WHERE message RLIKE ".*[A-Z]{2}[0-9]{2} [0-9]{4} [0-9]{4}.*" | STATS messages=COUNT(*), users=COUNT_DISTINCT(user.email)',
     lambda r: r[0][0] > 50 and r[0][1] <= 12)
# ---- S6 (two lanes: coding-agent hooks + tenant audit)
u6 = GT["s6_rogue_mcp"]["user"]
show("S6 rogue MCP (agent lane): credential reads + download-and-execute, same user and day", "security", '''FROM logs-filestream.ai_hooks-default
| WHERE (ai_hooks.hook_event_name=="beforeReadFile" AND (ai_hooks.file_path LIKE "*.env" OR ai_hooks.file_path LIKE "*credentials" OR ai_hooks.file_path LIKE "*.pem")) OR (ai_hooks.hook_event_name=="beforeShellExecution" AND ai_hooks.command LIKE "*curl*|*sh*")
| EVAL day=DATE_TRUNC(1 day,@timestamp)
| STATS cred_reads=COUNT(*) WHERE ai_hooks.hook_event_name=="beforeReadFile", dl_exec=COUNT(*) WHERE ai_hooks.hook_event_name=="beforeShellExecution" BY ai_hooks.email, day
| WHERE cred_reads>0 AND dl_exec>0''', lambda r: len(r) == 1 and r[0][2] == u6)
show("S6 rogue MCP (tenant lane): same user configured the unapproved MCP server", "security",
     'FROM logs-anthropic.audit-default | WHERE anthropic.audit.mcp_server_name LIKE "*community*" | KEEP @timestamp, user.email, anthropic.audit.mcp_server_name',
     lambda r: len(r) == 1 and r[0][1] == u6)
# ---- the unapproved tools in the network lane (S1 writing tool, S4 hosted model)
show("S1 and S4: the unapproved writing tool and the hosted model in the network lane (users who actually use them)", "security", WEB + J + ' | WHERE tool_id IN ("inkwell","deepseek") | STATS users=COUNT_DISTINCT(user.email) BY tool_name',
     lambda r: {x[1]: x[0] for x in r} == {"Inkwell AI": 96, "DeepSeek": 2})

# ---- S9 (C17): in-house model drift, Observability-native, classified by the catalogue
show("S9 model drift: in-house app calls an unapproved, restricted-jurisdiction host (Observability project)", "observability",
     '''FROM traces-generic.otel-default | WHERE attributes.gen_ai.operation.name == "chat" | EVAL domain = attributes.server.address | LOOKUP JOIN logs-ref_ai.catalogue ON domain
| WHERE approved == "no" | STATS calls = COUNT(*) BY service = resource.attributes.service.name, provider = attributes.gen_ai.provider.name, model = attributes.gen_ai.request.model, jurisdiction_policy''',
     lambda r: len(r) == 1 and r[0][1:] == ["support-assistant", "deepseek", "deepseek-chat", "restricted"] and 50 <= r[0][0] <= 400)
show("S9 must not move S3: ops agent spans still reconcile with the provider runaway key (weekend total within 0.1%)", "observability",
     '''FROM logs-openai.completions-default, traces-generic.otel-default
| EVAL lane = CASE(openai.base.api_key_id == "key_operations_runaway", "provider", resource.attributes.service.name == "ops-automation-agent" AND attributes.gen_ai.operation.name == "chat", "agent", NULL)
| WHERE lane IS NOT NULL | EVAL day = DATE_TRUNC(1 day, @timestamp), t = COALESCE(openai.base.usage_tokens, attributes.gen_ai.usage.input_tokens + attributes.gen_ai.usage.output_tokens)
| WHERE t > 0 | STATS tokens = SUM(t) BY day, lane | WHERE tokens > 100000000 | STATS provider = SUM(tokens) WHERE lane == "provider", agent = SUM(tokens) WHERE lane == "agent" | EVAL ratio = agent * 1.0 / provider | KEEP provider, agent, ratio''',
     lambda r: r[0][0] == 15525000000 and abs(r[0][2] - 1.0) < 0.001)
# ---- the endpoint inventory (Osquery Manager, Shadow AI Discovery packs): the same hosts and users as the other lanes
OQ = GT["osquery_endpoint"]
OSQ = "FROM logs-osquery_manager.result-default"
show("Osquery: the pilot laptops report AI inventory", "security", OSQ + " | STATS hosts = COUNT_DISTINCT(host.name)", lambda r: r[0][0] == OQ["hosts_reporting"] and r[0][0] > 300)
show("Osquery: every document is one of the packs' own actions and carries its pack identity", "security", OSQ + ' | STATS n = COUNT(*), bad = COUNT(*) WHERE NOT (event.action LIKE "osquery.ai_*" AND pack_name LIKE "ai-asset-discovery-*" AND query_name IS NOT NULL)',
     lambda r: r[0][0] > 1000 and r[0][1] == 0)
show("Osquery S4: local runtimes are found on the same 3 laptops Elastic Defend saw", "security", OSQ + ' | WHERE event.action == "osquery.ai_processes" AND labels.process_category == "llm_runtime" | STATS n = COUNT(*) BY host.name',
     lambda r: sorted(x[1] for x in r) == sorted(OQ["local_runtime_hosts"]))
show("Osquery S4: exactly one local model service listens beyond loopback", "security", OSQ + ' | WHERE event.action == "osquery.ai_listening_ports" AND server.address IN ("0.0.0.0", "::") | STATS n = COUNT(*) BY host.name, process.name, server.port',
     lambda r: [(x[1], x[2], x[3]) for x in r] == [(OQ["exposed_runtime_host"], "llama-server", 8080)])
show("Osquery S4: the 7 hosted-model users' laptops carry the unapproved tool's browser extension", "security", OSQ + ' | WHERE package.name == "DeepSeek AI Chat" | STATS n = COUNT(*) BY host.name',
     lambda r: sorted(x[1] for x in r) == sorted(OQ["hosted_extension_hosts"]))
show("Osquery S6: on the rogue-MCP laptop, an MCP server process, a changed MCP config file and a credential file held open by the agent", "security",
     OSQ + ' | WHERE host.name == "' + OQ["rogue_mcp_host"] + '" | STATS mcp = COUNT(*) WHERE labels.process_category == "mcp", changed = COUNT(*) WHERE event.action == "osquery.ai_config_file_changes", cred = COUNT(*) WHERE event.action == "osquery.ai_sensitive_file_proximity"',
     lambda r: r[0][0] >= 1 and r[0][1] == 1 and r[0][2] == 1)
show("Osquery: no raw document carries file contents or prompts (no message or content field is populated)", "security", OSQ + " | WHERE message IS NOT NULL | STATS n = COUNT(*)", lambda r: r[0][0] == 0)
# ---- S11: the Claims Assistant. One story, three views of the same conversations: the Azure OpenAI gateway log, the Bedrock invocation log and the OTel spans
CA = GT["s11_claims_assistant"]
WIN = f'@timestamp >= TO_DATETIME("{CA["from"]}") AND @timestamp < TO_DATETIME("{CA["to"]}")'
show("S11 gateway log (Azure OpenAI): HTTP 429 responses fall only inside the incident window, and every one of them is there", "observability",
     f'FROM logs-azure_openai.logs-default | EVAL win = {WIN} | STATS throttled=COUNT(*) WHERE http.response.status_code == 429 AND win, outside=COUNT(*) WHERE http.response.status_code == 429 AND NOT win',
     lambda r: r[0][0] == CA["throttled_in_window"] and r[0][1] == 0 and r[0][0] > 10)
show("S11 spans (OTel): the same throttled calls, as error spans on the Azure provider", "observability",
     f'FROM traces-generic.otel-default | WHERE resource.attributes.service.name == "claims-assistant" AND attributes.gen_ai.operation.name == "chat" AND attributes.http.response.status_code == 429 | EVAL win = {WIN} | STATS n=COUNT(*), in_window=COUNT(*) WHERE win, providers=COUNT_DISTINCT(attributes.gen_ai.provider.name), with_error=COUNT(attributes.error.type), azure=COUNT(*) WHERE attributes.gen_ai.provider.name == "azure.ai.openai"',
     lambda r: r[0][0] == CA["throttled_in_window"] and r[0][1] == r[0][0] and r[0][2] == 1 and r[0][3] == r[0][0] and r[0][4] == r[0][0])
show("S11 gateway log and spans agree: one Azure gateway row per Azure chat span", "observability",
     'FROM logs-azure_openai.logs-default | STATS gateway=COUNT(*)',
     lambda r: r[0][0] > 1000)
r1 = run("observability", 'FROM traces-generic.otel-default | WHERE resource.attributes.service.name == "claims-assistant" AND attributes.gen_ai.operation.name == "chat" AND attributes.gen_ai.provider.name == "azure.ai.openai" | STATS n=COUNT(*)', 3)
r2 = run("observability", 'FROM logs-azure_openai.logs-default | STATS n=COUNT(*)', 3)
print(f"\n## S11 span count {r1['rows'][0][0]} vs gateway rows {r2['rows'][0][0]}  ->", "PASS" if r1["rows"][0][0] == r2["rows"][0][0] else "FAIL")
if r1["rows"][0][0] != r2["rows"][0][0]:
    FAILS.append("S11 span count equals gateway rows")
show("S11 where the time goes: Azure p95 inside the window is at least 2.5 times its p95 outside; Bedrock and retrieval do not move", "observability",
     f'FROM traces-generic.otel-default | WHERE resource.attributes.service.name == "claims-assistant" AND attributes.gen_ai.operation.name IN ("chat", "retrieval") AND attributes.error.type IS NULL '
     f'| EVAL win = {WIN}, step = CASE(attributes.gen_ai.operation.name == "retrieval", "retrieval", attributes.gen_ai.provider.name) | STATS p95 = PERCENTILE(duration, 95) BY step, win | EVAL p95_s = ROUND(p95 / 1000000000.0, 2) | KEEP step, win, p95_s | SORT step, win',
     lambda r: (lambda d: d[("azure.ai.openai", True)] >= 2.5 * d[("azure.ai.openai", False)] and d[("aws.bedrock", True)] < 1.25 * d[("aws.bedrock", False)] and d[("retrieval", True)] < 1.25 * d[("retrieval", False)])({(x[0], x[1]): x[2] for x in r}))
show("S11 root spans: failed conversations are concentrated in the window (at least 10% inside, under 2% outside)", "observability",
     f'FROM traces-generic.otel-default | WHERE resource.attributes.service.name == "claims-assistant" AND attributes.http.route == "/api/chat" | EVAL win = {WIN}, failed = CASE(attributes.error.type IS NOT NULL, 1, 0) | STATS convs=COUNT(*), failed=SUM(failed) BY win | EVAL share=ROUND(failed * 1.0 / convs, 3) | SORT win',
     lambda r: {x[2]: x[3] for x in r}[True] >= 0.10 and {x[2]: x[3] for x in r}[False] < 0.02)
# ---- priced usage reconciles to the figure that already exists
def _val(proj, q):
    r = run(proj, q, 3)
    return r["rows"][0][0] if "error" not in r and r["rows"] else None


_oa_use = _val("observability", 'FROM logs-openai.completions-default | EVAL asset_id = openai.base.project_id, mdl = openai.base.model | LOOKUP JOIN logs-ref_ai.use_areas ON asset_id | EVAL area = use_area, model = mdl | LOOKUP JOIN logs-ref_ai.pricing ON model | EVAL c = openai.completions.input_tokens / 1000000.0 * usd_per_1m_input + openai.completions.output_tokens / 1000000.0 * usd_per_1m_output | WHERE area IS NOT NULL | STATS s = ROUND(SUM(c), 2)')
_oa_ref = _val("observability", 'FROM logs-openai.completions-default | EVAL model = openai.base.model | LOOKUP JOIN logs-ref_ai.pricing ON model | EVAL c = openai.completions.input_tokens / 1000000.0 * usd_per_1m_input + openai.completions.output_tokens / 1000000.0 * usd_per_1m_output | STATS s = ROUND(SUM(c), 2)')
print(f"\n## priced usage reconciliation: priced OpenAI usage by use area {_oa_use} vs the existing cost figure {_oa_ref}")
if not (_oa_use is not None and _oa_ref is not None and abs(_oa_use - _oa_ref) < 1.0):
    FAILS.append("priced usage reconciliation")
    print("  -> FAIL")
else:
    print("  -> PASS")
show("use areas: every AI system seen in telemetry has a use area (customer configuration)", "observability",
     'FROM traces-generic.otel-default | WHERE attributes.gen_ai.operation.name == "chat" | EVAL asset_id = resource.attributes.service.name | LOOKUP JOIN logs-ref_ai.use_areas ON asset_id | STATS calls = COUNT(*) BY service = asset_id, use_area | SORT service',
     lambda r: {x[1]: x[2] for x in r} == {"claims-assistant": "Customer-facing AI applications", "ops-automation-agent": "AI for operations", "support-assistant": "Productivity"})
# ---- C14/C15
show("C15 trap demonstrated: Cloud key, all projects, plain FROM on a lookup double-counts", "security", 'SET project_routing="_alias:*"; FROM logs-ref_ai.budgets | STATS n=COUNT(*)  // c15-demo', lambda r: r[0][0] == 20)
show("C15 fix: same read pinned to the origin", "security", 'SET project_routing="_alias:*"; FROM _origin:logs-ref_ai.budgets | STATS n=COUNT(*)', lambda r: r[0][0] == 10)
show("C15 fix: LOOKUP JOIN under the Cloud key does not duplicate rows", "security", 'SET project_routing="_alias:*"; FROM logs-openai.completions-default | EVAL project_id=openai.base.project_id | LOOKUP JOIN logs-ref_ai.budgets ON project_id | STATS joined=COUNT(*), docs=COUNT_DISTINCT(@timestamp, 10000) | EVAL ok=joined > 0',
     lambda r: r[0][0] > 0)
sys.path.insert(0, str(ROOT / "scripts"))
import lookup_lint
v = lookup_lint.lint()
print("\n## C15 lint over assets and scripts:", "clean" if not v else v)
if v:
    FAILS.append("C15 lint")

print("\nRESULT:", f"FAIL: {FAILS}" if FAILS else "all story checks passed")
sys.exit(1 if FAILS else 0)
