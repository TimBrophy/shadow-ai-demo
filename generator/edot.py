"""Application lane: in-house LLM app and agent traces, as OpenTelemetry (OTLP) spans using the GenAI semantic conventions.

In a live deployment these spans are produced by EDOT (Elastic Distribution of OpenTelemetry) Python with its OpenAI instrumentation
and sent to the Managed OTLP endpoint. Here the same OTLP/JSON is generated and POSTed to the same endpoint, so the data lands
in the same native data stream (traces-generic.otel-default). No mapping or pipeline is defined by this repo.
Attribute names follow the OTel GenAI semantic conventions. The exact attribute set emitted by a given EDOT version is
UNVERIFIED (EDOT LLM observability is tech preview): confirm against the installed version before claiming parity.

Services:
  support-assistant  : Support's in-house reply-drafting app (HTTP request -> one chat call).
  ops-automation-agent: Operations' agent (invoke_agent -> chat + execute_tool). Story 3: a runaway loop across one weekend.
  Story 9 (C17, model drift): from DRIFT_DAYS ago, ~DRIFT_PCT% of support-assistant's calls go to an unapproved, China-origin hosted model
  (provider `deepseek`, model `deepseek-chat`, server.address `api.deepseek.com`). Standard GenAI attributes only. The catalogue classifies it by
  domain. The ops agent and the provider usage stream are untouched, so the S3 figures and the token reconciliation do not change.
"""
import json
import random
import urllib.error
import urllib.request
from datetime import timedelta

from .catalogue import BUDGETS
from .openai_usage import RUNAWAY_PCT, UTILISATION, runaway_window
from .timeline import HOUR_W, poisson

INDEX = "traces-generic.otel-default"
DRIFT_DAYS, DRIFT_PCT = 9, 6


def _a(k, v):
    if isinstance(v, bool):
        return {"key": k, "value": {"boolValue": v}}
    if isinstance(v, int):
        return {"key": k, "value": {"intValue": str(v)}}
    if isinstance(v, float):
        return {"key": k, "value": {"doubleValue": v}}
    return {"key": k, "value": {"stringValue": v}}


def _span(rng, trace, parent, name, kind, start, dur_s, attrs, error=None):
    s = {"traceId": trace, "spanId": f"{rng.getrandbits(64):016x}", "name": name, "kind": kind,
         "startTimeUnixNano": str(int(start.timestamp() * 1e9)), "endTimeUnixNano": str(int((start + timedelta(seconds=dur_s)).timestamp() * 1e9)),
         "attributes": [_a(k, v) for k, v in attrs.items()], "status": {"code": 2, "message": error} if error else {"code": 1}}
    if parent:
        s["parentSpanId"] = parent
    if error:
        s["attributes"].append(_a("error.type", error))
    return s


def _resource(service, version, dept):
    return {"attributes": [_a("service.name", service), _a("service.version", version), _a("deployment.environment.name", "production"),
                           _a("telemetry.sdk.language", "python"), _a("telemetry.distro.name", "elastic"), _a("service.namespace", dept.lower())]}   # semconv attribute (service group); carries the owning department


def _chat(rng, trace, parent, start, model, tin, tout, err=None, provider="openai", address="api.openai.com"):
    dur = max(0.2, rng.lognormvariate(0.5, 0.55)) * (1.0 + tin / 40000)
    a = {"gen_ai.operation.name": "chat", "gen_ai.provider.name": provider, "gen_ai.request.model": model, "gen_ai.response.model": model,
         "server.address": address, "server.port": 443}
    if not err:
        a.update({"gen_ai.usage.input_tokens": tin, "gen_ai.usage.output_tokens": tout, "gen_ai.response.finish_reasons": "stop"})
    return _span(rng, trace, parent, f"chat {model}", 3, start, dur, a, err), dur


def _runaway_plan(rng, clock, hours_set):
    """C12: the agent is the only client of the runaway API key, so the tokens on its SUCCESSFUL calls must equal the provider's
    usage for that key. Error calls (rate_limit_exceeded) carry no usage on spans, so scale the successful calls' tokens to the
    provider's exact runaway total. Returns {(hour_start, i): (tokens_in, tokens_out, err)}."""
    extra = int(BUDGETS["Operations"]["tokens"] * RUNAWAY_PCT) - int(BUDGETS["Operations"]["tokens"] * UTILISATION["Operations"])
    plan, raw = {}, []
    for h in hours_set:
        for i in range(250):
            err = rng.random() < 0.12
            raw.append(((h, i), err, rng.randint(21000, 31000)))
    weights = sum(t for _, e, t in raw if not e)
    for (key, err, t) in raw:
        tin = 0 if err else int(t * (extra / weights) * 0.75)
        plan[key] = (tin, 0 if err else int(t * (extra / weights) * 0.25), err)
    return plan


