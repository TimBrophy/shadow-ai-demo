#!/usr/bin/env python3
"""./demo guide-data: read-only queries against the live projects, written to $SHADOW_AI_HOME/out/guide-data.json for the presenter console (./demo guide).

Holds the figures the story quotes, record counts and first and last event per stream, the enrichment field families actually observed in each stream, and one real record per worked example
(the raw event the demo replays, the parsed record from the index, and the joined row from the customer-configuration lookups). No key and no secret is written: only the Kibana base URLs.
Every part is optional: a query that fails is listed under "problems" and the console shows a dash instead of a number. Nothing here changes anything in the projects."""
import itertools
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
from generator import home  # noqa: E402
from generator.load import Loader  # noqa: E402
from _q import run  # noqa: E402
from build_assets import PRICED  # noqa: E402

ENV = home.read_env()
SRC = json.loads((ROOT / "elastic" / "sources.json").read_text())
ENR = json.loads((ROOT / "guide" / "enrichment.json").read_text())
CPS = 'SET project_routing="_alias:*"; '
LOADERS = {"security": Loader(ENV["ELASTICSEARCH_URL"], ENV["ES_API_KEY"]), "observability": Loader(ENV["OBS_ELASTICSEARCH_URL"], ENV["OBS_ES_API_KEY"])}
PROBLEMS = []
FAMILIES = {"geo": r"\.geo\.", "as": r"\.as\.", "user_agent": r"^user_agent\.", "related": r"^related\.", "category": r"^event\.(category|type)$", "ecs": r"^ecs\.version$"}


def q(project, esql, n=50, cps=False):
    r = run(project, (CPS + esql) if cps else esql, n)
    if "error" in r:
        PROBLEMS.append(f"{esql[:70]}...: {r['detail'][:120]}")
        return None
    return r


def one(project, esql, cps=False):
    r = q(project, esql, 1, cps)
    return dict(zip(r["columns"], r["rows"][0])) if r and r["rows"] else None


def flat(d, p=""):
    for k, v in d.items():
        if isinstance(v, dict):
            yield from flat(v, p + k + ".")
        else:
            yield p + k, v


def pct(n, d):
    return None if not d else round(100.0 * n / d, 1)


def day(ts):
    return str(ts)[:10] if ts else None


def stream_pipelines(L, pat):
    """The default (integration) and final (Fleet) ingest pipelines of the newest backing index of the first data stream matching the pattern."""
    st, r = L._req("GET", f"/_data_stream/{pat}")
    if st != 200 or not r or not r.get("data_streams"):
        return {"default_pipeline": None, "final_pipeline": None}
    idx = r["data_streams"][0]["indices"][-1]["index_name"]
    st, s = L._req("GET", f"/{idx}/_settings?filter_path=*.settings.index.default_pipeline,*.settings.index.final_pipeline")
    cfg = (list(s.values())[0].get("settings", {}).get("index", {}) if st == 200 and s else {})
    return {"default_pipeline": cfg.get("default_pipeline"), "final_pipeline": cfg.get("final_pipeline")}


# ------------------------------------------------------------------ streams: counts, first and last, observed enrichment
def stream_info():
    out = {}
    for s in SRC["sources"]:
        L = LOADERS[s["project"]]
        for pat in s["data_streams"]:
            if pat.startswith("metrics-"):
                continue
            st, c = L._req("GET", f"/{pat}/_count")
            count = c.get("count") if st == 200 and c else None
            st2, a = L._req("POST", f"/{pat}/_search", {"size": 0, "aggs": {"lo": {"min": {"field": "@timestamp"}}, "hi": {"max": {"field": "@timestamp"}}}})
            lo = hi = None
            if st2 == 200 and a:
                lo, hi = a["aggregations"]["lo"].get("value_as_string"), a["aggregations"]["hi"].get("value_as_string")
            st3, sm = L._req("POST", f"/{pat}/_search", {"size": 40})
            keys = set()
            if st3 == 200 and sm:
                for h in sm["hits"]["hits"]:
                    keys |= {k for k, v in flat(h["_source"]) if v not in (None, "", [])}
            fam = sorted(f for f, rx in FAMILIES.items() if any(re.search(rx, k) for k in keys))
            pipes = stream_pipelines(L, pat)
            if count is None:
                PROBLEMS.append(f"count {pat}")
            out[pat] = {"source": s["id"], "project": s["project"], "count": count, "first": lo, "last": hi, "families": fam, "sampled_fields": len(keys), **pipes}
    return out


