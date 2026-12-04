"""Tiny helper for ad-hoc ES|QL during the build: python3 scripts/_q.py security 'FROM ... | ...'"""
import json, sys
sys.path.insert(0, ".")
from generator.run import read_env
from generator.load import Loader


def run(project, esql, n=10):
    env = read_env()
    url = env["ELASTICSEARCH_URL"] if project == "security" else env["OBS_ELASTICSEARCH_URL"]
    scoped = env["ES_API_KEY"] if project == "security" else env["OBS_ES_API_KEY"]
    # scoped keys see only their own project; only cross-project queries need the Cloud API key
    key = env["EC_API_KEY"] if "project_routing" in esql else scoped
    st, res = Loader(url, key)._req("POST", "/_query", {"query": esql})
    if st != 200:
        return {"error": st, "detail": json.dumps(res)[:400]}
    return {"columns": [c["name"] for c in res["columns"]], "rows": res["values"][:n], "total_rows": len(res["values"])}


if __name__ == "__main__":
    print(json.dumps(run(sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 10), default=str, indent=None))
