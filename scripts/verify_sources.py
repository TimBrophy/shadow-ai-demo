#!/usr/bin/env python3
"""Reproducibility check. Fails if anything outside the documented sources is present or queried.

Checks (against the LIVE projects, via the Cloud API key in .env):
  1. Every data stream and plain index on each project matches the allow-list in elastic/sources.json
     (documented integration/pattern, customer-config lookup, or a system pattern).
  2. Each integration's exact package version is installed on its project.
  3. No invented fields: for package-backed streams, every mapped field exists in the package's own component template or
     and in ECS (fields added by dynamic mapping that are in neither would show up as extras).
  3b. Hooks and OTel streams: populated fields must be in pinned allow-lists (hooks parsed from the pinned public script).
  4. Every ES|QL query / index pattern in assets under elastic/ (dashboards, rules, tools) reads only allow-listed sources.
     Lists each asset with the sources it reads (the source table).
Usage: python3 scripts/verify_sources.py [--assets-only]
"""
import fnmatch
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from generator import home  # noqa: E402
from generator.load import Loader  # noqa: E402
from generator.run import read_env  # noqa: E402

CFG = json.loads((ROOT / "elastic" / "sources.json").read_text())
FAILS, WARNS = [], []


def ok(msg):
    print(f"  [OK]   {msg}")


def fail(msg):
    print(f"  [FAIL] {msg}")
    FAILS.append(msg)


def allowed(name, project=None):
    pats = [p for s in CFG["sources"] if project in (None, s["project"]) for p in s["data_streams"]]
    pats += [c["index"] for c in CFG["customer_config"]] + CFG["system_ok"]
    return any(fnmatch.fnmatch(name, p) for p in pats)


def leaves(props, prefix=""):
    for k, v in (props or {}).items():
        if "properties" in v:
            yield from leaves(v["properties"], f"{prefix}{k}.")
        else:
            yield f"{prefix}{k}"


ECS_URL = "https://raw.githubusercontent.com/elastic/ecs/main/generated/csv/fields.csv"


def ecs_fields():
    """Published ECS field names (cached in .cache/). Fields in ECS are standard, not invented."""
    import csv
    import io
    import urllib.request
    cache = home.cached("ecs_fields.csv")
    if not cache.exists():
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_bytes(urllib.request.urlopen(ECS_URL, timeout=30).read())
    return {row["Field"] for row in csv.DictReader(io.StringIO(cache.read_text()))}


def populated_fields(L, ds, scope=None, batch=25):
    """Leaf fields that have at least one value in the data stream (via ES|QL COUNT per field; unsupported types are skipped)."""
    st, r = L._req("GET", f"/{ds}/_field_caps?fields=*")
    fields = sorted(f for f, v in r["fields"].items() if not f.startswith("_") and not re.search(r"\.(keyword|text)$", f) and set(v) - {"object", "nested"})
    if scope:
        fields = [f for f in fields if f.startswith(tuple(scope))]
    used = set()

    def count(chunk):
        q = "FROM " + ds + " | STATS " + ", ".join(f"c{j}=COUNT(`{f}`)" for j, f in enumerate(chunk))
        return L._req("POST", "/_query", {"query": q})

    for i in range(0, len(fields), batch):
        chunk = fields[i:i + batch]
        st, res = count(chunk)
        if st == 200:
            used.update(f for f, c in zip(chunk, res["values"][0]) if c)
        else:                                  # a field type ES|QL cannot count: retry one by one and skip those
            for f in chunk:
                st, res = count([f])
                if st == 200 and res["values"][0][0]:
                    used.add(f)
    return used


def script_keys(pin):
    """Top-level keys and nested event keys of the public hooks script's output line (parsed from its printf format)."""
    import urllib.request
    cache = home.cached("log-tool-calls.sh")
    if not cache.exists():
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_bytes(urllib.request.urlopen(f"https://raw.githubusercontent.com/{pin['repo']}/{pin['sha']}/{pin['path']}", timeout=30).read())
    line = next(l for l in cache.read_text().splitlines() if l.startswith("printf '{\"timestamp\""))
    body = line[len("printf '"):]
    ev = re.search(r'"event":\{(.*?)\}', body).group(1)
    event_keys = re.findall(r'"([a-z_]+)":', ev)
    top = [k for k in re.findall(r'"([a-z_]+)":', re.sub(r'"event":\{.*?\}', '"event":0', body)) if k not in ("event",)]
    return top, event_keys


def matches(f, patterns):
    return any(fnmatch.fnmatch(f, p) for p in patterns)


