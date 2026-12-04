"""Bulk loader. Sends documents to a project's native data streams via _bulk (action `create`, as data streams require).

Raw source events are indexed with the original event text in `message`; the integration's own ingest pipeline (the data
stream's default_pipeline) does all parsing. No pipelines or mappings are defined here.
"""
import json
import time
import urllib.error
import urllib.request


class Loader:
    def __init__(self, es_url: str, api_key: str, batch: int = 4000):
        self.url, self.key, self.batch = es_url.rstrip("/"), api_key, batch

    def _req(self, method, path, body=None, ndjson=False):
        data = body.encode() if isinstance(body, str) else (json.dumps(body).encode() if body is not None else None)
        h = {"Authorization": f"ApiKey {self.key}", "Content-Type": "application/x-ndjson" if ndjson else "application/json"}
        # Transient network errors (broken pipe, reset, timeout, TLS) are retried for calls that are safe to repeat. Bulk POSTs are not retried here: a half-applied bulk could duplicate
        # documents, so generator.run retries a whole source instead (it deletes the data stream first, so a repeat is exact).
        attempts = 4 if method in ("GET", "DELETE", "HEAD", "PUT") else 1
        for attempt in range(attempts):
            req = urllib.request.Request(self.url + path, data=data, headers=h, method=method)
            try:
                with urllib.request.urlopen(req, timeout=120) as r:
                    return r.status, json.loads(r.read() or b"null")
            except urllib.error.HTTPError as e:
                try:
                    return e.code, json.loads(e.read())
                except Exception:
                    return e.code, None
            except OSError:                                    # URLError, ConnectionError, BrokenPipeError, ssl.SSLError, timeouts are all OSError
                if attempt == attempts - 1:
                    raise
                time.sleep(2 * (attempt + 1))

    def bulk(self, index: str, docs) -> dict:
        """Index docs into a data stream. Returns {'ok': n, 'failed': n, 'errors': [first few reasons]}."""
        stats = {"ok": 0, "failed": 0, "errors": []}
        buf = []

        def flush():
            if not buf:
                return
            st, res = self._req("POST", "/_bulk", "\n".join(buf) + "\n", ndjson=True)
            if st != 200 or res is None:
                stats["failed"] += len(buf) // 2
                stats["errors"].append(f"http {st}")
            else:
                for it in res["items"]:
                    r = it.get("create") or it.get("index")
                    if r.get("status", 500) < 300:
                        stats["ok"] += 1
                    else:
                        stats["failed"] += 1
                        if len(stats["errors"]) < 3:
                            stats["errors"].append(json.dumps(r.get("error"))[:300])
            buf.clear()

        for d in docs:
            buf.append(json.dumps({"create": {"_index": index}}))
            buf.append(json.dumps(d, separators=(",", ":")))
            if len(buf) >= self.batch * 2:
                flush()
        flush()
        return stats

    def count(self, index: str) -> int:
        st, res = self._req("GET", f"/{index}/_count")
        return res.get("count", -1) if st == 200 and res else -1

    def delete_data_stream(self, name: str) -> int:
        return self._req("DELETE", f"/_data_stream/{name}")[0]
