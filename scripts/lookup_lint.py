"""C15 lint: a direct `FROM logs-ref_ai.*` read under the Cloud key / cross-project scope double-counts (it reads every linked project's copy).
Lookup indices must be read with LOOKUP JOIN, or pinned to the origin with `FROM _origin:logs-ref_ai.x`.
Scans (1) every ES|QL string in assets under elastic/ and (2) the text of scripts/ and generator/ python files.
A line may carry the marker `c15-demo` when it deliberately demonstrates the trap."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAT = re.compile(r"(?:^|[\s;|])(?:FROM|TS)\s+([^|\n\"']+)", re.I)
LOOKUPS = ("logs-ref_ai.",)


def _bad_sources(text):
    bad = []
    for m in PAT.finditer(text):
        body = re.split(r"\s+METADATA\s+", m.group(1), flags=re.I)[0]
        for part in (p.strip().strip("`") for p in body.split(",")):
            if part.startswith(LOOKUPS):          # unqualified lookup read
                bad.append(part)
    return bad


def _strings(o):
    if isinstance(o, str):
        yield o
    elif isinstance(o, dict):
        for v in o.values():
            yield from _strings(v)
    elif isinstance(o, list):
        for v in o:
            yield from _strings(v)


def lint():
    """Return a list of (file, offending source) violations."""
    out = []
    for f in (ROOT / "elastic").rglob("*"):
        if f.suffix in (".json", ".ndjson") and f.name != "sources.json":
            docs = [json.loads(l) for l in f.read_text().splitlines() if l.strip()] if f.suffix == ".ndjson" else [json.loads(f.read_text())]
            for s in _strings(docs):
                out += [(str(f.relative_to(ROOT)), b) for b in _bad_sources(s)]
    for f in list((ROOT / "scripts").glob("*.py")) + list((ROOT / "generator").glob("*.py")):
        if f.name == "lookup_lint.py":
            continue
        for i, line in enumerate(f.read_text().splitlines(), 1):
            if "c15-demo" in line:
                continue
            out += [(f"{f.relative_to(ROOT)}:{i}", b) for b in _bad_sources(line)]
    return out


if __name__ == "__main__":
    v = lint()
    print("C15 lint:", "clean" if not v else v)
    raise SystemExit(1 if v else 0)
