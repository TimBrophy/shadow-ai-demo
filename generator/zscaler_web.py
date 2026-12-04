"""Zscaler ZIA web logs (package zscaler_zia, data stream `web`): replay of raw NSS web-log events.

Template = the official fixture event (all 170 real NSS fields). We override only fields that exist in that schema.
Parsing is done by the integration's own pipeline (logs-zscaler_zia.web-*).
"""
import base64
import json
import random
from datetime import timezone

from .catalogue import CATALOGUE, BY_ID, DEPT_RATE
from .fixtures import fetch
from .timeline import poisson

DATASET = "zscaler_zia.web"
INDEX = "logs-zscaler_zia.web-default"

_TEMPLATE = None
# Fields the fixture fills with risky sample values (malware, file hashes, DLP): neutralise them for ordinary traffic.
NEUTRAL = {"threatname": "None", "threatseverity": "None", "malwarecategory": "None", "malwareclass": "None",
           "filename": "None", "upload_filename": "None", "filetype": "None", "filesubtype": "None",
           "upload_filesubtype": "None", "sha256": "None", "bamd5": "None", "dlpmd5": "None", "reason": "None",
           "dlpdict": "None", "dlpdicthitcount": "0", "dlpeng": "None", "dlprulename": "None", "dlpidentifier": "0",
           "bypassedtraffic": "0", "fileclass": "None"}

KIND_BY_DEPT = {  # relative preference for tool kinds by department
    "Engineering": {"coding": 4, "assistant": 2, "api": 3, "search": 1},
    "Marketing": {"assistant": 3, "writing": 0, "image": 0.2, "search": 1},
}
BACKGROUND = [("www.office.com", "Microsoft 365", "Productivity"), ("github.com", "GitHub", "Software Development"),
              ("slack.com", "Slack", "Collaboration"), ("zoom.us", "Zoom", "Collaboration"),
              ("www.salesforce.com", "Salesforce", "CRM"), ("stackoverflow.com", "Stack Overflow", "Technology"),
              ("www.linkedin.com", "LinkedIn", "Social"), ("docs.google.com", "Google Docs", "Productivity")]
