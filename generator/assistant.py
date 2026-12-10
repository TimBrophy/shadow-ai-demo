"""Claims Assistant: the AI application Kamino Mutual serves to its policyholders, and the performance evidence around it.

Two lanes replayed as raw source events through the integrations' own pipelines (nothing here defines a mapping or a pipeline), plus OTel spans:

  aws_bedrock   2.3.0  data stream invocation   model invocation logs (latency, tokens, model)
  azure_openai  1.16.0 data stream logs         API-gateway logs (duration, response code, tokens)
  OTel GenAI conventions: root, retrieval and chat spans per conversation (see edot.py for the span path)

Story 11 (see stories.py): for part of one day the Azure OpenAI deployment behind about a third of the conversations is throttled. A share of its requests
fail with HTTP 429 (rate limit) and the rest take several times longer. The Amazon Bedrock path and the retrieval step are untouched, so the slowdown is
visible per dependency. The data shows symptoms with times; it says nothing about cause.
Values are chosen from what the real sources already carry (fields and enumerations in the official fixtures); prompts are synthetic.
"""
import copy
import json
import random
import uuid
from datetime import timedelta

from .fixtures import fetch
from .timeline import HOUR_W, poisson

BEDROCK_INDEX, AZURE_INDEX = "logs-aws_bedrock.invocation-default", "logs-azure_openai.logs-default"
DATASETS = {BEDROCK_INDEX: "aws_bedrock.invocation", AZURE_INDEX: "azure_openai.logs"}
SERVICE, KNOWLEDGE_SOURCE = "claims-assistant", "claims-knowledge"
GUARDRAIL_ID, ACCOUNT = "cs7k2m9x4qvd", "210987654321"
AZURE_HOST = "kamino-openai.openai.azure.com"
BEDROCK_MODEL, AZURE_MODEL = "anthropic.claude-3-5-sonnet-20240620-v1:0", "gpt-chat-pilot"
HOURLY = 1000                                                    # mean conversations per busy hour on a workday (weekends lower): about 600,000 a month, a regional insurer's customer-facing assistant
TOPICS = ["claim status", "documents needed", "excess", "payout timing", "policy cover"]
TOPIC_W = [30, 25, 15, 20, 10]
QUESTIONS = {"claim status": "Where is my claim for the water damage at my flat?", "documents needed": "Which documents do I need to send for a car claim?",
             "excess": "How much is the excess on my home policy?", "payout timing": "How long until an approved claim is paid out?",
             "policy cover": "Does my policy cover a stolen bicycle?"}


def _iso_z(ts):
    return ts.strftime("%Y-%m-%dT%H:%M:%SZ")


def _lines(pkg, ds, name):
    return [json.loads(l) for l in fetch(pkg, ds, name).splitlines() if l.strip()]


def _bedrock_template():
    t = [x for x in _lines("aws_bedrock", "invocation", "test-aws-bedrock.log") if isinstance(x, dict)]
    conv = [x for x in t if x["operation"] == "Converse" and isinstance(x["output"]["outputBodyJson"], dict) and "trace" in x["output"]["outputBodyJson"]]
    return next(x for x in conv if x["output"]["outputBodyJson"]["stopReason"] == "end_turn" and "outputAssessments" in x["output"]["outputBodyJson"]["trace"]["guardrail"])


def _azure_templates():
    t = _lines("azure_openai", "logs", "test-open-ai-gateway.log")
    return t[0], t[1]


def _request_plan(rng, clock, stories):
    """One deterministic list of policyholder conversations across the window. Every number the sources and the spans carry comes from here,
    so the Bedrock log, the Azure log and the spans of one conversation always agree."""
    reqs = []
    t0, t1 = stories.s11_window(clock)
    for off in range(clock.days - 1, -1, -1):
        wd = clock.is_workday(off)
        for h in range(24):
            hs = clock.day_start(off) + timedelta(hours=h)
            if hs + timedelta(hours=1) > clock.now:
                continue
            w = HOUR_W[h] / sum(HOUR_W) * 24
            for _ in range(poisson(rng, (HOURLY if wd else HOURLY * 0.6) * w)):
                ts = hs + timedelta(seconds=rng.randint(0, 3599))
                host = "azure" if rng.random() < stories.s11["azure_share"] else "bedrock"
                incident = host == "azure" and t0 <= ts < t1
                retr_ms = int(rng.lognormvariate(5.4, 0.35))                                  # retrieval: about 220 ms
                base = rng.lognormvariate(7.45 if host == "bedrock" else 7.25, 0.32)           # model call: about 1.7 s (Bedrock), 1.4 s (Azure)
                outcome, llm_ms = "ok", int(base)
                if incident:
                    if rng.random() < stories.s11["throttle_pct"] / 100:
                        outcome, llm_ms = "throttled", rng.randint(250, 700)
                    else:
                        llm_ms = int(base * rng.uniform(2.5, 4.5))
                elif rng.random() < 0.004:
                    outcome, llm_ms = "timeout", 30000
                reqs.append({"ts": ts, "topic": rng.choices(TOPICS, TOPIC_W)[0], "host": host, "outcome": outcome, "retr_ms": retr_ms, "llm_ms": llm_ms,
                             "tin": rng.randint(60000, 180000), "tout": rng.randint(2500, 6500),     # retrieved policy and claim documents plus the conversation so far; an agentic claims flow makes several model calls per conversation, so the tokens add up; with HOURLY this lands near $250k a month
                             "response_id": str(uuid.UUID(int=rng.getrandbits(128))), "trace": f"{rng.getrandbits(128):032x}",
                             "root": f"{rng.getrandbits(64):016x}", "chat": f"{rng.getrandbits(64):016x}", "retr": f"{rng.getrandbits(64):016x}",
                             "ip": f"{rng.choice([81, 84, 85, 91, 178, 185])}.{rng.randint(1, 250)}.{rng.randint(1, 250)}.{rng.randint(1, 250)}"})
    reqs.sort(key=lambda r: r["ts"])
    return reqs


