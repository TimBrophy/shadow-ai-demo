#!/usr/bin/env python3
"""./demo setup: from ONLY an Elastic Cloud API key to a verified demo.

Everything is created in the Elastic Cloud account that owns the EC_API_KEY you supply, and nowhere else. `--teardown` removes only what this run recorded in state/setup.json.

Steps (each is recorded in state/setup.json, so a re-run resumes and never creates a duplicate project):
  1 preflight   key works, region exists, no name clash, plan shown, confirmation (--yes skips it)
  2 projects    create the Security and Observability Serverless projects, wait until ready
  3 link        link the Observability project to the Security project (Security is the origin for cross-project search)
  4 keys        scoped Elasticsearch keys on both projects and the OTLP ingest key; write local/.env (mode 600). No secret is printed.
  5 inference   check the Security project has a chat model for Agent Builder
  6 packages    install the integration packages at the exact versions in elastic/sources.json
  7 rules key   least-privilege Cloud key that creates and runs the detection rules
  8 deploy      deploy.py --data (load data, dashboards, SLOs, rules, cases, the AI Risk Advisor), waiting for alerts and SLOs
  9 checks      probe, source allow-list, story, dashboard and security checks

Usage: setup_demo.py [--dry-run] [--yes] [--prefix shadow-ai] [--region aws-eu-central-1] [--teardown] [--skip-checks]
"""
import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cloud  # noqa: E402
from generator import home  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
STATE_FILE = home.STATE / "setup.json"
SOURCES = json.loads((REPO / "elastic" / "sources.json").read_text())
PY = sys.executable
SEC_PRODUCTS = [{"product_line": "security", "product_tier": "complete"}, {"product_line": "cloud", "product_tier": "complete"}, {"product_line": "endpoint", "product_tier": "complete"}]
SCOPED_ROLE = {"demo_deploy": {"cluster": ["all"], "indices": [{"names": ["*"], "privileges": ["all"]}],
                               "applications": [{"application": "kibana-.kibana", "privileges": ["space_all"], "resources": ["space:default"]}]}}
OTLP_ROLE = {"otlp_ingest": {"applications": [{"application": "apm", "privileges": ["event:write"], "resources": ["-"]}]}}
ENV_KEYS_CREATED = ["ELASTICSEARCH_URL", "KIBANA_URL", "ES_API_KEY", "OBS_ELASTICSEARCH_URL", "OBS_KIBANA_URL", "OBS_ES_API_KEY", "OBS_OTLP_ENDPOINT", "OBS_OTLP_API_KEY",
                    "RULES_CLOUD_API_KEY", "RULES_CLOUD_API_KEY_ID"]


def say(msg=""):
    print(msg, flush=True)


def load_state():
    return json.loads(STATE_FILE.read_text()) if STATE_FILE.exists() else {}


def save_state(st):
    home.write_json(STATE_FILE, st)


def mark(st, step):
    """Record a finished step with its timestamp and how long it took (seconds since the previous finished step, or since the run was confirmed), so the real setup time is measurable."""
    now = time.time()
    st.setdefault("done", {})[step] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))
    last = max([st.get("started_epoch", now)] + list(st.get("done_epoch", {}).values()))
    st.setdefault("done_epoch", {})[step] = now
    st.setdefault("seconds", {})[step] = round(now - last)
    save_state(st)


def project_bodies(prefix, region):
    return {"security": {"name": f"{prefix}-demo", "region_id": region, "product_types": SEC_PRODUCTS},
            "observability": {"name": f"{prefix}-obs", "region_id": region, "product_tier": "complete"}}


def packages():
    return [(s["project"], s["package"], s["version"]) for s in SOURCES["sources"] if s.get("package")]