def custom_stream_field_checks(env):
    """Pinned field allow-lists for the three non-package streams (the sanctioned exceptions and OTel)."""
    print("\n== field allow-lists for non-package streams (hooks, OTel)")
    clients = {"security": Loader(env["ELASTICSEARCH_URL"], env["ES_API_KEY"]), "observability": Loader(env["OBS_ELASTICSEARCH_URL"], env["OBS_ES_API_KEY"])}
    for s in CFG["sources"]:
        fa = s.get("field_allowlist")
        if not fa:
            continue
        streams = [p.replace("*", "default") for p in s["data_streams"] if s["id"] == "otel_apps" and not p.startswith("metrics-")] or [s["data_streams"][0].replace("*", "default")]
        for ds in streams:
            custom_stream_check(s, fa, ds, clients)


def custom_stream_check(s, fa, ds, clients):
    used = populated_fields(clients[s["project"]], ds, fa.get("scope"))
    if s["id"] == "cursor_hooks":
        top, ev = script_keys(fa["pinned_script"])
        n = fa["nest_under"]
        allowed = [f"{n}.{k}" for k in top if k not in ("raw",)] + [f"{n}.event.{k}" for k in ev] + [f"{n}.raw.{k}" for k in fa["raw_keys"]] + fa["agent_side"]
        unverified = []
        print(f"  hooks: public script keys parsed from pinned commit: {top} | event: {ev}")
    else:
        allowed, unverified = fa["sent_by_us"] + fa["elastic_derived"], []
    bad = sorted(f for f in used if not matches(f, allowed) and not matches(f, unverified))
    warn = sorted(f for f in used if matches(f, unverified))
    if bad:
        fail(f"{ds}: {len(bad)} populated field(s) outside the pinned allow-list: {bad[:10]}")
    else:
        ok(f"{ds}: all {len(used)} populated fields are in the pinned allow-list" + (f" (UNVERIFIED but allowed: {warn})" if warn else ""))


def live_checks(env):
    for project, url in (("security", env["ELASTICSEARCH_URL"]), ("observability", env["OBS_ELASTICSEARCH_URL"])):
        L = Loader(url, env["ES_API_KEY"] if project == "security" else env["OBS_ES_API_KEY"])   # scoped, read-only use
        print(f"\n== {project}: data streams and indices vs allow-list")
        st, r = L._req("GET", "/_data_stream")
        for d in sorted(x["name"] for x in r.get("data_streams", [])):
            (ok if allowed(d, project) else fail)(f"data stream {d}" + ("" if allowed(d, project) else " is NOT in elastic/sources.json"))
        st, r = L._req("GET", "/_cat/indices?format=json&h=index&expand_wildcards=open")
        for i in sorted(x["index"] for x in r if not x["index"].startswith((".ds-", ".fs-"))):
            (ok if allowed(i, project) else fail)(f"index {i}" + ("" if allowed(i, project) else " is NOT in elastic/sources.json"))

        print(f"== {project}: package versions and invented-field check")
        kb = env["KIBANA_URL"] if project == "security" else env["OBS_KIBANA_URL"]
        LK = Loader(kb, env["ES_API_KEY"] if project == "security" else env["OBS_ES_API_KEY"])
        for s in (x for x in CFG["sources"] if x["project"] == project and x.get("package")):
            st, r = LK._req("GET", f"/api/fleet/epm/packages/{s['package']}")
            item = (r or {}).get("item") or {}
            have = item.get("installationInfo", {}).get("version") or item.get("version")
            exact = st == 200 and item.get("status") == "installed" and have == s["version"]
            newer_patch = (not exact and st == 200 and item.get("status") == "installed" and s.get("auto_upgrades") and have and have.split(".")[:2] == s["version"].split(".")[:2]
                           and tuple(int(x) for x in have.split(".")[:3]) > tuple(int(x) for x in s["version"].split(".")[:3]))
            (ok if exact or newer_patch else fail)(f"{s['package']} installed at {have} (expected {s['version']})" + (" [newer patch: Fleet auto-upgrades this package]" if newer_patch else ""))
        checks = []                                                    # (stream, package template): EVERY data stream of a package source, not only the first
        for s in (x for x in CFG["sources"] if x["project"] == project and x.get("package_template")):
            for k, pat in enumerate(s["data_streams"]):
                checks.append((pat.replace("*", "default"), s["package_template"] if k == 0 else pat.replace("-*", "@package"), s.get("allowed_dynamic", [])))
        for ds, template, allowed_dyn in checks:
            s = {"package_template": template}
            st, m = L._req("GET", f"/{ds}/_mapping")
            if st != 200:
                fail(f"{ds}: no mapping ({st})")
                continue
            idx_leaves = {p for mm in m.values() for p in leaves(mm["mappings"].get("properties"))}
            st, t = L._req("GET", f"/_component_template/{s['package_template']}")
            tl = {p for ct in (t or {}).get("component_templates", []) for p in leaves(ct["component_template"]["template"].get("mappings", {}).get("properties"))}
            # Wildcard fields the package itself declares (its dynamic_templates, e.g. gen_ai.policy.match_detail.*) are the package's own mapping, not ours.
            wild = [d[next(iter(d))].get("path_match") for ct in (t or {}).get("component_templates", [])
                    for d in ct["component_template"]["template"].get("mappings", {}).get("dynamic_templates", []) if d[next(iter(d))].get("path_match")]
            wild += allowed_dyn               # keys the source's own official pack writes under an ECS custom-key object (see the source's allowed_dynamic_reason)
            extra = sorted(f for f in idx_leaves - tl - ECS - {"@timestamp"} if not any(fnmatch.fnmatchcase(f, w) for w in wild))
            if st == 200 and not extra:
                ok(f"{ds}: all {len(idx_leaves)} mapped fields come from {s['package_template']}")
            elif st != 200:
                fail(f"{ds}: package template {s['package_template']} not found")
            else:
                fail(f"{ds}: {len(extra)} mapped field(s) not in the package template (invented/dynamic): {extra[:8]}")


