#!/usr/bin/env python3
"""Entry point inside the container: setup, reload, check, agent-check, teardown, help. Prints the elapsed time of every step; never prints a secret."""
import subprocess
import sys
import time
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
PY = sys.executable

HELP = """commands (run through ./demo on your computer):
  setup [--dry-run] [--yes] [--prefix NAME] [--region ID]   create and verify a demo from only an Elastic Cloud API key (then refreshes guide-data)
  reload                                                      reload the data and redeploy everything (deploy.py --data)
  check                                                       probe, source allow-list, story, dashboard and security checks
  agent-check [--runs N] [--only IDS]                         the AI Risk Advisor checks (uses model tokens)
  guide-data                                                  refresh the figures the presenter console shows (read-only queries)
  teardown                                                    remove what setup created"""


def step(label, args):
    t0 = time.time()
    print(f"\n=== {label}", flush=True)
    rc = subprocess.run([PY, str(SCRIPTS / args[0]), *args[1:]]).returncode
    print(f"--- {label}: {'ok' if rc == 0 else 'FAILED (exit ' + str(rc) + ')'} in {time.time() - t0:.0f} s", flush=True)
    return rc


def refresh_guide_data(rest):
    """The console builds its Kibana links and live figures from guide-data.json, so refresh it after every setup or reload (a stale file points at projects that may no longer exist).
    A failure here is reported and does not fail the setup or reload that already succeeded."""
    if any(a in ("--dry-run", "--teardown") for a in rest):
        return 0
    if step("guide-data (refresh the console's links and figures)", ["guide_data.py"]):
        print("WARNING: the console's links and figures were not refreshed. Run ./demo guide-data before presenting.", file=sys.stderr)
    return 0


def main():
    cmd, rest = (sys.argv[1] if len(sys.argv) > 1 else "help"), sys.argv[2:]
    t0 = time.time()
    if cmd in ("help", "-h", "--help"):
        print(HELP)
        return 0
    if cmd == "setup":
        rc = step("setup", ["setup_demo.py", *rest])
        return rc or refresh_guide_data(rest)
    if cmd == "teardown":
        return step("teardown", ["setup_demo.py", "--teardown", *rest])
    if cmd == "reload":
        rc = step("reload (deploy.py --data)", ["deploy.py", "--data", *rest])
        return rc or refresh_guide_data(rest)
    if cmd == "guide-data":
        return step("guide-data", ["guide_data.py", *rest])
    if cmd == "agent-check":
        return step("agent-check (advisor_checks.py)", ["advisor_checks.py", *rest])
    if cmd == "check":
        sys.path.insert(0, str(SCRIPTS.parent))
        from generator import home
        if not (home.OUT / "ground_truth.json").exists():
            print("No ground truth yet (local/out/ground_truth.json): the story checks compare the live data with what the last load generated.\nRun ./demo reload first (it loads the data and writes it), then ./demo check.", file=sys.stderr)
            return 1
        results = [step("probe_projects", ["probe_projects.py"]), step("verify_sources", ["verify_sources.py"]), step("story_checks", ["story_checks.py"]),
                   step("dashboard_checks", ["dashboard_checks.py"]), step("rule_checks", ["rule_checks.py"])]
        print(f"\nRESULT: {'all checks passed' if not any(results) else 'FAILED: ' + str(sum(1 for r in results if r)) + ' of ' + str(len(results)) + ' steps'}  (total {time.time() - t0:.0f} s)")
        return 1 if any(results) else 0
    print(f"unknown command: {cmd}\n{HELP}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
