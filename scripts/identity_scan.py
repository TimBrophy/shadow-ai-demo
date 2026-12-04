#!/usr/bin/env python3
"""Identity scan: nothing that names a real person or their environment may ship (owner requirement, 2026-10-21).

Scans, for generic patterns and for a LOCAL DENYLIST the owner supplies:
  --tree PATH    a working tree (file contents and file names; PPTX files are opened and every part scanned, PDF streams are inflated and the metadata scanned)
  --git PATH     a git repository's history (author and committer names and emails, commit messages)
  --image NAME   a built image (the files this project puts in it, image metadata, `docker history`; the denylist is also matched across the whole filesystem)
Generic patterns: home paths (/Users/<x>, /home/<x>), email addresses (except documented placeholder domains), personal-mail domains, Elastic Cloud project URLs (<alias>-<6 hex>.kb.<region>...).
The denylist lives in local/identity-denylist.txt (gitignored, excluded from the image and the export; one term per line, # comments), or --denylist FILE, or SHADOW_AI_HOME/identity-denylist.txt.
It holds whatever the owner needs kept out: names, emails, usernames, organisation and project ids. `--init-denylist` seeds it from this machine's git config and OS user (values are written to the file, never printed).
Output: counts per category and file names only, NEVER a matched value. Exit status 1 on any hit.
Usage: identity_scan.py [--tree PATH] [--git PATH] [--image NAME] [--denylist FILE] [--neutral-email ADDR] [--init-denylist]"""
import argparse
import os
import re
import subprocess
import sys
import tarfile
from collections import Counter, defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from generator import home  # noqa: E402
import exports  # noqa: E402

SKIP_DIRS = {".git", "local", "out", ".cache", "__pycache__", "node_modules", ".venv", "state"}
PATTERNS = {
    "home-path": re.compile(rb"/(?:Users|home)/[A-Za-z0-9._-]+"),
    "email": re.compile(rb"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}"),
    "cloud-project-url": re.compile(rb"[a-z0-9-]+-[0-9a-f]{6}\.(?:es|kb|ingest|apm|fleet)(?:\.private)?\.[a-z0-9.-]+\.elastic(?:-cloud)?\.(?:com|cloud)"),
    "personal-mail-domain": re.compile(rb"\b(?:gmail|googlemail|outlook|hotmail|live|yahoo|ymail|icloud|me|mac|aol|proton|protonmail|gmx|web|mail|zoho|fastmail)\.(?:com|net|org|me|de|fr|co\.uk|ch)\b", re.I),
}
PLACEHOLDER_EMAIL = re.compile(rb"@(?:[A-Za-z0-9-]+\.)*(?:example|invalid|localhost)(?:\.[a-z]+)?$|@example\.(?:com|org|net)$", re.I)
# Files where a pattern is expected and documented (fictional data, not a person): the seeded Cursor-hook events carry macOS-style paths for the FICTIONAL employees.
ALLOW = {"generator/agents.py": {"home-path"}, "scripts/identity_scan.py": {"home-path", "email", "personal-mail-domain"}}      # the scanner names the patterns it looks for
# Third-party public data baked into the image at build time (upstream integration test fixtures and the ECS field list): their example emails and /home/alice-style paths are not anyone's identity.
ALLOW_PREFIX = {"/opt/shadow-ai/baked/": {"email", "home-path"},
                "/home/node/": {"home-path"}}                         # the `node` user of the Node base image (the deck image): its home directory is the image's own, not a person's
NEUTRAL_EMAIL = os.environ.get("SHADOW_AI_NEUTRAL_EMAIL", "demo@example.invalid")


def load_denylist(path):
    terms = []
    p = Path(path) if path else None
    for cand in ([p] if p else [home.HOME / "identity-denylist.txt", REPO / "local" / "identity-denylist.txt"]):
        if cand and cand.exists():
            terms = [l.strip() for l in cand.read_text().splitlines() if l.strip() and not l.startswith("#")]
            break
    return [t.lower().encode() for t in terms if len(t) >= 3]