def plan(a, key_known):
    bodies = project_bodies(a.prefix, a.region)
    say("This run will create, in the Elastic Cloud ACCOUNT THAT OWNS the EC_API_KEY you supplied (and nowhere else):")
    say(f"  - 2 Serverless projects in region {a.region}: Security '{bodies['security']['name']}' (origin) and Observability '{bodies['observability']['name']}' (billable usage in that account)")
    say("  - 4 keys: a scoped Elasticsearch key on each project (demo only: cluster all, indices all, Kibana space_all), an OTLP ingest key (apm event:write only),")
    say("    and a Cloud API key 'shadow-ai-rules-manager' (security-rule-author + observability-viewer, 30 days)")
    say(f"  - {len(packages())} integration packages at pinned versions: " + ", ".join(f"{p} {v}" for _, p, v in packages()))
    say("  - data, dashboards, SLOs, rules, cases and the AI Risk Advisor agent with its 25 tools")
    say("Setup mostly waits for the projects and for the data load; the time varies with Elastic Cloud on the day.")
    say("`--teardown` removes only what state/setup.json records. Nothing outside your account is touched.\n")
    say("Cloud API calls that will be made (api.elastic-cloud.com, authenticated with your EC_API_KEY):")
    say("  GET  /api/v1/serverless/regions                       region check")
    say("  GET  /api/v1/serverless/projects/{security|observability}   name-clash check")
    say("  GET  /api/v1/users/auth/keys                          privilege check (needs an Admin or Organization owner key)")
    say(f"  POST /api/v1/serverless/projects/security             body {json.dumps(bodies['security'])}")
    say(f"  POST /api/v1/serverless/projects/observability        body {json.dumps(bodies['observability'])}")
    say("  GET  /api/v1/serverless/projects/{type}/{id}/status   until phase is 'initialized'")
    say("  PATCH /api/v1/serverless/projects/security/{id}       body {\"linked\": {\"projects\": {\"<observability id>\": {\"type\": \"observability\"}}}}")
    say("  POST /api/v1/users/auth/keys                          the rules key (role_assignments scoped to the two project ids); response body never printed")
    say("Project calls (with your EC_API_KEY, which authenticates against each project's own endpoints):")
    say("  POST {elasticsearch}/_security/api_key                scoped key per project, and the OTLP key on Observability")
    say("  GET  {elasticsearch}/_inference/_all                  a chat_completion endpoint must exist (Agent Builder)")
    say("  POST {kibana}/api/fleet/setup, then for each package: GET /api/fleet/epm/packages/{name}/{version}; POST the same path only if it is not installed")
    say("  then scripts/deploy.py --data and the checks, exactly as on any other deployment.")
    if not key_known:
        say("\n(No EC_API_KEY found in local/.env: the plan above is complete, but the live preflight checks were skipped.)")


