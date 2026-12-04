"""Where configuration and state live. SHADOW_AI_HOME (default: the repo root, so host runs keep working) holds .env, state/, out/ and .cache/.
Inside the container it is /work (a bind mount of ./local); the code itself is read-only under /app. BAKED holds files fetched at image build time (fixtures, ECS fields, the hooks script)
so the container needs no GitHub access at run time; it is only consulted if the file is not already in HOME/.cache."""
import os
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
HOME = Path(os.environ.get("SHADOW_AI_HOME") or REPO)
ENV_FILE = HOME / ".env"
OUT = HOME / "out"
CACHE = HOME / ".cache"
STATE = HOME / "state"
BAKED = Path(os.environ.get("SHADOW_AI_BAKED") or "/opt/shadow-ai/baked")


def cached(rel):
    """Path of a cached file: HOME/.cache/<rel> if present, else the baked copy if present, else HOME/.cache/<rel> (to be created)."""
    p = CACHE / rel
    if p.exists():
        return p
    b = BAKED / rel
    return b if b.exists() else p


def read_env():
    env = {}
    for line in ENV_FILE.read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.strip().split("=", 1)
            env[k.strip()] = v.strip().strip("\"'")
    return env


def write_env(updates, remove_prefixes=()):
    """Atomically update .env (temp file in the same directory, fsync, rename), mode 600, and make sure it ends with a newline. `updates` is a dict; keys are replaced, never duplicated."""
    ENV_FILE.parent.mkdir(parents=True, exist_ok=True)
    lines = ENV_FILE.read_text().splitlines() if ENV_FILE.exists() else []
    kept = [l for l in lines if l.split("=", 1)[0].strip() not in updates and not (remove_prefixes and l.startswith(tuple(remove_prefixes)))]
    kept += [f"{k}={v}" for k, v in updates.items()]
    fd, tmp = tempfile.mkstemp(dir=str(ENV_FILE.parent), prefix=".env.")
    try:
        with os.fdopen(fd, "w") as f:
            f.write("\n".join(kept) + "\n")
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, ENV_FILE)
    except Exception:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def write_json(path, obj):
    """Atomic JSON write, mode 600 (state files can name project ids and key ids)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".")
    with os.fdopen(fd, "w") as f:
        import json
        json.dump(obj, f, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
