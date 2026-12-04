#!/usr/bin/env python3
"""Which Security detection rules can each credential actually RUN? Executes every rule's ES|QL (as written, in the rule's own data scope) under the given key
and reports OK or the error. A regression test once the lookups are renamed.
  python3 scripts/rules_key_coverage.py [ENV_VAR_NAME ...]     (default: RULES_CLOUD_API_KEY EC_API_KEY)   Prints names and statuses only, never a key."""
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from generator.run import read_env  # noqa: E402

E = read_env()
names = sys.argv[1:] or ["RULES_CLOUD_API_KEY", "EC_API_KEY"]
rules = [json.loads(f.read_text()) for f in sorted((ROOT / "elastic/security/rules").glob("*.json"))]


def run(key, q):
    req = urllib.request.Request(E["ELASTICSEARCH_URL"] + "/_query", data=json.dumps({"query": q}).encode(), method="POST", headers={"Authorization": f"ApiKey {key}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.status, ""
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read())["error"]["root_cause"][0]["reason"].replace("\n", " ")[:90]
        except Exception:
            return e.code, ""


res = {n: {} for n in names}
for n in names:
    for r in rules:
        res[n][r["rule_id"]] = run(E[n], r["query"])
print(f"{'rule':52} " + " ".join(f"{n[:22]:22}" for n in names))
for r in rules:
    print(f"{r['rule_id'].replace('shadow-ai-', ''):52} " + " ".join(f"{('OK' if res[n][r['rule_id']][0] == 200 else 'FAIL ' + str(res[n][r['rule_id']][0])):22}" for n in names))
for n in names:
    ok = sum(1 for v in res[n].values() if v[0] == 200)
    print(f"{n}: {ok} of {len(rules)} rules can run")
failing = {v[1] for n in names for v in res[n].values() if v[0] != 200}
if failing:
    print("distinct errors:", sorted(failing)[:4])
