"""Orchestrator: build the company, replay each source into its native data stream in the right project.

  python3 -m generator.run --list
  python3 -m generator.run --load                    # all sources + lookups (idempotent: streams are replaced)
  python3 -m generator.run --load --sources zscaler_web --days 30
  python3 -m generator.run --dump out/               # write NDJSON instead of loading

Project routing: Security is the origin (detection, cases and the advisor); Observability holds usage, cost and service-health data. Cross-project work uses the Cloud API key (EC_API_KEY).
"""
import argparse
import hashlib
import itertools
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from . import agents, assistant, catalogue, edot, home, openai_usage, osquery, saas, zscaler_web
from .company import build_users
from .load import Loader
from .stories import Stories
from .timeline import Clock

ROOT = Path(__file__).resolve().parent.parent
LOOKUPS = {"logs-ref_ai.catalogue": catalogue.catalogue_docs, "logs-ref_ai.budgets": catalogue.budget_docs,
           "logs-ref_ai.pricing": catalogue.pricing_docs,
           "logs-ref_ai.mcp_servers": catalogue.mcp_server_docs, "logs-ref_ai.use_areas": catalogue.use_area_docs}


read_env = home.read_env                      # .env lives in SHADOW_AI_HOME (generator/home.py)


def wrap_raw(ts, dataset, raw: dict, namespace="default"):
    """Document as an agent would ship it: original event text in `message`, parsed by the integration's pipeline."""
    return {"@timestamp": ts.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "message": json.dumps(raw, separators=(",", ":")),
            "data_stream": {"type": "logs", "dataset": dataset, "namespace": namespace}, "event": {"dataset": dataset}}


# name -> (project, data stream, generator(users, clock, stories, seed) -> iterable of (ts, doc))
def _zscaler(users, clock, stories, seed):
    for ts, raw in zscaler_web.generate(users, clock, stories, seed):
        yield ts, wrap_raw(ts, zscaler_web.DATASET, raw)


def _openai(users, clock, stories, seed):
    for ts, raw in openai_usage.generate(users, clock, stories, seed):
        yield ts, wrap_raw(ts, openai_usage.DATASET, raw)


def _saas(fn, index):
    def gen(users, clock, stories, seed):
        for ts, raw in fn(users, clock, stories, seed):
            yield ts, wrap_raw(ts, saas.DATASETS[index], raw)
    return gen


def _hooks(users, clock, stories, seed):
    yield from agents.hooks(users, clock, stories, seed)


def _endpoint(index):
    def gen(users, clock, stories, seed):
        for ts, doc, ix in agents.endpoint(users, clock, stories, seed):
            if ix == index:
                yield ts, doc
    return gen


def _osquery(users, clock, stories, seed):
    yield from osquery.osquery(users, clock, stories, seed)


def _assistant(fn, index):
    def gen(users, clock, stories, seed):
        for ts, raw in fn(users, clock, stories, seed):
            yield ts, wrap_raw(ts, assistant.DATASETS[index], raw)
    return gen


SOURCES = {
    "edot_apps": ("observability", edot.INDEX, None),     # sent over OTLP, not _bulk
    "ai_hooks": ("security", agents.HOOKS_INDEX, _hooks),
    "endpoint_process": ("security", agents.PROC_INDEX, _endpoint(agents.PROC_INDEX)),
    "endpoint_network": ("security", agents.NET_INDEX, _endpoint(agents.NET_INDEX)),
    "osquery": ("security", osquery.INDEX, _osquery),
    "zscaler_web": ("security", zscaler_web.INDEX, _zscaler),
    "okta": ("security", saas.OKTA_INDEX, _saas(saas.okta, saas.OKTA_INDEX)),
    "chatgpt": ("security", saas.CGPT_INDEX, _saas(saas.chatgpt, saas.CGPT_INDEX)),
    "github": ("security", saas.GH_INDEX, _saas(saas.github, saas.GH_INDEX)),
    "anthropic": ("security", saas.ANTH_INDEX, _saas(saas.anthropic, saas.ANTH_INDEX)),
    "openai_usage": ("observability", openai_usage.INDEX, _openai),
    "bedrock": ("observability", assistant.BEDROCK_INDEX, _assistant(assistant.bedrock, assistant.BEDROCK_INDEX)),
    "azure_openai": ("observability", assistant.AZURE_INDEX, _assistant(assistant.azure, assistant.AZURE_INDEX)),
}