_PLAN = {}


def plan(clock, stories, seed=42):
    key = (clock.now, clock.days, seed)
    if key not in _PLAN:
        _PLAN.clear()
        _PLAN[key] = _request_plan(random.Random(f"{seed}:assistant"), clock, stories)
    return _PLAN[key]


# ------------------------------------------------------------------ Bedrock invocation logs
def bedrock(users, clock, stories, seed=42):
    rng = random.Random(f"{seed}:bedrock")
    tpl = _bedrock_template()
    for r in plan(clock, stories, seed):
        if r["host"] != "bedrock":
            continue
        e = copy.deepcopy(tpl)
        text = QUESTIONS[r["topic"]]
        out = e["output"]["outputBodyJson"]
        gr = out["trace"]["guardrail"]
        e.update({"timestamp": _iso_z(r["ts"]), "accountId": ACCOUNT, "requestId": r["response_id"], "region": "eu-central-1", "modelId": BEDROCK_MODEL})
        e["identity"]["arn"] = f"arn:aws:iam::{ACCOUNT}:role/{SERVICE}"
        tin, tout = r["tin"], r["tout"]
        e["input"]["inputBodyJson"]["messages"][0]["content"] = [{"guardContent": {"text": {"text": text, "qualifiers": ["query", "guard_content"]}}}]
        e["input"]["inputTokenCount"] = tin
        out["output"]["message"]["content"] = [{"text": f"Here is what we can tell you about {r['topic']}."}]
        out["usage"] = {"inputTokens": tin, "outputTokens": tout, "totalTokens": tin + tout}
        out["metrics"] = {"latencyMs": r["llm_ms"]}
        e["output"]["outputTokenCount"] = tout
        lat = rng.randint(220, 420)
        units = {"topicPolicyUnits": 1, "contentPolicyUnits": 1, "wordPolicyUnits": 1, "sensitiveInformationPolicyUnits": 1, "sensitiveInformationPolicyFreeUnits": 0, "contextualGroundingPolicyUnits": 2}
        n = len(text)
        gr["inputAssessment"] = {GUARDRAIL_ID: {"invocationMetrics": {"guardrailProcessingLatency": lat, "usage": dict(units, contextualGroundingPolicyUnits=0),
                                                                      "guardrailCoverage": {"textCharacters": {"guarded": n, "total": n}}}}}
        gr["outputAssessments"] = [{GUARDRAIL_ID: {"contextualGroundingPolicy": {"filters": [{"type": "GROUNDING", "threshold": 0.75, "score": 0.92, "action": "NONE"},
                                                                                              {"type": "RELEVANCE", "threshold": 0.7, "score": 0.95, "action": "NONE"}]},
                                                  "invocationMetrics": {"guardrailProcessingLatency": lat + 60, "usage": units, "guardrailCoverage": {"textCharacters": {"guarded": n + 120, "total": n + 120}}}}}]
        gr.pop("modelOutput", None)
        yield r["ts"], e