PATHS = ["/", "/api/v1/chat", "/v1/chat/completions", "/c/new", "/backend-api/conversation", "/app", "/chat"]
UA = {"macOS": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Safari/605.1.15",
      "Windows": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"}


def template():
    global _TEMPLATE
    if _TEMPLATE is None:
        line = fetch("zscaler_zia", "web", "test-web.log").splitlines()[0]
        _TEMPLATE = json.loads(line)
    return _TEMPLATE


def make_event(user, host, ts, tool=None, rng=None, dlp=None, action="Allowed", upload_kb=None, ip=None):
    """One raw NSS web event. `dlp` = (dictionary, hit_count, engine, rule_name) when an inline DLP policy matched."""
    t = template()
    ev = dict(t["event"])
    ev.update(NEUTRAL)
    ts = ts.astimezone(timezone.utc)
    path = rng.choice(PATHS)
    up = upload_kb if upload_kb is not None else rng.choice([2, 4, 6, 12, 40])
    ev.update({
        "time": ts.strftime("%a %b %d %H:%M:%S %Y"), "epochtime": str(int(ts.timestamp())),
        "tz": "GMT", "hour": ts.strftime("%H"), "day": ts.strftime("%a"), "day_of_month": ts.strftime("%d"),
        "host": host, "serverip": ip or (tool.serverip if tool else "216.160.83.56"),
        "login": user.login, "dept": user.dept, "location": "Remote" if user.idx % 5 == 0 else "Headquarters",
        "userlocationname": "Remote" if user.idx % 5 == 0 else "Headquarters",
        "devicehostname": user.host, "devicename": user.host, "deviceostype": user.os,
        "deviceowner": user.email.split("@")[0], "cltip": user.ip, "action": action,
        "useragent": UA[user.os], "reqmethod": "POST" if upload_kb or rng.random() < 0.6 else "GET",
        "respcode": "200", "proto": "HTTPS", "reqsize": str(up * 1024), "respsize": str(rng.choice([8, 24, 90, 340]) * 1024),
        "b64url": base64.b64encode((host + path).encode()).decode(),
        "appname": tool.zscaler_app if tool else "", "appclass": "Generative AI" if tool else "General Browsing",
        "urlsupercat": "Information Technology", "urlsubcat": "AI/ML Applications" if tool else "Business",
        "recordid": str(rng.getrandbits(60)),
    })
    if dlp:
        ev.update({"dlpdict": dlp[0], "dlpdicthitcount": str(dlp[1]), "dlpeng": dlp[2], "dlprulename": dlp[3],
                   "dlpidentifier": str(rng.getrandbits(50)), "reason": "DLP policy matched"})
    return {"version": t["version"], "sourcetype": t["sourcetype"], "event": ev}


def _pick_tool(rng, dept, tools):
    prefs = KIND_BY_DEPT.get(dept, {})
    w = [t.weight * prefs.get(t.kind, 1.0) for t in tools]
    return rng.choices(tools, w)[0]


def generate(users, clock, stories, seed=42):
    """Yield (datetime, raw_event_dict). Baseline mostly approved traffic, plus the seeded story events."""
    rng = random.Random(f"{seed}:zscaler_web")
    base_tools = [t for t in CATALOGUE if t.approved in ("yes", "conditional") and t.weight > 0 and t.kind != "local_runtime"]
    unapproved = [BY_ID[i] for i in ("chatterly", "pixelmuse")]   # stray shadow use never touches the story tool (Inkwell), so its ramp is exactly the seeded one
    low_unapproved_users = {u.email for u in rng.sample(users, 30)}   # a small baseline of stray shadow use

    # per-user activity factor (heavy tail) so a few users are far busier than the median
    factor = {u.email: 0.3 + rng.random() ** 2 * 2.4 for u in users}
    rate = {u.email: DEPT_RATE[u.dept] * factor[u.email] for u in users}

    for off in range(clock.days - 1, -1, -1):
        wd = clock.is_workday(off)
        for u in users:
            lam = rate[u.email] * (1.0 if wd else 0.06)
            for _ in range(poisson(rng, lam)):
                ts = clock.ts(rng, off)
                if ts is None:
                    continue
                tool = _pick_tool(rng, u.dept, base_tools)
                yield ts, make_event(u, rng.choice(tool.domains), ts, tool, rng)
            # ordinary non-AI web traffic (a sample, for context and denominators)
            for _ in range(poisson(rng, 0.25 if wd else 0.02)):
                ts = clock.ts(rng, off)
                if ts is None:
                    continue
                host, app, cat = rng.choice(BACKGROUND)
                e = make_event(u, host, ts, None, rng)
                e["event"].update({"appname": app, "urlsubcat": cat})
                yield ts, e
            # stray unapproved use at a very low level (baseline noise)
            if u.email in low_unapproved_users and wd and rng.random() < 0.05:
                ts = clock.ts(rng, off)
                if ts:
                    tool = rng.choice(unapproved)
                    yield ts, make_event(u, rng.choice(tool.domains), ts, tool, rng)

        # --- story 1: Marketing adopts Inkwell AI, growing over three weeks
        ink = BY_ID["inkwell"]
        for u in stories.s1_adopters:
            if off <= stories.s1_start[u.email] and wd:
                for _ in range(max(1, poisson(rng, 3.0))):                # at least one event per workday: ramp is exact, not probabilistic
                    ts = clock.ts(rng, off)
                    if ts:
                        yield ts, make_event(u, rng.choice(ink.domains), ts, ink, rng, upload_kb=rng.choice([8, 20, 60]))

        # --- story 4: users send internal documents to hosted Chinese-origin models
        if 2 <= off <= 25:
            for i, u in enumerate(stories.s4_hosted):
                if (off + i) % 3 == 0 and wd:
                    cn = [BY_ID[x] for x in ("deepseek", "qwen", "kimi", "glm")][i % 4]
                    ts = clock.ts(rng, off)
                    if ts:
                        yield ts, make_event(u, rng.choice(cn.domains), ts, cn, rng, upload_kb=rng.choice([180, 420, 900]),
                                             dlp=("Internal Documents", rng.randint(2, 9), "Confidential", "Internal_Docs_Egress"))
        # --- story 5: Support pastes customer data (emails, IBANs) into an unapproved chatbot
        if 1 <= off <= 18 and wd:
            for i, u in enumerate(stories.s5_users):
                if (off + i) % 2 == 0:
                    ts = clock.ts(rng, off)
                    if ts:
                        d = rng.choice([("PII - Email Addresses", rng.randint(3, 20)), ("Financial - IBAN", rng.randint(1, 6))])
                        yield ts, make_event(u, BY_ID["chatterly"].domains[0], ts, BY_ID["chatterly"], rng, upload_kb=rng.choice([20, 45]),
                                             dlp=(d[0], d[1], "Customer_Data", "Customer_PII_Egress"))

    # --- story 2: an engineer pastes an API key and source code into a consumer chatbot (detected, not blocked)
    ts = clock.day_start(stories.s2_day).replace(hour=stories.s2_hour, minute=22, second=10)
    if ts <= clock.now:
        yield ts, make_event(stories.s2_user, BY_ID["chatterly"].domains[0], ts, BY_ID["chatterly"], rng, upload_kb=96,
                             dlp=("Credentials and Secrets", 3, "Source_Code", "Secrets_In_Prompts"))
