"""Seeded stories: which users do what, when. Deterministic from the seed. Also produces the ground-truth record.

Day offsets are days before today (0 = today). Nothing here invents fields: stories only choose WHICH standard events
the source generators emit, and for whom.
"""
import random
from datetime import timedelta

from .company import by_dept


class Stories:
    def __init__(self, users, seed=42):
        rng = random.Random(f"{seed}:stories")
        d = by_dept(users)
        pick = lambda dept, n: rng.sample(d[dept], n)

        # 1. Marketing adopts an unapproved AI writing tool, growing over 3 weeks (day 21 -> 0)
        mk = rng.sample(d["Marketing"], len(d["Marketing"]))
        self.s1_adopters = mk[:96]               # (start_day) assigned below: ramp 6 -> 35 -> 96 users
        self.s1_start = {}
        for i, u in enumerate(self.s1_adopters):
            self.s1_start[u.email] = 20 if i < 6 else (13 if i < 35 else 6)
        # 2. Secret leak: one engineer pastes an API key and source code into a consumer chatbot
        self.s2_user = pick("Engineering", 1)[0]
        self.s2_day, self.s2_hour = 4, 14
        # 3. Budget breach: Operations' automation project, runaway script over a weekend (set by openai generator)
        self.s3_dept = "Operations"
        # 4. Jurisdiction: users on hosted APIs of Chinese-origin models; some also run models locally
        self.s4_hosted = pick("Engineering", 5) + pick("Operations", 2)
        self.s4_local = [u for u in rng.sample(d["Engineering"], 12) if u not in self.s4_hosted][:3]
        # 5. PII: Support staff paste customer data (emails, IBANs) into prompts
        self.s5_users = pick("Support", 12)
        # 6. Rogue MCP: one engineer's coding agent calls an unapproved MCP server and reads credential files
        self.s6_user = [u for u in rng.sample(d["Engineering"], 6) if u != self.s2_user][0]
        self.s6_day = 7
        # 9. Model drift (C17, application lane): an in-house app starts calling an unapproved hosted model (see generator/edot.py)
        # 11. Claims Assistant performance: for part of one day the Azure OpenAI deployment behind its Azure-hosted conversations is throttled (see generator/assistant.py).
        #     Inside the last 6 days so the SLOs and alerts can see it.
        self.s11 = {"service": "claims-assistant", "days_ago": 2, "start_hour": 9, "hours": 8, "azure_share": 0.35, "throttle_pct": 40, "path": "azure_openai"}
        self.s9 = {"service": "support-assistant", "provider": "deepseek", "model": "deepseek-chat", "domain": "api.deepseek.com", "days": 9, "approx_pct": 6}

    def s11_window(self, clock):
        off = next(o for o in range(self.s11["days_ago"], self.s11["days_ago"] + 7) if clock.is_workday(o))      # the most recent workday at or before days_ago, so the incident meets business-hours traffic
        t0 = clock.day_start(off).replace(hour=self.s11["start_hour"])
        return t0, t0 + timedelta(hours=self.s11["hours"])

    def ground_truth(self):
        em = lambda us: sorted(u.email for u in us)
        return {
            "s1_unapproved_surge": {"tool": "Inkwell AI", "dept": "Marketing", "users_total": len(self.s1_adopters),
                                    "ramp": {"day_20": 6, "day_13": 35, "day_6": 96}},
            "s2_secret_leak": {"user": self.s2_user.email, "days_ago": self.s2_day, "tool": "Chatterly"},
            "s3_budget_breach": {"dept": self.s3_dept, "approx_pct_of_monthly_budget": 400},
            "s4_jurisdiction": {"hosted_users": em(self.s4_hosted), "local_runtime_users": em(self.s4_local)},
            "s5_pii": {"users": em(self.s5_users), "dept": "Support"},
            "s6_rogue_mcp": {"user": self.s6_user.email, "days_ago": self.s6_day},
            "s9_model_drift": self.s9,
            "s11_claims_assistant": dict(self.s11),
            "cross_lane": {"agent_plus_tenant_mcp": {"users": [self.s6_user.email], "lanes": ["coding-agent hooks", "Anthropic tenant audit"]},
                           "web_pii_plus_tenant_prompts": {"users": em(self.s5_users), "lanes": ["SASE web DLP", "ChatGPT Enterprise prompts"]}},
        }