# ------------------------------------------------------------------ Azure OpenAI gateway logs
def azure(users, clock, stories, seed=42):
    rng = random.Random(f"{seed}:azure")
    ok, failed = _azure_templates()
    clean = {"filtered": False, "severity": "safe"}
    res = {"custom_blocklists": [], "hate": clean, "profanity": {"filtered": False, "detected": False}, "self_harm": clean, "sexual": clean, "violence": clean}
    for r in plan(clock, stories, seed):
        if r["host"] != "azure":
            continue
        throttled = r["outcome"] == "throttled"
        e = copy.deepcopy(failed if throttled else ok)
        p = e["properties"]
        e.update({"time": r["ts"].strftime("%Y-%m-%dT%H:%M:%S.") + f"{rng.randint(0, 9999999):07d}Z", "correlationId": r["response_id"], "callerIpAddress": r["ip"],
                  "durationMs": r["llm_ms"]})
        req = json.dumps({"model": AZURE_MODEL, "messages": [{"role": "user", "content": QUESTIONS[r["topic"]]}]})
        p["backendRequestBody"] = p["requestBody"] = req
        if throttled:
            body = {"error": {"code": "429", "message": "Requests to the ChatCompletions_Create Operation under Azure OpenAI API version 2024-06-01 have exceeded token rate limit of your current OpenAI S0 pricing tier. Please retry after 10 seconds."}}
            p["backendResponseCode"] = p["responseCode"] = 429
            e["isRequestSuccess"], e["resultType"] = False, "Failed"
        else:
            body = json.loads(ok["properties"]["backendResponseBody"])
            ch = body["choices"][0]
            ch["content_filter_results"] = res
            ch["message"]["content"] = f"Here is what we can tell you about {r['topic']}."
            body["model"] = AZURE_MODEL                                                  # the fixture says gpt-35-turbo: the logs and the spans must name the same model, or the price list prices one conversation two ways
            body["id"] = "chatcmpl-" + uuid.UUID(int=rng.getrandbits(128)).hex[:29]
            body["created"] = int(r["ts"].timestamp())
            body["prompt_filter_results"] = [{"prompt_index": 0, "content_filter_results": res}]
            body["usage"] = {"completion_tokens": r["tout"], "prompt_tokens": r["tin"], "total_tokens": r["tin"] + r["tout"]}
            p["backendResponseCode"] = p["responseCode"] = 200
            e["isRequestSuccess"], e["resultType"] = True, "Succeeded"
        p["backendResponseBody"] = p["responseBody"] = json.dumps(body, separators=(",", ":"))
        p["backendTime"] = max(1, e["durationMs"] - 5)
        yield r["ts"], e


# ------------------------------------------------------------------ OTel: spans for the Claims Assistant (the APM view)
def otel_traces(users, clock, stories, seed=42):
    """Yield (ts, {"resource":..., "spans":[...]}) like edot.generate: root, retrieval and chat spans per conversation, with the same timings the logs carry."""
    from .edot import _a, _resource, _span
    rng = random.Random(f"{seed}:assistant:otel")
    res = _resource(SERVICE, "2.3.1", "Support")
    for r in plan(clock, stories, seed):
        st = r["ts"]
        bed = r["host"] == "bedrock"
        err = {"throttled": "rate_limit_exceeded", "timeout": "timeout"}.get(r["outcome"])
        retr = _span(rng, r["trace"], r["root"], f"retrieval {KNOWLEDGE_SOURCE}", 3, st + timedelta(milliseconds=30), r["retr_ms"] / 1000,
                     {"gen_ai.operation.name": "retrieval", "gen_ai.data_source.id": KNOWLEDGE_SOURCE, "gen_ai.retrieval.top_k": 4})
        retr["spanId"] = r["retr"]
        model = BEDROCK_MODEL if bed else AZURE_MODEL
        attrs = {"gen_ai.operation.name": "chat", "gen_ai.provider.name": "aws.bedrock" if bed else "azure.ai.openai", "gen_ai.request.model": model, "gen_ai.response.model": model,
                 "server.address": "bedrock-runtime.eu-central-1.amazonaws.com" if bed else AZURE_HOST, "server.port": 443}
        if r["outcome"] == "throttled":
            attrs["http.response.status_code"] = 429
        if not err:
            attrs.update({"gen_ai.usage.input_tokens": r["tin"], "gen_ai.usage.output_tokens": r["tout"], "gen_ai.response.finish_reasons": "stop"})
        chat_start = st + timedelta(milliseconds=40 + r["retr_ms"])
        chat = _span(rng, r["trace"], r["root"], f"chat {model}", 3, chat_start, r["llm_ms"] / 1000, attrs, err)
        chat["spanId"] = r["chat"]
        if not err:
            chat["attributes"].append(_a("gen_ai.response.id", r["response_id"]))
        total = (40 + r["retr_ms"] + r["llm_ms"] + 60) / 1000
        root = _span(rng, r["trace"], None, "POST /api/chat", 2, st, total,
                     {"http.request.method": "POST", "http.route": "/api/chat", "http.response.status_code": 503 if err else 200, "url.path": "/api/chat"},
                     "upstream_llm_error" if err else None)
        root["spanId"] = r["root"]
        yield st, {"resource": res, "spans": [root, retr, chat]}