# ------------------------------------------------------------------ worked examples
def gt():
    p = home.OUT / "ground_truth.json"
    return json.loads(p.read_text()) if p.exists() else {}


def generator_context():
    from generator.company import build_users
    from generator.stories import Stories
    from generator.timeline import Clock
    g = gt()
    now = datetime.fromisoformat(g["now"]) if g.get("now") else None
    users = build_users(g.get("seed", 42))
    return Clock(now, 30), users, Stories(users, g.get("seed", 42)), g.get("seed", 42)


def trim(d, keep=18):
    items = list(d.items()) if isinstance(d, dict) else list(d)
    return {"fields": len(items), "shown": dict(items[:keep])}


def pick(doc, fields):
    f = dict(flat(doc))
    extra = [k for k in f if re.search(FAMILIES["geo"] + "|" + FAMILIES["as"], k) and not k.endswith(("location.lat", "location.lon"))][:6]
    return {k: f[k] for k in list(fields) + extra if k in f}


def hit(L, index, query):
    st, r = L._req("POST", f"/{index}/_search", {"size": 1, "sort": [{"@timestamp": "desc"}], "query": query})
    return r["hits"]["hits"][0]["_source"] if st == 200 and r and r["hits"]["hits"] else None


def ts_key(v):
    return str(v)[:19]


def example_web():
    L = LOADERS["security"]
    doc = hit(L, "logs-zscaler_zia.web-default", {"term": {"destination.domain": "app.inkwellai.io"}})
    parsed = pick(doc, ["@timestamp", "user.email", "destination.domain", "event.action", "zscaler_zia.web.department", "zscaler_zia.web.app.name", "event.category", "event.type", "ecs.version", "related.ip", "related.user"]) if doc else None
    raw = None
    if doc:
        clock, users, stories, seed = generator_context()
        from generator import zscaler_web
        want = ts_key(doc["@timestamp"]).replace("T", " ")
        for ts, r in itertools.islice(zscaler_web.generate(users, clock, stories, seed), 600000):      # the SAME record: same moment, same user
            if ts.strftime("%Y-%m-%d %H:%M:%S") == want and doc["user"]["email"].split("@")[0] in json.dumps(r):
                raw = r
                break
    joined = one("security", f'FROM logs-zscaler_zia.web-default | WHERE destination.domain == "app.inkwellai.io" AND user.email == "{doc["user"]["email"]}" | EVAL domain = destination.domain | LOOKUP JOIN logs-ref_ai.catalogue ON domain '
                             '| KEEP domain, tool_name, vendor, approved, jurisdiction, jurisdiction_policy, risk_tier | LIMIT 1') if doc else None
    return {"raw": trim(dict(flat(raw))) if raw else None, "parsed": parsed, "joins": [{"lookup": "logs-ref_ai.catalogue", "row": joined}] if joined else []}


