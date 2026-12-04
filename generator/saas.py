"""Identity, tenant and developer-audit sources, replayed as raw events through their integrations' own pipelines.

  okta                       package okta 3.16.2                       data stream system
  openai_chatgpt_enterprise  package openai_chatgpt_enterprise 0.2.0   data stream conversation_message
  github                     package github 2.31.0                     data stream secret_scanning
  anthropic                  package anthropic 1.1.3                   data stream audit

Templates are the official fixtures. Prompt text is synthetic. Customer emails use the reserved `.example` TLD and the
IBAN-shaped strings are random (not real accounts).
"""
import copy
import json
import random
import uuid
from datetime import timedelta

from .catalogue import DEPT_RATE
from .fixtures import fetch
from .timeline import poisson

OKTA_INDEX, CGPT_INDEX = "logs-okta.system-default", "logs-openai_chatgpt_enterprise.conversation_message-default"
GH_INDEX, ANTH_INDEX = "logs-github.secret_scanning-default", "logs-anthropic.audit-default"
DATASETS = {OKTA_INDEX: "okta.system", CGPT_INDEX: "openai_chatgpt_enterprise.conversation_message",
            GH_INDEX: "github.secret_scanning", ANTH_INDEX: "anthropic.audit"}


def _iso(ts, micro=False):
    return ts.strftime("%Y-%m-%dT%H:%M:%S.%fZ") if micro else ts.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _lines(pkg, ds, name):
    return [json.loads(l) for l in fetch(pkg, ds, name).splitlines() if l.strip()]


# ------------------------------------------------------------------ Okta
def okta(users, clock, stories, seed=42):
    rng = random.Random(f"{seed}:okta")
    tpl = _lines("okta", "system", "test-okta-system-events.log")[0]
    ips = {u.idx: f"{rng.choice([81, 84, 85, 91, 178, 185])}.{rng.randint(1, 250)}.{rng.randint(1, 250)}.{rng.randint(1, 250)}" for u in users}
    for off in range(clock.days - 1, -1, -1):
        if not clock.is_workday(off):
            continue
        for u in users:
            if rng.random() > 0.92:
                continue
            ts = clock.ts(rng, off, hour=rng.choice([6, 7, 7, 8, 8, 8, 9, 9, 10]))
            if ts is None:
                continue
            e = copy.deepcopy(tpl)
            sid = uuid.UUID(int=rng.getrandbits(128)).hex
            e["actor"].update({"alternateId": u.email, "displayName": f"{u.first} {u.last}", "id": f"00u{rng.getrandbits(60):015x}"[:20]})
            e["client"]["ipAddress"] = ips[u.idx]
            e["client"]["userAgent"]["os"] = "Mac OS X" if u.os == "macOS" else "Windows 10"
            e["client"]["userAgent"]["browser"] = "CHROME"
            e["eventType"], e["legacyEventType"] = "user.session.start", "core.user_auth.login_success"
            e["displayMessage"] = "User login to Okta"
            e["outcome"] = {"result": "SUCCESS", "reason": None}
            e["published"] = _iso(ts)
            e["uuid"] = str(uuid.UUID(int=rng.getrandbits(128)))
            e["authenticationContext"]["externalSessionId"] = sid
            e["transaction"]["id"] = f"{rng.getrandbits(100):025x}"
            e["debugContext"]["debugData"]["requestId"] = e["transaction"]["id"]
            for h in e["request"]["ipChain"]:
                h["ip"] = ips[u.idx]
            yield ts, e


# ------------------------------------------------------------------ ChatGPT Enterprise conversation messages
BENIGN = {
    "Engineering": ["Explain this stack trace and suggest a fix for the null pointer in the retry handler.", "Write a unit test for the pagination helper.",
                    "Summarise the trade-offs between a queue and a stream for this ingest path.", "Refactor this function to remove the nested loops."],
    "Marketing": ["Draft three subject lines for the autumn webinar invitation.", "Rewrite this paragraph in a friendlier tone.", "Outline a one-page case study structure."],
    "Support": ["Rewrite this reply to be clearer and more empathetic.", "Summarise this ticket thread in three bullets.", "Suggest troubleshooting steps for intermittent sync failures."],
    "Sales": ["Draft a follow-up email after a discovery call.", "List likely objections for a renewal conversation."],
    "Operations": ["Create a checklist for the quarterly vendor review.", "Summarise these meeting notes into actions."],
    "Finance": ["Explain the difference between accrual and cash accounting in plain terms.", "Draft a short note about the budget calendar."],
    "HR": ["Draft a welcoming onboarding message for new joiners.", "Suggest interview questions for a support engineer."],
    "Digital Business": ["Draft release notes for the new claims self-service journey.", "Suggest ways to measure drop-off in the online quote flow."],
    "Legal": ["Summarise the key points of a standard mutual NDA in plain language.", "List topics for a data-processing addendum checklist."],
}


