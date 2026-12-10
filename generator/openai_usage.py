"""OpenAI organisation usage (package openai, data stream `completions`): replay of raw Usage API results.

Each event is one hourly usage-API result (`organization.usage.completions.result`) exactly as the integration's CEL input
emits it: the result object plus start_time/end_time, as JSON in `message`. The integration pipeline parses it and sets @timestamp.
Provider projects map to departments through the customer-supplied budgets lookup (the API returns ids only).
"""
import json
import random
from datetime import timedelta

from .catalogue import BUDGETS, project_id
from .timeline import HOUR_W

DATASET = "openai.completions"
INDEX = "logs-openai.completions-default"
MODELS = [("gpt-4o", 0.42), ("gpt-4.1", 0.20), ("gpt-4o-mini", 0.28), ("o3-mini", 0.10)]
AVG_TOKENS_PER_REQUEST = 15000          # agentic and long-context requests: coding agents and document workflows send far more than a chat turn
# C14: figures must not move between reloads. Baseline tokens per project are scaled to EXACTLY UTILISATION x budget over the loaded window,
# and the runaway is sized so Operations lands on EXACTLY RUNAWAY_PCT of its budget, whatever the weekday/workday mix of the window.
RUNAWAY_PCT = 4.0
UTILISATION = {"Engineering": 0.74, "Sales": 0.52, "Support": 0.66, "Operations": 0.55, "Marketing": 0.61,
               "Finance": 0.38, "HR": 0.30, "Legal": 0.44, "Digital Business": 0.58}   # share of the 30-day budget used by normal activity


def _bucket(start, hours, proj, user_id, key, model, tokens):
    out = tokens // 4                      # fixed 75/25 input/output split keeps cost-per-token identical on every load
    inp = tokens - out
    end = start + timedelta(hours=hours)
    return {"object": "organization.usage.completions.result", "input_tokens": inp, "output_tokens": out,
            "input_cached_tokens": inp // 5, "input_audio_tokens": 0, "output_audio_tokens": 0,
            "num_model_requests": max(1, tokens // AVG_TOKENS_PER_REQUEST), "project_id": proj, "user_id": user_id,
            "api_key_id": key, "model": model, "batch": False,
            "start_time": int(start.timestamp()), "end_time": int(end.timestamp())}


def runaway_window(clock):
    """The runaway must sit inside the last 7 days, because the SLO transforms read only `now-7d` and an older story is invisible to them.
    The most recent COMPLETE Saturday+Sunday whose Saturday is at most 6 days old (so Monday to Friday loads get 'the weekend');
    on a Saturday or Sunday load the two most recent complete days stand in for it. Returns (first_day_off, last_day_off)."""
    for off in range(1, 6):                           # Sunday that has already ended, Saturday at most 6 days old
        if clock.day_start(off).weekday() == 6:
            return off + 1, off
    return 2, 1


def _scale_exact(items, target):
    """Scale integer token amounts so they sum to exactly `target` (remainder goes to the largest item)."""
    total = sum(t for _, t in items)
    out = [(k, int(t * target / total)) for k, t in items]
    diff = target - sum(t for _, t in out)
    j = max(range(len(out)), key=lambda x: out[x][1])
    out[j] = (out[j][0], out[j][1] + diff)
    return out


def generate(users, clock, stories, seed=42):
    rng = random.Random(f"{seed}:openai_usage")
    owner = {d: [u for u in users if u.dept == d][0] for d in BUDGETS}
    run = runaway_window(clock)
    hw = sum(HOUR_W)
    for dept, b in BUDGETS.items():
        proj = project_id(dept)
        keys = [f"key_{dept.lower().replace(' ', '_')}_{i}" for i in range(1, 4)]
        uid = f"user-{owner[dept].idx:05d}"
        # 1. baseline buckets with the usual weekday/hour shape and mild noise
        base = []
        for off in range(clock.days - 1, -1, -1):
            wd = 1.0 if clock.is_workday(off) else 0.07
            for h in range(24):
                start = clock.day_start(off) + timedelta(hours=h)
                if start + timedelta(hours=1) > clock.now:
                    continue
                w = wd * HOUR_W[h] / hw * rng.uniform(0.7, 1.3)
                for model, share in MODELS:
                    base.append(((start, model, rng.choice(keys)), w * share))
        scaled = _scale_exact([(k, max(1, int(w * 1e9))) for k, w in base], int(b["tokens"] * UTILISATION[dept]))
        for (start, model, key), t in scaled:
            yield start, _bucket(start, 1, proj, uid, key, model, t)
        # 2. story 3: runaway script on Operations' project, sized so the 30-day total is exactly RUNAWAY_PCT of budget
        if dept == stories.s3_dept and run:
            hours = [clock.day_start(o) + timedelta(hours=h) for o in sorted(run, reverse=True) for h in range(24)]
            hours = [h for h in hours if h + timedelta(hours=1) <= clock.now]
            extra = int(b["tokens"] * RUNAWAY_PCT) - int(b["tokens"] * UTILISATION[dept])
            for (start, _), t in _scale_exact([((h, 0), int(1e6 * rng.uniform(0.92, 1.08))) for h in hours], extra):
                yield start, _bucket(start, 1, proj, uid, "key_operations_runaway", "gpt-4.1", t)