def example_bedrock():
    L = LOADERS["observability"]
    doc = hit(L, "logs-aws_bedrock.invocation-default", {"match_all": {}})
    parsed = pick(doc, ["@timestamp", "aws_bedrock.invocation.request_id", "aws_bedrock.invocation.model_id", "gen_ai.request.model.id", "gen_ai.response.finish_reasons", "gen_ai.usage.prompt_tokens", "gen_ai.usage.completion_tokens",
                        "gen_ai.performance.response_time", "cloud.region", "event.category", "ecs.version"]) if doc else None
    raw = None
    if doc:
        clock, users, stories, seed = generator_context()
        from generator import assistant
        rid = doc["aws_bedrock"]["invocation"]["request_id"]
        for _, e in assistant.bedrock(users, clock, stories, seed):
            if e["requestId"] == rid:                                      # the SAME record, matched by its request id
                body = e["output"]["outputBodyJson"]
                raw = {"timestamp": e["timestamp"], "requestId": e["requestId"], "operation": e["operation"], "modelId": e["modelId"], "prompt": e["input"]["inputBodyJson"]["messages"][0]["content"][0]["guardContent"]["text"]["text"],
                       "stopReason": body["stopReason"], "usage": body["usage"], "latencyMs": body["metrics"]["latencyMs"]}
                break
    rid = doc and doc["aws_bedrock"]["invocation"]["request_id"]
    base = f'FROM logs-aws_bedrock.invocation-default | WHERE aws_bedrock.invocation.request_id == "{rid}" '
    price = one("observability", base + '| EVAL model = gen_ai.request.model.id | LOOKUP JOIN logs-ref_ai.pricing ON model | EVAL illustrative_cost_usd = ROUND(gen_ai.usage.prompt_tokens / 1000000.0 * usd_per_1m_input + gen_ai.usage.completion_tokens / 1000000.0 * usd_per_1m_output, 5) '
                                         '| KEEP model, usd_per_1m_input, usd_per_1m_output, illustrative_cost_usd | LIMIT 1') if rid else None
    area = one("observability", base + '| EVAL asset_id = "claims-assistant" | LOOKUP JOIN logs-ref_ai.use_areas ON asset_id | KEEP asset_id, use_area | LIMIT 1') if rid else None
    return {"raw": raw and {"fields": len(raw), "shown": raw}, "parsed": parsed,
            "joins": [j for j in ({"lookup": "logs-ref_ai.pricing", "row": price}, {"lookup": "logs-ref_ai.use_areas", "row": area}) if j["row"]]}


# ------------------------------------------------------------------ figures
def figures():
    F = {}
    areas = q("security", PRICED + " | STATS s = ROUND(SUM(cost), 0) BY use_area", 20, True)
    if areas:
        by = {r[1]: r[0] for r in areas["rows"]}
        F["priced_total"] = sum(v for v in by.values() if v is not None)
        F["priced_coding"] = by.get("Product development and coding")
        F["priced_operations"] = by.get("AI for operations")
    x = one("security", 'FROM logs-openai.completions-default | EVAL project_id = openai.base.project_id | LOOKUP JOIN logs-ref_ai.budgets ON project_id | STATS used = SUM(openai.base.usage_tokens), budget = MAX(monthly_token_budget) BY department '
                        '| WHERE used > budget | STATS n = COUNT(*)', True)
    F["over_budget_depts"] = x and x["n"]
    x = one("security", 'FROM logs-aws_bedrock.invocation-default, logs-azure_openai.logs-default | EVAL model = COALESCE(gen_ai.request.model.id, azure.open_ai.properties.backend_response_body.model), '
                        'tin = COALESCE(gen_ai.usage.prompt_tokens, azure.open_ai.properties.backend_response_body.usage.input_tokens), tout = COALESCE(gen_ai.usage.completion_tokens, azure.open_ai.properties.backend_response_body.usage.output_tokens) '
                        '| LOOKUP JOIN logs-ref_ai.pricing ON model | EVAL cost = tin / 1000000.0 * usd_per_1m_input + tout / 1000000.0 * usd_per_1m_output | STATS c = ROUND(SUM(cost), 2), per = ROUND(AVG(cost), 4)', True)
    F["ca_cost"] = x and x["c"]
    F["ca_cost_per_conv"] = x and x["per"]
    x = one("security", 'FROM .alerts-security.alerts-* | WHERE kibana.alert.rule.name LIKE "Shadow AI*" | STATS n = COUNT(*)')
    F["alerts"] = x and x["n"]
    import deploy
    KB, KEY = ENV["KIBANA_URL"], ENV["EC_API_KEY"]
    st, r = deploy.call(KB, KEY, "GET", "/api/detection_engine/rules/_find?per_page=1&filter=alert.attributes.tags:%22shadow-ai%22", None)
    F["rules"] = r.get("total") if st == 200 and isinstance(r, dict) else None
    st, r = deploy.call(KB, KEY, "GET", "/api/cases/_find?tags=shadow-ai&owner=securitySolution&perPage=1", None)
    F["cases"] = r.get("total") if st == 200 and isinstance(r, dict) else None
    g = gt()
    g11 = (g or {}).get("s11_claims_assistant")
    if g11:                                                          # the Claims Assistant: the slowdown window comes from the replay's own record, the symptoms from the live data
        win = f'TO_DATETIME("{g11["from"]}"), TO_DATETIME("{g11["to"]}")'
        x = q("observability", 'FROM traces-generic.otel-default | WHERE resource.attributes.service.name == "claims-assistant" AND attributes.http.route == "/api/chat" '
                               f'| EVAL win = @timestamp >= {win.split(", ")[0]} AND @timestamp < {win.split(", ")[1]}, failed = CASE(attributes.error.type IS NOT NULL, 1, 0) '
                               '| STATS convs = COUNT(*), failed = SUM(failed), p95 = PERCENTILE(duration, 95) BY win', 4)
        if x:
            by = {r[3]: r for r in x["rows"]}                        # columns: convs, failed, p95, win
            if True in by:
                F["ca_p95_incident"] = round(by[True][2] / 1e9, 1)
                F["ca_failed_incident"] = pct(by[True][1], by[True][0])
            if False in by:
                F["ca_p95_normal"] = round(by[False][2] / 1e9, 1)
        x = q("observability", 'FROM traces-generic.otel-default | WHERE resource.attributes.service.name == "claims-assistant" AND attributes.gen_ai.operation.name IN ("retrieval", "chat") '
                               f'AND @timestamp >= TO_DATETIME("{g11["from"]}") AND @timestamp < TO_DATETIME("{g11["to"]}") '
                               '| EVAL step = CASE(attributes.gen_ai.operation.name == "retrieval", "retrieval", attributes.gen_ai.provider.name) '
                               '| STATS p95 = PERCENTILE(duration, 95), throttled = COUNT(*) WHERE attributes.http.response.status_code == 429 BY step | SORT p95 DESC', 6)
        if x and x["rows"]:
            names = {"azure.ai.openai": "Azure OpenAI", "aws.bedrock": "Amazon Bedrock", "retrieval": "the knowledge-source retrieval"}
            F["ca_slowest_step"] = names.get(x["rows"][0][2], x["rows"][0][2])
            F["ca_throttled"] = sum(r[1] for r in x["rows"])
        F["ca_incident_date"] = g11["from"][:10]
    if g:
        F["restricted_users"] = len(g["s4_jurisdiction"]["hosted_users"])
        F["local_runtimes"] = len(g["s4_jurisdiction"]["local_runtime_users"])
        F["pii_users"] = len(g["s5_pii"]["users"])
        F["surge_users"] = g["s1_unapproved_surge"]["users_total"]
        F["ops_budget_pct"] = g["s3_budget_breach"]["approx_pct_of_monthly_budget"]
    return F