def projects(env):
    """Loaders use the per-project SCOPED Elasticsearch keys: loading needs no cross-project access, so the powerful Cloud key
    (EC_API_KEY) is reserved for cross-project queries, rule creation and project management."""
    return {"security": Loader(env["ELASTICSEARCH_URL"], env["ES_API_KEY"]),
            "observability": Loader(env["OBS_ELASTICSEARCH_URL"], env["OBS_ES_API_KEY"])}


def deploy_lookups(loaders):
    """Lookup indices (customer configuration) go to BOTH projects: LOOKUP JOIN over CPS needs them in every project."""
    mapping = {"mappings": {"properties": {"domain": {"type": "keyword"}, "tool_id": {"type": "keyword"}, "tool_name": {"type": "keyword"},
                                           "vendor": {"type": "keyword"}, "kind": {"type": "keyword"}, "approved": {"type": "keyword"},
                                           "jurisdiction": {"type": "keyword"}, "risk_tier": {"type": "keyword"}, "hosting": {"type": "keyword"}, "jurisdiction_policy": {"type": "keyword"}, "mcp_server": {"type": "keyword"}, "owner": {"type": "keyword"},
                                           "department": {"type": "keyword"}, "project_id": {"type": "keyword"}, "monthly_token_budget": {"type": "long"},
                                           "monthly_cost_budget_usd": {"type": "double"}, "model": {"type": "keyword"},
                                           "usd_per_1m_input": {"type": "double"}, "usd_per_1m_output": {"type": "double"},
                                           "asset_id": {"type": "keyword"}, "asset_kind": {"type": "keyword"}, "use_area": {"type": "keyword"}}},
               "settings": {"index.mode": "lookup"}}
    out = {}
    LEGACY = ["ref-ai.catalogue", "ref-ai.budgets", "ref-ai.pricing", "ref-ai.mcp_servers", "logs-ref_ai.controls"]     # earlier names (not under logs-*) and a retired lookup: remove so nothing stale remains
    for pname, L in loaders.items():
        for old in LEGACY:
            L._req("DELETE", f"/{old}")
        for idx, fn in LOOKUPS.items():
            # N-4: never leave a lookup missing or empty (rules and tools that run mid-deploy would join against nothing). Create the index if it is absent;
            # otherwise upsert the documents under deterministic ids first and only then delete the documents that are no longer wanted.
            docs = {hashlib.sha1(json.dumps(d, sort_keys=True).encode()).hexdigest(): d for d in fn()}
            exists = L._req("GET", f"/{idx}")[0] == 200
            if exists:
                L._req("PUT", f"/{idx}/_mapping", {"properties": mapping["mappings"]["properties"]})
            else:
                st, res = L._req("PUT", f"/{idx}", mapping)
                if st == 400 and "resource_already_exists_exception" in json.dumps(res):      # the GET above can lag right after a previous load: the index is there, so continue as if it existed
                    exists = True
                elif st >= 300:
                    raise SystemExit(f"create {idx} on {pname}: {st} {res}")
            body = "".join(json.dumps({"index": {"_id": i}}) + "\n" + json.dumps(d) + "\n" for i, d in docs.items())
            st, res = L._req("POST", f"/{idx}/_bulk?refresh=true", body, ndjson=True)
            if exists:
                L._req("POST", f"/{idx}/_delete_by_query?refresh=true&conflicts=proceed", {"query": {"bool": {"must_not": {"ids": {"values": list(docs)}}}}})
            out[f"{pname}:{idx}"] = L._req("GET", f"/{idx}/_count")[1]["count"]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--load", action="store_true")
    ap.add_argument("--dump", metavar="DIR")
    ap.add_argument("--lookups-only", action="store_true", help="redeploy the customer-config lookup indices to both projects, load no data")
    ap.add_argument("--sources", default=",".join(SOURCES))
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--now", help="ISO time; default = now (UTC)")
    ap.add_argument("--workers", type=int, default=int(os.environ.get("SHADOW_AI_LOAD_WORKERS", "4")), help="load independent sources concurrently (default 4, measured 2x faster than sequential and clean; 1 = sequential; env SHADOW_AI_LOAD_WORKERS)")
    a = ap.parse_args()
    if a.list:
        for k, (proj, idx, _) in SOURCES.items():
            print(f"{k:20} -> {proj:14} {idx}")
        return
    if a.lookups_only:
        print("lookups:", deploy_lookups(projects(read_env())))
        return
    now = datetime.fromisoformat(a.now).astimezone(timezone.utc) if a.now else None
    clock, users = Clock(now, a.days), build_users(a.seed)
    stories = Stories(users, a.seed)
    out = home.OUT
    out.mkdir(parents=True, exist_ok=True)
    gt = {"now": clock.now.isoformat(), "seed": a.seed, **stories.ground_truth(), "osquery_endpoint": {**osquery.ground_truth(users, stories), "hosts_reporting": len({d["host"]["name"] for _, d in osquery.osquery(users, clock, stories, a.seed)})}}
    t0, t1 = stories.s11_window(clock)
    inc = [r for r in assistant.plan(clock, stories, a.seed) if t0 <= r["ts"] < t1 and r["host"] == "azure"]
    gt["s11_claims_assistant"].update({"from": t0.isoformat(), "to": t1.isoformat(), "azure_conversations_in_window": len(inc), "throttled_in_window": sum(r["outcome"] == "throttled" for r in inc)})
    (out / "ground_truth.json").write_text(json.dumps(gt, indent=1))
    names = [s for s in a.sources.split(",") if s]
    if a.dump:
        d = Path(a.dump)
        d.mkdir(parents=True, exist_ok=True)
        for n in [x for x in names if SOURCES[x][2]]:
            with open(d / f"{n}.ndjson", "w") as f:
                for _, doc in SOURCES[n][2](users, clock, stories, a.seed):
                    f.write(json.dumps(doc) + "\n")
        return
    if not a.load:
        sys.exit("nothing to do: pass --load, --dump DIR or --list")
    loaders = projects(read_env())
    print("lookups:", deploy_lookups(loaders))
    for pname, ds in (("security", "logs-github.audit-default"), ("observability", "logs-generic.otel-default")):          # data streams of earlier versions of the demo
        loaders[pname].delete_data_stream(ds)
    # Heaviest sources first so a bounded pool finishes sooner. Sources are independent (each deletes and refills its own data stream), so they can load concurrently:
    # --workers N (default 1 = sequential). Every source is retried as a whole, never partly, if its connection drops or any document fails.
    weight = {"zscaler_web": 0, "ai_hooks": 1, "okta": 2, "edot_apps": 3}
    order = sorted(names, key=lambda n: weight.get(n, 9))
    lock = threading.Lock()

    def run_one(n):
        proj, idx, gen = SOURCES[n]
        L = loaders[proj]
        for attempt in range(1, 4):
            try:
                load_source(n, proj, idx, gen, L, users, clock, stories, a.seed)
                return
            except OSError as e:                              # URLError, broken pipe, reset, timeout, TLS, or LoadError (documents failed)
                if attempt == 3:
                    raise
                with lock:
                    print(f"{n}: {type(e).__name__}, reloading this source from scratch (attempt {attempt + 1} of 3)", flush=True)
                time.sleep(5 * attempt)

    if a.workers <= 1:
        for n in order:
            run_one(n)
    else:
        print(f"loading {len(order)} sources with {a.workers} workers", flush=True)
        with ThreadPoolExecutor(a.workers) as pool:
            for f in [pool.submit(run_one, n) for n in order]:
                f.result()                                    # re-raises the first failure

