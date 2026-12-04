"""Fetch official Elastic integration test fixtures (raw source-format events), pinned to a commit, cached locally.

The generator uses these real raw events as templates and overrides only fields that exist in the source's own schema.
Fixtures are downloaded into .cache/ (gitignored) and are not vendored into this repo.
"""
import urllib.request
from pathlib import Path

from . import home

INTEGRATIONS_SHA = "f94a9d1da65c67367c40434948beee319bda4e85"
BASE = f"https://raw.githubusercontent.com/elastic/integrations/{INTEGRATIONS_SHA}/packages"


def fetch(package: str, data_stream: str, name: str) -> str:
    """Return the text of packages/<package>/data_stream/<ds>/_dev/test/pipeline/<name>."""
    dest = home.cached(f"fixtures/{package}/{data_stream}/{name}")
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        url = f"{BASE}/{package}/data_stream/{data_stream}/_dev/test/pipeline/{name}"
        with urllib.request.urlopen(url, timeout=30) as r:
            dest.write_bytes(r.read())
    return dest.read_text()


# Everything the container needs from GitHub, listed so it can be baked into the image at build time (the runtime then needs no network access to GitHub).
FIXTURES = [("anthropic", "audit", "test-anthropic-audit-generated.log"), ("github", "secret_scanning", "test-ghas-secret-scanning-json.log"),
            ("okta", "system", "test-okta-system-events.log"), ("openai_chatgpt_enterprise", "conversation_message", "test-conversation-message.log"),
            ("zscaler_zia", "web", "test-web.log"),
            ("aws_bedrock", "invocation", "test-aws-bedrock.log"), ("azure_openai", "logs", "test-open-ai-gateway.log")]
ECS_URL = "https://raw.githubusercontent.com/elastic/ecs/main/generated/csv/fields.csv"       # used by verify_sources.py (published ECS field names)


def fetch_all(dest: Path):
    """Download every file the generator and verify_sources.py fetch at run time into `dest` (same layout as .cache/). Prints sha256 and size of each."""
    import hashlib
    import json
    jobs = [(f"fixtures/{p}/{d}/{n}", f"{BASE}/{p}/data_stream/{d}/_dev/test/pipeline/{n}") for p, d, n in FIXTURES]
    jobs.append(("ecs_fields.csv", ECS_URL))
    pin = next(s["field_allowlist"]["pinned_script"] for s in json.loads((Path(__file__).resolve().parent.parent / "elastic" / "sources.json").read_text())["sources"] if s.get("field_allowlist", {}).get("pinned_script"))
    jobs.append(("log-tool-calls.sh", f"https://raw.githubusercontent.com/{pin['repo']}/{pin['sha']}/{pin['path']}"))
    for rel, url in jobs:
        out = dest / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(url, timeout=60) as r:
            data = r.read()
        out.write_bytes(data)
        print(f"  baked {rel}  {len(data)} bytes  sha256 {hashlib.sha256(data).hexdigest()[:16]}")


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch-all", action="store_true")
    ap.add_argument("--dest", default=str(home.BAKED))
    a = ap.parse_args()
    if a.fetch_all:
        fetch_all(Path(a.dest))
