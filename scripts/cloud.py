"""Elastic Cloud API helper (stdlib only). Nothing here names a project, organisation or account: everything is discovered from the presenter's own EC_API_KEY and .env
(or, for projects `./demo setup` created, from state/setup.json). Response bodies of key-creating calls are never printed."""
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from generator import home  # noqa: E402

CLOUD = "https://api.elastic-cloud.com"
TYPES = ("security", "observability")


def api(key, method, path, body=None, timeout=60):
    """(status, parsed JSON or None). Error bodies are returned parsed when possible (they carry no credential)."""
    req = urllib.request.Request(CLOUD + path, data=json.dumps(body).encode() if body is not None else None, method=method,
                                 headers={"Authorization": f"ApiKey {key}", "Content-Type": "application/json"})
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


def find_projects(env):
    """The presenter's two projects, matched by the Elasticsearch URLs in .env: {'security': {...}, 'observability': {...}} with id, name, region and organisation id."""
    want = {"security": env["ELASTICSEARCH_URL"].rstrip("/"), "observability": env["OBS_ELASTICSEARCH_URL"].rstrip("/")}
    out = {}
    for t in TYPES:
        st, r = api(env["EC_API_KEY"], "GET", f"/api/v1/serverless/projects/{t}")
        if st != 200:
            raise SystemExit(f"cannot list {t} projects with EC_API_KEY (HTTP {st}); check the key and its privileges")
        for p in (r or {}).get("items", []):
            if p.get("endpoints", {}).get("elasticsearch", "").rstrip("/") == want[t]:
                out[t] = {"id": p["id"], "name": p["name"], "region": p["region_id"], "org": p.get("metadata", {}).get("organization_id")}
        if t not in out:
            raise SystemExit(f"no {t} project in this Cloud account has the Elasticsearch URL in .env: was it created under a different account?")
    return out


def key_body(description, sec_role, sec_app, obs_role, obs_app, projects, expiration="30d"):
    """Request body for a project-scoped Cloud API key (one role on each project, nothing else)."""
    sec, obs = projects["security"], projects["observability"]
    org = sec["org"] or obs["org"]
    return {"description": description, "expiration": expiration, "role_assignments": {"project": {
        "security": [{"role_id": sec_role, "organization_id": org, "all": False, "project_ids": [sec["id"]], "application_roles": [sec_app]}],
        "observability": [{"role_id": obs_role, "organization_id": org, "all": False, "project_ids": [obs["id"]], "application_roles": [obs_app]}]}}}


def create_key(env, body, env_var):
    """Create a Cloud API key. Every 2xx is success; the key goes straight into .env (atomic, mode 600) as <env_var> and <env_var>_ID; only the id, roles and expiry are printed."""
    status, d = api(env["EC_API_KEY"], "POST", "/api/v1/users/auth/keys", body)
    if not 200 <= status < 300 or not d or not d.get("key"):
        print(f"FAILED: HTTP {status}" + ("" if d is None else f": {json.dumps({k: v for k, v in d.items() if k != 'key'})[:300]}"))
        raise SystemExit(1)
    home.write_env({env_var: d["key"], env_var + "_ID": d.get("id")})
    print(f"created: HTTP {status}, id {d.get('id')}, expires {d.get('expiration_date')}; key written to .env (value not printed, length {len(d['key'])})")
    return d.get("id")