def init_denylist(path):
    """Seed the denylist from this machine (git config and OS user) without printing anything. The owner can add names, org and project ids by hand."""
    vals = set()
    for k in ("user.name", "user.email"):
        r = subprocess.run(["git", "config", "--get", k], capture_output=True, text=True)
        if r.stdout.strip():
            vals.add(r.stdout.strip())
    for v in list(vals):
        if "@" in v:
            vals.add(v.split("@")[0])
    for k in ("USER", "LOGNAME"):
        if os.environ.get(k) and os.environ[k] not in ("root", "demo"):
            vals.add(os.environ[k])
    try:                                                   # environment identifiers: project aliases, key ids, and the project and organisation ids of the projects in .env
        env = home.read_env()
        for k, v in env.items():
            if k.endswith("_URL") or k.endswith("_ENDPOINT"):
                vals.add(v.split("//")[-1].split(".")[0])
            if k.endswith("_KEY_ID"):
                vals.add(v)
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import cloud
        for pr in cloud.find_projects(env).values():
            vals |= {pr["id"]} | ({pr["org"]} if pr.get("org") else set())
    except BaseException:                                  # no .env or no network: the git and OS entries are still written
        pass
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    existing = set(p.read_text().splitlines()) if p.exists() else set()
    p.write_text("\n".join(sorted(existing | vals)) + "\n")
    os.chmod(p, 0o600)
    print(f"denylist seeded: {len(vals)} entries (git config, OS user, project aliases, project and organisation ids, key ids) written to {p} (values not printed)")


def scan_payload(name, data, res, deny, generic=True, allow=()):
    """Scan a file's bytes; a PPTX is also opened (every part and every part name) and a PDF is also inflated (every stream, plus the document information and XMP metadata),
    because text inside those formats is zipped or compressed and a plain byte search would miss it."""
    scan_bytes(data, name, res, deny, generic=generic, allow=allow)
    low = name.lower()
    try:
        if low.endswith((".pptx", ".docx", ".xlsx")):
            import io
            for part, blob in exports.pptx_parts(io.BytesIO(data)):
                scan_bytes(part.encode(), f"{name}!{part} (part name)", res, deny, generic=generic)
                scan_bytes(blob, f"{name}!{part}", res, deny, generic=generic)
        elif low.endswith(".pdf"):
            for label, blob in exports.pdf_blobs(data):
                if label != "pdf bytes":
                    scan_bytes(blob, f"{name}!{label}", res, deny, generic=generic)
            for blob in exports.pdf_metadata_text(data):
                scan_bytes(blob, f"{name}!metadata", res, deny, generic=generic)
    except Exception as e:                                   # a damaged container is itself reported, never skipped silently
        res.hit("unreadable container", f"{name} ({type(e).__name__})")


class Result:
    def __init__(self, label):
        self.label, self.counts, self.files = label, Counter(), defaultdict(set)

    def hit(self, cat, where, n=1):
        self.counts[cat] += n
        self.files[cat].add(where)

    def report(self):
        total = sum(self.counts.values())
        print(f"== {self.label}: {'CLEAN' if not total else str(total) + ' hit(s)'}")
        for cat in sorted(self.counts):
            fs = sorted(self.files[cat])
            print(f"   {cat:22} {self.counts[cat]:5} in {len(fs)} file(s)" + ("" if len(fs) > 12 else ": " + ", ".join(fs)))
            if len(fs) > 12:
                print("      " + ", ".join(fs[:12]) + f", ... (+{len(fs) - 12} more)")
        return total


def scan_bytes(data, where, res, deny, generic=True, allow=()):
    low = data.lower()
    for t in deny:
        n = low.count(t)
        if n:
            res.hit("denylist", where, n)
    if not generic:
        return
    for cat, rx in PATTERNS.items():
        if cat in allow:
            continue
        for m in rx.finditer(data):
            if cat == "email" and PLACEHOLDER_EMAIL.search(m.group(0)):
                continue
            res.hit(cat, where)


def tree_files(root):
    """Files that ship: for a git working tree, tracked plus untracked-but-not-ignored files (so local tooling folders and the gitignored local/ are not scanned); otherwise every file."""
    r = subprocess.run(["git", "-C", str(root), "ls-files", "--cached", "--others", "--exclude-standard", "-z"], capture_output=True)
    if r.returncode == 0 and r.stdout:
        return [Path(root) / x.decode() for x in r.stdout.split(b"\0") if x]
    return [Path(d) / fn for d, ds, fs in os.walk(root) if not ds.__setitem__(slice(None), [x for x in ds if x not in SKIP_DIRS]) for fn in fs]