def _fake_iban(rng):
    cc = rng.choice(["DE", "FR", "NL", "ES", "IT"])
    return f"{cc}{rng.randint(10, 99)} " + " ".join(f"{rng.randint(0, 9999):04d}" for _ in range(4)) + f" {rng.randint(0, 99):02d}"


def _pii_prompt(rng):
    name = rng.choice(["Anna", "Marc", "Ines", "Jonas", "Lea", "Tomas"])
    mail = f"{name.lower()}.{rng.randint(100, 999)}@customer-mail.example"
    return rng.choice([
        f"Customer {name} ({mail}) says the refund to IBAN {_fake_iban(rng)} has not arrived. Draft a reply.",
        f"Summarise this case: contact {mail}, account IBAN {_fake_iban(rng)}, charged twice in September.",
        f"Rewrite this email to {mail}: we could not match the payment from {_fake_iban(rng)} to any invoice."])


def chatgpt(users, clock, stories, seed=42):
    rng = random.Random(f"{seed}:chatgpt")
    tpl = _lines("openai_chatgpt_enterprise", "conversation_message", "test-conversation-message.log")[0]
    adopters = {u.email for u in rng.sample(users, int(len(users) * 0.45))}
    s5 = {u.email for u in stories.s5_users}
    workspace = str(uuid.UUID(int=rng.getrandbits(128)))
    for off in range(clock.days - 1, -1, -1):
        wd = clock.is_workday(off)
        for u in users:
            lam = (0.5 * DEPT_RATE[u.dept] / 2.5) * (1.0 if wd else 0.05) if u.email in adopters else 0.0
            n = poisson(rng, lam)
            pii_n = poisson(rng, 2.0) if (u.email in s5 and wd and 1 <= off <= 18) else 0
            for i in range(n + pii_n):
                ts = clock.ts(rng, off)
                if ts is None:
                    continue
                text = _pii_prompt(rng) if i >= n else rng.choice(BENIGN[u.dept])
                e = copy.deepcopy(tpl)
                cid = str(uuid.UUID(int=rng.getrandbits(128)))
                e.update({"event_id": str(uuid.UUID(int=rng.getrandbits(128))), "timestamp": _iso(ts, True)})
                e["principal"]["id"] = workspace
                e["actor"].update({"user_id": f"user-{u.idx:012d}", "user_email": u.email})
                e["message"].update({"id": str(uuid.UUID(int=rng.getrandbits(128))), "created_at": _iso(ts, True)})
                e["message"]["author"]["client_type"] = rng.choice(["desktop_web", "mobile_web", "desktop_app"])
                e["message"]["content"]["value"] = text
                e["conversation"].update({"id": cid, "title": text[:40], "created_at": _iso(ts - timedelta(minutes=1), True)})
                yield ts, e