def generate(users, clock, stories, seed=42):
    """Yield (ts, {"resource":..., "spans":[...]}) one trace at a time."""
    rng = random.Random(f"{seed}:edot")
    sup, ops = _resource("support-assistant", "1.8.2", "Support"), _resource("ops-automation-agent", "0.9.4", "Operations")
    runaway = runaway_window(clock)                  # same window as the provider usage (inside the last 7 days)
    hw = sum(HOUR_W)
    plan = {}
    if runaway:
        hrs = [clock.day_start(o) + timedelta(hours=h) for o in sorted(runaway, reverse=True) for h in range(24)]
        plan = _runaway_plan(random.Random(f"{seed}:edot:runaway"), clock, [h for h in hrs if h + timedelta(hours=1) <= clock.now])
    for off in range(clock.days - 1, -1, -1):
        wd = clock.is_workday(off)
        for h in range(24):
            hour_start = clock.day_start(off) + timedelta(hours=h)
            if hour_start + timedelta(hours=1) > clock.now:
                continue
            w = HOUR_W[h] / hw * 24
            # support-assistant: steady business-hours traffic, small error rate
            for _ in range(poisson(rng, (11 if wd else 0.8) * w)):
                st = hour_start + timedelta(seconds=rng.randint(0, 3599))
                trace = f"{rng.getrandbits(128):032x}"
                err = rng.choice(["rate_limit_exceeded", "timeout"]) if rng.random() < 0.04 else None
                root_id = f"{rng.getrandbits(64):016x}"
                drift = off <= DRIFT_DAYS and int(trace[:8], 16) % 100 < DRIFT_PCT          # story 9: deterministic from the trace id
                if drift:
                    err = None
                chat, dur = _chat(rng, trace, root_id, st + timedelta(milliseconds=40), "deepseek-chat" if drift else "gpt-4o-mini", rng.randint(600, 2400), rng.randint(120, 500), err,
                                  provider="deepseek" if drift else "openai", address="api.deepseek.com" if drift else "api.openai.com")
                root = _span(rng, trace, None, "POST /api/draft-reply", 2, st, dur + 0.12,
                             {"http.request.method": "POST", "http.route": "/api/draft-reply", "http.response.status_code": 502 if err else 200,
                              "url.path": "/api/draft-reply"}, "upstream_llm_error" if err else None)
                root["spanId"] = root_id
                yield st, {"resource": sup, "spans": [root, chat]}
            # ops-automation-agent: a few runs per workday hour; story 3 runaway on one weekend
            running_away = runaway and off in runaway
            n = 250 if running_away else poisson(rng, (2.5 if wd else 0.2) * w)
            for idx in range(n):
                st = hour_start + timedelta(seconds=rng.randint(0, 3599))
                trace = f"{rng.getrandbits(128):032x}"
                if running_away:
                    tin, tout, is_err = plan[(hour_start, idx)]
                    err = "rate_limit_exceeded" if is_err else None
                else:
                    tin, tout, err = rng.randint(1500, 7000), rng.randint(200, 900), None
                root_id = f"{rng.getrandbits(64):016x}"
                chat, d1 = _chat(rng, trace, root_id, st + timedelta(milliseconds=30), "gpt-4.1", tin, tout, err)
                tool = _span(rng, trace, root_id, "execute_tool lookup_vendor", 1, st + timedelta(seconds=d1 + 0.05), rng.uniform(0.05, 0.6),
                             {"gen_ai.operation.name": "execute_tool", "gen_ai.tool.name": "lookup_vendor", "gen_ai.tool.type": "function"})
                root = _span(rng, trace, None, "invoke_agent ops-automation", 1, st, d1 + 0.8,
                             {"gen_ai.operation.name": "invoke_agent", "gen_ai.agent.name": "ops-automation", "gen_ai.provider.name": "openai"},
                             "agent_step_failed" if err else None)
                root["spanId"] = root_id
                yield st, {"resource": ops, "spans": [root, chat, tool]}


def send(url: str, api_key: str, batches, size=300):
    """POST OTLP/JSON traces in batches. Returns (traces_sent, spans_sent, failed_requests)."""
    sent_t = sent_s = failed = 0
    buf, bs = [], 0

    def flush():
        nonlocal sent_t, sent_s, failed, buf, bs
        if not buf:
            return
        body = {"resourceSpans": [{"resource": r, "scopeSpans": [{"scope": {"name": "opentelemetry.instrumentation.openai_v2", "version": "2.0b0"}, "spans": sp}]}
                                  for r, sp in buf]}
        req = urllib.request.Request(url.rstrip("/") + "/v1/traces", data=json.dumps(body, separators=(",", ":")).encode(),
                                     headers={"Authorization": f"ApiKey {api_key}", "Content-Type": "application/json"}, method="POST")
        try:
            urllib.request.urlopen(req, timeout=60).read()
            sent_t += len(buf)
            sent_s += bs
        except urllib.error.HTTPError:
            failed += 1
        buf, bs = [], 0

    for _, t in batches:
        buf.append((t["resource"], t["spans"]))
        bs += len(t["spans"])
        if bs >= size:
            flush()
    flush()
    return sent_t, sent_s, failed