def main():
    t0 = time.time()
    data = {"generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "kibana": {"security": ENV["KIBANA_URL"].rstrip("/"), "observability": ENV["OBS_KIBANA_URL"].rstrip("/")}}
    print("figures ...", flush=True)
    data["figures"] = {k: v for k, v in figures().items() if v is not None}
    print("streams ...", flush=True)
    data["streams"] = stream_info()
    for c in ENR["cards"]:                                           # the console says which sources have an integration ingest pipeline: check that against the live streams
        for pat, info in data["streams"].items():
            if info["source"] != c["source"]:
                continue
            dp = info.get("default_pipeline")
            has = bool(dp) and not dp.startswith("logs@") and not dp.startswith(".")
            if c["pipeline"] == "integration" and not has or c["pipeline"] == "none" and has:
                PROBLEMS.append(f"card row {c['row']} says pipeline={c['pipeline']} but {pat} has default pipeline {dp}")
    print("worked examples ...", flush=True)
    data["examples"] = {}
    for name, fn in (("web", example_web), ("bedrock", example_bedrock)):
        try:
            data["examples"][name] = fn()
        except Exception as e:                                      # one example failing must not lose the rest
            PROBLEMS.append(f"example {name}: {type(e).__name__}: {e}")
    data["problems"] = PROBLEMS
    out = home.OUT / "guide-data.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, indent=1, default=str))
    print(f"wrote {out}: {len(data['figures'])} figures, {len(data['streams'])} streams, {len(data['examples'])} examples, {len(PROBLEMS)} problems in {time.time() - t0:.0f} s")
    for p in PROBLEMS:
        print("  problem:", p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