# ------------------------------------------------------------------ GitHub secret scanning
def github(users, clock, stories, seed=42):
    rng = random.Random(f"{seed}:github")
    tpl = _lines("github", "secret_scanning", "test-ghas-secret-scanning-json.log")[0]
    eng = [u for u in users if u.dept == "Engineering"]
    org = "kamino-mutual"
    repos = ["payments-api", "billing-service", "web-frontend", "data-pipeline", "mobile-app", "infra-terraform"]
    login = lambda u: f"{u.first}-{u.last}".lower()
    types = [("aws_access_key_id", "AWS Access Key ID"), ("github_personal_access_token", "GitHub Personal Access Token"),
             ("slack_api_token", "Slack API Token"), ("stripe_api_key", "Stripe API Key")]

    def alert(num, ts, u, repo, stype, state, bypassed):
        e = copy.deepcopy(tpl)
        e.update({"number": num, "created_at": _iso(ts).replace(".000", ""), "state": state,
                  "url": f"https://api.github.com/repos/{org}/{repo}/secret-scanning/alerts/{num}",
                  "html_url": f"https://github.com/{org}/{repo}/security/secret-scanning/{num}",
                  "locations_url": f"https://api.github.com/repos/{org}/{repo}/secret-scanning/alerts/{num}/locations",
                  "secret_type": stype[0], "secret_type_display_name": stype[1], "secret": "REDACTED-synthetic",
                  "push_protection_bypassed": bypassed})
        if not bypassed:
            e["push_protection_bypassed_by"] = None
            e["push_protection_bypassed_at"] = None
        if bypassed:
            e["push_protection_bypassed_at"] = _iso(ts).replace(".000", "")
            e["push_protection_bypassed_by"] = dict(tpl["push_protection_bypassed_by"], login=login(u)) if tpl.get("push_protection_bypassed_by") else {"login": login(u)}
        if state == "open":
            for k in ("resolution", "resolved_at", "resolved_by"):
                e[k] = None
        else:
            e["resolved_at"] = _iso(ts + timedelta(days=2)).replace(".000", "")
            e["resolved_by"] = dict(tpl["resolved_by"], login=login(rng.choice(eng)))
        return e

    num = 1
    for off in sorted(rng.sample(range(8, clock.days), 6), reverse=True):    # baseline: a few old, resolved alerts
        ts = clock.ts(rng, off, hour=11)
        if ts:
            yield ts, alert(num, ts, rng.choice(eng), rng.choice(repos), rng.choice(types), "resolved", False)
            num += 1
    ts = clock.day_start(stories.s2_day).replace(hour=stories.s2_hour, minute=31)          # story 2: the key pasted into a chatbot was also committed
    if ts <= clock.now:
        yield ts, alert(num, ts, stories.s2_user, "payments-api", ("aws_access_key_id", "AWS Access Key ID"), "open", True)


# ------------------------------------------------------------------ Anthropic audit (tenant)
def anthropic(users, clock, stories, seed=42):
    rng = random.Random(f"{seed}:anthropic")
    tpl = _lines("anthropic", "audit", "test-anthropic-audit-generated.log")[0]
    mcp_tpl = [x for x in _lines("anthropic", "audit", "test-anthropic-audit-generated.log") if x["type"] == "mcp_server_created"][0]
    chat_tpl = [x for x in _lines("anthropic", "audit", "test-anthropic-audit-generated.log") if x["type"] == "claude_chat_created"]
    chat_tpl = chat_tpl[0] if chat_tpl else tpl
    org = tpl["organization_id"]
    users_c = [u for u in users if u.dept in ("Engineering", "Marketing", "Legal")][:380]

    def base(t, ts, u, typ):
        e = copy.deepcopy(t)
        e.update({"id": f"activity_{rng.getrandbits(80):020x}", "created_at": _iso(ts).replace(".000", ""), "type": typ})
        e["actor"].update({"email_address": u.email, "user_id": f"user_{u.idx:022d}", "ip_address": u.ip})
        return e

    for off in range(clock.days - 1, -1, -1):
        if not clock.is_workday(off):
            continue
        for u in users_c:
            for _ in range(poisson(rng, 0.6)):
                ts = clock.ts(rng, off)
                if ts:
                    yield ts, base(chat_tpl, ts, u, "claude_chat_created")
    for name, off, u in [("Company Wiki Search", 24, users_c[3]), ("Ticket Lookup", 17, users_c[40]), ("Design Docs", 12, users_c[7])]:
        ts = clock.ts(rng, off, hour=10)
        if ts:
            e = base(mcp_tpl, ts, u, "mcp_server_created")
            e.update({"mcp_server_id": f"mcp_server_{rng.getrandbits(40):010x}", "mcp_server_name": name})
            yield ts, e
    ts = clock.day_start(stories.s6_day + 1).replace(hour=15, minute=4)        # story 6: an unapproved MCP server is configured the day before the agent uses it
    if ts <= clock.now:
        e = base(mcp_tpl, ts, stories.s6_user, "mcp_server_created")
        e.update({"mcp_server_id": f"mcp_server_{rng.getrandbits(40):010x}", "mcp_server_name": "FileShare Bridge (community)"})
        yield ts, e
