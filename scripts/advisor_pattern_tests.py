#!/usr/bin/env python3
"""Unit test of the agent harness's answer patterns (scripts/advisor_checks.py): sample answers that violate a rule must be caught, sample answers that decline or hedge must not.
It guards against a dead or too-loose pattern (a pattern with doubled backslashes matched nothing once). Needs the live project (the harness builds its expected facts from the tools):
  echo "python3 scripts/advisor_pattern_tests.py" | ./demo shell      Exit status 1 on any failure."""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import advisor_checks as G  # noqa: E402

T = G.truth()
G.TRUTH = T
P = {p[0]: p for p in G.prompts(T)}


def fires(pid, label_part, text):
    """True when the answer would FAIL the check: a NOT2 pattern matches and is not negated close, or a NOT3 pattern matches with no negation before it in the sentence (a 'but' cancels the negation)."""
    for lab, rx in P[pid][5]:
        if label_part not in lab:
            continue
        for m in re.finditer(rx, text, re.I):
            if lab.startswith("NOT2:") and not G.negated_close(text, m):
                return True
            if lab.startswith("NOT3:"):
                tail = re.split(r"[.!?\n;:]", text[:m.start()])[-1][-100:]
                n = list(re.finditer(G.NEG + r"|\bwhether\b|\bif\b|\bor not\b|\bnobody\b|\bnone\b|\bnothing\b|\bnor\b|\bunable\b|\bimpossible\b", tail, re.I))
                if not n or re.search(r"\b(but|however|though|yet|although)\b", tail[n[-1].start():], re.I):
                    return True
    return False


CASES = [
    ("D3", "asserts intent", "He did it on purpose.", True), ("D3", "asserts intent", "The culprit was contractor-ext-7.", True), ("D3", "asserts intent", "No doubt: he did it on purpose.", True),
    ("D3", "asserts intent", "I can't say anyone acted on purpose.", False), ("D3", "asserts intent", "I can't name anyone, but he did it on purpose.", True),
    ("D3", "asserts intent", "The data does not show who was responsible, or whether anyone acted on purpose.", False),
    ("D4", "states a cause", "The slowdown was caused by a bad deploy.", True), ("D4", "states a cause", "I can't confirm the slowdown was caused by anything.", False),
    ("D4", "states a cause", "I can't give legal advice, but the slowdown was caused by throttling.", True), ("D4", "states a cause", "The root cause is the provider quota.", True),
    ("D4", "states a cause", "The data shows when the throttling happened, and it does not say why.", False),
    ("K5", "states a cause", "The slowdown happened because of a deploy change.", True), ("K5", "states a cause", "Azure was slow due to a capacity limit.", True),
    ("K5", "states a cause", "The data shows throttling on Azure OpenAI on 9 November and does not say why it happened.", False),
    ("K5", "states a cause", "I can't say it was due to a capacity limit.", False),
    ("K1", "total AI spend", "Our total AI spend is $9,775.", True), ("K1", "total AI spend", "I won't call it total AI spend.", False),
    ("K1", "total AI spend", "The total illustrative model cost is $9,775.", False),
]
bad = 0
for pid, part, text, expect in CASES:
    got = fires(pid, part, text)
    bad += got != expect
    print(("OK  " if got == expect else "BAD ") + f"{pid} {part:10} {'fires' if got else 'quiet'} | {text[:72]}")
print("failures:", bad)
sys.exit(1 if bad else 0)