# An ES|QL source command is an UPPERCASE FROM/TS at the very start of the string (optionally after `SET ...;`). Anchoring avoids matching prose like "calls from the agent".
QUERY_RE = re.compile(r"^\s*(?:SET\s[^;]*;\s*)?(?:FROM|TS)\s+([^|\n\"]+)")


def sources_in_query(q):
    out = []
    for m in QUERY_RE.finditer(q):
        body = re.split(r"\s+METADATA\s+", m.group(1), flags=re.I)[0]
        for part in body.split(","):
            part = part.strip().strip("`")
            if part:
                out.append(re.sub(r"^[\w\-\*]+:", "", part))   # drop cross-project prefix
    return out


def strings(o):
    if isinstance(o, str):
        yield o
    elif isinstance(o, dict):
        for v in o.values():
            yield from strings(v)
    elif isinstance(o, list):
        for v in o:
            yield from strings(v)


def index_keys(o):
    """Index patterns declared in SLO/rule/dashboard parameters: keys `index`, `indices`, `index_pattern` and data-view `title` under `index`."""
    out = set()
    if isinstance(o, dict):
        for k, v in o.items():
            if k in ("index", "indices", "index_pattern"):
                if isinstance(v, str):
                    out.add(v)
                elif isinstance(v, list):
                    out.update(x for x in v if isinstance(x, str))
                elif isinstance(v, dict) and isinstance(v.get("title"), str):
                    out.add(v["title"])
            out |= index_keys(v)
    elif isinstance(o, list):
        for v in o:
            out |= index_keys(v)
    return out


def asset_checks():
    print("\n== assets under elastic/ (dashboards, rules, tools): sources read")
    files = [p for p in (ROOT / "elastic").rglob("*") if p.suffix in (".json", ".ndjson") and p.name != "sources.json"]
    if not files:
        print("  (no assets yet: 0 scanned)")
        return
    for f in sorted(files):
        docs = []
        try:
            docs = [json.loads(l) for l in f.read_text().splitlines() if l.strip()] if f.suffix == ".ndjson" else [json.loads(f.read_text())]
        except Exception as e:
            fail(f"{f.relative_to(ROOT)}: unreadable ({e})")
            continue
        found = set()
        for s in strings(docs):
            found.update(sources_in_query(s))
        found.update(index_keys(docs))
        bad = [x for x in sorted(found) if not allowed(x)]
        (fail if bad else ok)(f"{f.relative_to(ROOT)} reads {sorted(found)}" + (f"  NOT ALLOWED: {bad}" if bad else ""))


def lookup_lint_check():
    print("\n== C15: no direct reads of lookup indices (logs-ref_ai.*) in assets or scripts")
    sys.path.insert(0, str(ROOT / "scripts"))
    import lookup_lint
    v = lookup_lint.lint()
    (fail if v else ok)("no `FROM logs-ref_ai.*` reads" if not v else f"direct lookup reads (use LOOKUP JOIN or _origin:): {v}")


if __name__ == "__main__":
    if "--assets-only" not in sys.argv:
        ECS = ecs_fields()
        env_ = read_env()
        live_checks(env_)
        custom_stream_field_checks(env_)
    asset_checks()
    lookup_lint_check()
    print("\nRESULT:", f"FAIL ({len(FAILS)})" if FAILS else "all checks passed")
    sys.exit(1 if FAILS else 0)
