#!/usr/bin/env python3
"""No secrets in the image, ever: search the image filesystem, its metadata and `docker history` for every value in a .env file. Prints COUNTS only (never a value, never which variable).
Usage: image_secret_scan.py IMAGE [--env FILE]   (default FILE: SHADOW_AI_HOME/.env or local/.env). Exit status 1 on any hit."""
import subprocess
import sys
import tarfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
from generator import home  # noqa: E402


def values(path):
    out = set()
    for line in Path(path).read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            v = line.split("=", 1)[1].strip().strip("\"'")
            if len(v) >= 8:
                out.add(v.encode())
    return out


def main():
    image = sys.argv[1]
    env = sys.argv[sys.argv.index("--env") + 1] if "--env" in sys.argv else str(home.ENV_FILE if home.ENV_FILE.exists() else REPO / "local" / ".env")
    vals = values(env)
    hits_fs = files = 0
    meta = subprocess.run(["docker", "inspect", image], capture_output=True).stdout
    hist = subprocess.run(["docker", "history", "--no-trunc", "--format", "{{.CreatedBy}}", image], capture_output=True).stdout
    hits_meta = sum(meta.count(v) for v in vals)
    hits_hist = sum(hist.count(v) for v in vals)
    cid = subprocess.run(["docker", "create", image], capture_output=True, text=True).stdout.strip()
    try:
        p = subprocess.Popen(["docker", "export", cid], stdout=subprocess.PIPE)
        with tarfile.open(fileobj=p.stdout, mode="r|") as tar:
            for m in tar:
                if m.isreg() and m.size < 200_000_000:
                    files += 1
                    data = tar.extractfile(m).read()
                    hits_fs += sum(data.count(v) for v in vals)
        p.wait()
    finally:
        subprocess.run(["docker", "rm", "-f", cid], capture_output=True)
    print(f"secret scan of {image}: {len(vals)} secret-length values from the .env file searched in {files} image files, the image metadata and docker history")
    print(f"  filesystem hits {hits_fs}, metadata hits {hits_meta}, history hits {hits_hist}")
    total = hits_fs + hits_meta + hits_hist
    print("RESULT:", "no secret in the image" if not total else f"FAIL: {total} hit(s)")
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