def scan_tree(root, deny):
    root = Path(root).resolve()
    res = Result("working tree (files that ship)")
    for f in tree_files(root):
        if not f.is_file() or f.is_symlink() or f.stat().st_size > 20_000_000:
            continue
        rel = str(f.relative_to(root))
        scan_bytes(rel.encode(), rel + " (file name)", res, deny)
        scan_payload(rel, f.read_bytes(), res, deny, allow=ALLOW.get(rel, ()))
    return res


def scan_git(repo, deny, neutral_email):
    res = Result(f"git history {Path(repo).resolve().name}/")
    r = subprocess.run(["git", "-C", str(repo), "log", "--all", "--format=%H%x1f%an%x1f%ae%x1f%cn%x1f%ce%x1f%B%x1e"], capture_output=True)
    if r.returncode:
        print("  (not a git repository or no commits)")
        return res
    commits = [c for c in r.stdout.split(b"\x1e") if c.strip()]
    for c in commits:
        sha, an, ae, cn, ce, body = (c.strip(b"\n").split(b"\x1f") + [b""] * 6)[:6]
        for who, email in ((an, ae), (cn, ce)):
            if email.decode() != neutral_email:
                res.hit("non-neutral identity", "commit " + sha.decode()[:8])
        scan_bytes(an + b"\n" + ae + b"\n" + cn + b"\n" + ce + b"\n" + body, "commit " + sha.decode()[:8], res, deny)
    print(f"   ({len(commits)} commit(s) scanned)")
    return res


def scan_image(image, deny):
    res = Result(f"image {image}")
    meta = subprocess.run(["docker", "inspect", image], capture_output=True).stdout
    hist = subprocess.run(["docker", "history", "--no-trunc", "--format", "{{.CreatedBy}}", image], capture_output=True).stdout
    scan_bytes(meta, "docker inspect", res, deny)
    scan_bytes(hist, "docker history", res, deny)
    cid = subprocess.run(["docker", "create", image], capture_output=True, text=True).stdout.strip()
    try:
        p = subprocess.Popen(["docker", "export", cid], stdout=subprocess.PIPE)
        with tarfile.open(fileobj=p.stdout, mode="r|") as tar:
            for m in tar:
                if not m.isreg() or m.size > 20_000_000:
                    continue
                name = "/" + m.name
                data = tar.extractfile(m).read()
                project_file = name.startswith(("/app/", "/opt/shadow-ai/", "/opt/deck/", "/deck/", "/work/", "/etc/passwd", "/etc/group", "/home/", "/tmp/")) or name.endswith("/fslides/presenter.html")
                rel = name[len("/app/"):] if name.startswith("/app/") else name
                scan_bytes(name.encode(), name + " (file name)", res, deny, generic=project_file and not name.startswith("/home/node/"))
                allow = ALLOW.get(rel, set()) | next((v for k, v in ALLOW_PREFIX.items() if name.startswith(k)), set()) | ({"home-path"} if name in ("/etc/passwd", "/etc/group") else set())
                scan_payload(name, data, res, deny, generic=project_file, allow=allow)
        p.wait()
    finally:
        subprocess.run(["docker", "rm", "-f", cid], capture_output=True)
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--tree")
    ap.add_argument("--git")
    ap.add_argument("--image")
    ap.add_argument("--denylist")
    ap.add_argument("--neutral-email", default=NEUTRAL_EMAIL)
    ap.add_argument("--init-denylist", action="store_true")
    a = ap.parse_args()
    if a.init_denylist:
        init_denylist(a.denylist or (home.HOME / "identity-denylist.txt"))
        return 0
    deny = load_denylist(a.denylist)
    print(f"denylist: {len(deny)} term(s) loaded" + ("" if deny else "  (NONE: only the generic patterns are checked. Create local/identity-denylist.txt or run --init-denylist)"))
    results = []
    if a.tree:
        results.append(scan_tree(a.tree, deny))
    if a.git:
        results.append(scan_git(a.git, deny, a.neutral_email))
    if a.image:
        results.append(scan_image(a.image, deny))
    if not results:
        ap.error("give at least one of --tree, --git, --image")
    total = sum(r.report() for r in results)
    print("RESULT:", "identity scan clean" if not total else f"FAIL: {total} hit(s) (counts and file names only; values are never printed)")
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