class Cloud:
    def __init__(self, key):
        self.key = key

    def api(self, method, path, body=None):
        return cloud.api(self.key, method, path, body)

    def proj(self, method, base, path, body=None, timeout=120):
        """A call against a project's own Elasticsearch or Kibana endpoint, authenticated with the Cloud key."""
        import urllib.error
        import urllib.request
        req = urllib.request.Request(base.rstrip("/") + path, data=json.dumps(body).encode() if body is not None else None, method=method,
                                     headers={"Authorization": f"ApiKey {self.key}", "kbn-xsrf": "true", "Content-Type": "application/json", "Elastic-Api-Version": "2023-10-31"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
                return r.status, (json.loads(raw) if raw else None)
        except urllib.error.HTTPError as e:
            raw = e.read()
            try:
                return e.code, json.loads(raw)
            except Exception:
                return e.code, None


def fail(msg):
    say(f"\nSTOPPED: {msg}\nNothing is lost: fix the cause and run ./demo setup again, it resumes where it stopped.")
    sys.exit(1)


def preflight(a, c, st):
    stc, regs = c.api("GET", "/api/v1/serverless/regions")
    if stc in (401, 403):
        fail("the Elastic Cloud API rejected EC_API_KEY (HTTP %d). Create a key in the Cloud console: Organization > API keys, with the Admin or Organization owner role." % stc)
    if stc != 200:
        fail(f"cannot reach the Elastic Cloud API (HTTP {stc}). Check your network, VPN or proxy.")
    reg = next((r for r in regs if r["id"] == a.region), None)
    if not reg:
        fail(f"region '{a.region}' does not exist. Available: " + ", ".join(r["id"] for r in regs if r.get("project_creation_enabled")))
    if not reg.get("project_creation_enabled"):
        fail(f"project creation is not enabled in region '{a.region}'. Choose another with --region.")
    stk, _ = c.api("GET", "/api/v1/users/auth/keys")
    if stk in (401, 403):
        fail("your key can read but not manage the organisation (listing API keys was refused). Creating projects and keys needs an Admin or Organization owner key.")
    names = project_bodies(a.prefix, a.region)
    created = st.get("projects", {})
    for t in cloud.TYPES:
        stl, lst = c.api("GET", f"/api/v1/serverless/projects/{t}")
        if stl != 200:
            fail(f"cannot list {t} projects (HTTP {stl}): this key lacks the privilege to manage projects.")
        for p in (lst or {}).get("items", []):
            if p["name"] == names[t]["name"] and p["id"] != created.get(t, {}).get("id"):
                fail(f"a {t} project named '{names[t]['name']}' already exists in this account and was not created by this setup. Use --prefix to choose another name; nothing existing is ever touched.")
    return reg


def wait_ready(c, t, pid, timeout=1500):
    t0 = time.time()
    last = None
    while time.time() - t0 < timeout:
        s, d = c.api("GET", f"/api/v1/serverless/projects/{t}/{pid}/status")
        phase = (d or {}).get("phase")
        if phase != last:
            say(f"  [..] {t} project: {phase} (t+{int(time.time() - t0)} s)")
            last = phase
        if phase == "initialized":
            return
        time.sleep(10)
    fail(f"the {t} project was not ready after {timeout} s. It is recorded in state/setup.json; run ./demo setup again to keep waiting.")


def create_projects(a, c, st):
    bodies = project_bodies(a.prefix, a.region)
    st.setdefault("projects", {})
    for t in cloud.TYPES:
        if t not in st["projects"]:
            s, d = c.api("POST", f"/api/v1/serverless/projects/{t}", bodies[t])
            if not 200 <= s < 300 or not d or not d.get("id"):
                fail(f"creating the {t} project failed (HTTP {s}): " + (json.dumps({k: v for k, v in (d or {}).items() if k != "credentials"})[:300]))
            st["projects"][t] = {"id": d["id"], "name": bodies[t]["name"]}       # recorded BEFORE waiting, so a crash can never lose (or duplicate) a project. The one-time admin credentials in the response are never stored or printed.
            save_state(st)
            say(f"  created {t} project '{bodies[t]['name']}'")
    for t in cloud.TYPES:
        wait_ready(c, t, st["projects"][t]["id"])
    for t in cloud.TYPES:
        s, d = c.api("GET", f"/api/v1/serverless/projects/{t}/{st['projects'][t]['id']}")
        st["projects"][t]["endpoints"] = {k: v for k, v in d["endpoints"].items() if k in ("elasticsearch", "kibana", "ingest", "apm")}
    mark(st, "projects")


def link(c, st):
    sec, obs = st["projects"]["security"]["id"], st["projects"]["observability"]["id"]
    s, d = c.api("GET", f"/api/v1/serverless/projects/security/{sec}")
    if obs not in ((d or {}).get("linked") or {}).get("projects", {}):
        s, d = c.api("PATCH", f"/api/v1/serverless/projects/security/{sec}", {"linked": {"projects": {obs: {"type": "observability"}}}})
        if s != 200:
            fail(f"linking the projects failed (HTTP {s}).")
    say("  linked: Observability is linked to Security (the origin for cross-project search)")
    mark(st, "link")


def es_key(c, base, name, roles):
    s, d = c.proj("POST", base, "/_security/api_key", {"name": name, "role_descriptors": roles})
    if s != 200 or not d or not d.get("encoded"):
        fail(f"creating the Elasticsearch key '{name}' failed (HTTP {s}).")
    return d["id"], d["encoded"]


def keys_and_env(c, st):
    sec, obs = st["projects"]["security"]["endpoints"], st["projects"]["observability"]["endpoints"]
    sid, skey = es_key(c, sec["elasticsearch"], "shadow-ai-deploy", SCOPED_ROLE)
    oid, okey = es_key(c, obs["elasticsearch"], "shadow-ai-obs-deploy", SCOPED_ROLE)
    tid, tkey = es_key(c, obs["elasticsearch"], "shadow-ai-otlp-ingest", OTLP_ROLE)
    home.write_env({"ELASTICSEARCH_URL": sec["elasticsearch"], "KIBANA_URL": sec["kibana"], "ES_API_KEY": skey,
                    "OBS_ELASTICSEARCH_URL": obs["elasticsearch"], "OBS_KIBANA_URL": obs["kibana"], "OBS_ES_API_KEY": okey,
                    "OBS_OTLP_ENDPOINT": obs["ingest"], "OBS_OTLP_API_KEY": tkey})
    st["keys"] = {"es_security": sid, "es_observability": oid, "otlp": tid}              # ids only, never the keys
    mark(st, "keys")
    say("  keys created; local/.env written (mode 600); no secret printed")


def inference_check(c, st):
    s, d = c.proj("GET", st["projects"]["security"]["endpoints"]["elasticsearch"], "/_inference/_all")
    eps = [e for e in (d or {}).get("endpoints", []) if e.get("task_type") == "chat_completion"] if s == 200 else []
    if not eps:
        fail("the Security project has no chat model endpoint for Agent Builder (HTTP %s). This region may not offer one: choose another with --region (use ./demo setup --teardown first)." % s)
    say(f"  inference: {len(eps)} chat model endpoint(s) available for the AI Risk Advisor")
    mark(st, "inference")


def version_ok(pkg, pinned, have):
    """Exact version, or for a package Fleet upgrades on its own (auto_upgrades in elastic/sources.json, for example Elastic Defend) a newer patch of the same minor version."""
    if have == pinned:
        return True
    src = next((x for x in SOURCES["sources"] if x.get("package") == pkg), {})
    try:
        a, b = [int(x) for x in pinned.split(".")[:3]], [int(x) for x in str(have).split(".")[:3]]
    except ValueError:
        return False
    return bool(src.get("auto_upgrades")) and a[:2] == b[:2] and b >= a


def install_packages(c, st):
    bases = {"security": st["projects"]["security"]["endpoints"]["kibana"], "observability": st["projects"]["observability"]["endpoints"]["kibana"]}
    for t, kb in bases.items():
        c.proj("POST", kb, "/api/fleet/setup", {})
    for t, pkg, ver in packages():
        kb, q = bases[t], ("?prerelease=true" if "prerelease" in ver else "")
        s, d = c.proj("GET", kb, f"/api/fleet/epm/packages/{pkg}/{ver}{q}")
        if s == 404:
            fail(f"package {pkg} {ver} is not available in the {t} project's package registry (HTTP 404). The pinned version may be too new for this Kibana version.")
        if (d or {}).get("item", {}).get("status") != "installed":
            s, d = c.proj("POST", kb, f"/api/fleet/epm/packages/{pkg}/{ver}{q}", {"force": True}, timeout=300)
            if s != 200:
                fail(f"installing {pkg} {ver} on the {t} project failed (HTTP {s}).")
            s, d = c.proj("GET", kb, f"/api/fleet/epm/packages/{pkg}/{ver}{q}")
        have = (d or {}).get("item", {}).get("installationInfo", {}).get("version") or (d or {}).get("item", {}).get("version")
        if (d or {}).get("item", {}).get("status") != "installed" or not version_ok(pkg, ver, have):
            fail(f"{pkg}: expected {ver} installed, found {have}.")
        say(f"  [OK] {t:13} {pkg} {ver}")
    st["packages_pinned"] = sorted(f"{pkg}@{ver}" for _, pkg, ver in packages())          # a later run installs any package added to elastic/sources.json since
    mark(st, "packages")


def rules_key(st):
    env = home.read_env()
    projects = cloud.find_projects(env)
    cloud.create_key(env, cloud.key_body("shadow-ai-rules-manager", "security-rule-author", "rule_author", "observability-viewer", "viewer", projects), "RULES_CLOUD_API_KEY")
    st["keys"]["rules_cloud_key_id"] = home.read_env().get("RULES_CLOUD_API_KEY_ID")
    mark(st, "rules_key")


def run(label, args):
    t0 = time.time()
    say(f"\n=== {label}")
    rc = subprocess.run([PY, *args], cwd=str(REPO)).returncode
    say(f"--- {label}: {'ok' if rc == 0 else 'FAILED'} in {time.time() - t0:.0f} s")
    return rc


def teardown(a, c, st):
    if not st.get("projects"):
        say("Nothing to tear down: state/setup.json records no projects created by setup.")
        return 0
    say("This will DELETE what ./demo setup created, as recorded in state/setup.json:")
    for t, p in st["projects"].items():
        say(f"  - {t} project '{p['name']}' ({p['id']}), with all its data")
    say("  - the Cloud API key 'shadow-ai-rules-manager' (revocation can lag: a revoked Cloud key kept working for hours in testing)")
    say("  - the generated entries in local/.env (your EC_API_KEY stays)")
    if not a.yes and input("Type 'delete' to continue: ").strip() != "delete":
        say("Cancelled.")
        return 1
    for t in ("security", "observability"):
        p = st["projects"].get(t)
        if not p:
            continue
        s, d = c.api("GET", f"/api/v1/serverless/projects/{t}/{p['id']}")
        if s == 404:
            say(f"  {t} project already gone")
            continue
        if s != 200 or d.get("name") != p["name"]:
            fail(f"refusing to delete {t} project {p['id']}: it does not match what setup recorded.")
        s, _ = c.api("DELETE", f"/api/v1/serverless/projects/{t}/{p['id']}")
        say(f"  deleted {t} project '{p['name']}': HTTP {s}")
    kid = st.get("keys", {}).get("rules_cloud_key_id")
    if kid:
        s, _ = c.api("DELETE", f"/api/v1/users/auth/keys/{kid}")
        say(f"  revoked the rules key: HTTP {s}")
    env = home.read_env()
    home.write_env({}, remove_prefixes=tuple(k + "=" for k in ENV_KEYS_CREATED))
    say(f"  removed {sum(1 for k in ENV_KEYS_CREATED if k in env)} generated entries from local/.env")
    st["projects"], st["keys"], st["done"], st["torn_down"] = {}, {}, {}, time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    save_state(st)
    say("Done. Everything this setup created is gone.")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dry-run", action="store_true", help="print the plan and every API call; create nothing")
    ap.add_argument("--yes", action="store_true", help="do not ask for confirmation")
    ap.add_argument("--prefix", default="shadow-ai", help="project name prefix (default shadow-ai: projects shadow-ai-demo and shadow-ai-obs)")
    ap.add_argument("--region", default="aws-eu-central-1", help="Serverless region id (default aws-eu-central-1)")
    ap.add_argument("--teardown", action="store_true")
    ap.add_argument("--skip-checks", action="store_true")
    ap.add_argument("--packages", action="store_true", help="only (re)install the integration packages listed in elastic/sources.json on the projects setup already created (idempotent; use after the package list changes)")
    a = ap.parse_args()
    t_start = time.time()
    env = home.read_env() if home.ENV_FILE.exists() else {}
    key = env.get("EC_API_KEY", "")
    if a.dry_run and not key:
        plan(a, False)
        return 0
    if not key:
        fail("local/.env has no EC_API_KEY. Copy local/.env.example to local/.env and paste your Elastic Cloud API key (Organization > API keys, Admin or Organization owner role).")
    c = Cloud(key)
    st = load_state()
    if a.teardown:
        return teardown(a, c, st)
    if a.packages:
        if not st.get("projects"):
            fail("no projects recorded in local/state/setup.json: run ./demo setup first.")
        install_packages(c, st)
        return 0
    if st.get("prefix") and st.get("projects") and (st["prefix"], st["region"]) != (a.prefix, a.region):
        say(f"note: continuing the earlier run (prefix '{st['prefix']}', region '{st['region']}'); ignoring --prefix and --region")
        a.prefix, a.region = st["prefix"], st["region"]
    plan(a, True)
    preflight(a, c, st)
    say("\nPreflight passed: key works, region available, no name clash.")
    if a.dry_run:
        say("\n--dry-run: nothing was created.")
        return 0
    if not a.yes and input("\nCreate these in YOUR account and continue? [y/N] ").strip().lower() not in ("y", "yes"):
        say("Cancelled. Nothing was created.")
        return 1
    st.update({"prefix": a.prefix, "region": a.region})
    st.setdefault("started_epoch", time.time())
    st.setdefault("started", time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    save_state(st)
    done = st.setdefault("done", {})
    say("\n== 2 projects")
    if "projects" not in done:
        create_projects(a, c, st)
    say("== 3 link")
    if "link" not in done:
        link(c, st)
    say("== 4 keys")
    if "keys" not in done:
        keys_and_env(c, st)
    say("== 5 inference")
    if "inference" not in done:
        inference_check(c, st)
    say("== 6 packages")
    if "packages" not in done or st.get("packages_pinned") != sorted(f"{pkg}@{ver}" for _, pkg, ver in packages()):
        install_packages(c, st)
    say("== 7 rules key")
    if "rules_key" not in done:
        rules_key(st)
    if "deploy" not in done:
        if run("deploy.py --data", ["scripts/deploy.py", "--data"]) != 0:
            fail("the deploy step failed; see the output above. Re-run ./demo setup to retry it.")
        mark(st, "deploy")
    if not a.skip_checks and "checks" not in done:
        if run("checks", ["scripts/demo_cli.py", "check"]) != 0:
            fail("a check failed; see the output above.")
        mark(st, "checks")
    env = home.read_env()
    say(f"\nDONE in {time.time() - t_start:.0f} s this run (steps, seconds: " + ", ".join(f"{k} {v}" for k, v in st.get("seconds", {}).items()) + "). Open the demo:")
    say(f"  Security (origin, the AI Risk Advisor lives here): {env['KIBANA_URL']}")
    say(f"  Observability:                                      {env['OBS_KIBANA_URL']}")
    say("Run ./demo reload before every demo (the stories sit relative to the load time and the SLOs read only the last 7 days).")
    say("Presenter rule: never ask the AI Risk Advisor to change anything live; never ask it about its tools or APIs (see docs/demo-script.md).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