class LoadError(OSError):
    pass


def load_source(n, proj, idx, gen, L, users, clock, stories, seed):
    L.delete_data_stream(idx)
    t0 = time.time()
    if n == "edot_apps":
        env = read_env()
        traces, spans, failed = edot.send(env["OBS_OTLP_ENDPOINT"], env["OBS_OTLP_API_KEY"],
                                          itertools.chain(edot.generate(users, clock, stories, seed), assistant.otel_traces(users, clock, stories, seed)))
        time.sleep(15)
        print(f"{n}: {traces} traces / {spans} spans sent, {failed} failed requests, {L.count(idx)} docs in {idx} ({proj}) in {time.time() - t0:.0f}s", flush=True)
        if failed:
            raise LoadError(f"{n}: {failed} OTLP requests failed")
        return
    res = L.bulk(idx, (doc for _, doc in gen(users, clock, stories, seed)))
    time.sleep(2)
    print(f"{n}: {res['ok']} ok, {res['failed']} failed, {L.count(idx)} in {idx} ({proj}) in {time.time() - t0:.0f}s", res["errors"][:2], flush=True)
    if res["failed"]:
        raise LoadError(f"{n}: {res['failed']} documents failed ({res['errors'][:1]})")      # an incomplete source is never accepted: it is reloaded from scratch

if __name__ == "__main__":
    main()
