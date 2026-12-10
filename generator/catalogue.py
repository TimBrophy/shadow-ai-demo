"""AI tool catalogue: CUSTOMER-SUPPLIED CONFIGURATION (not a data source).

In a real deployment the customer maintains this list (which AI tools exist, who made them, where the vendor or model
originates, whether the tool is approved, and a risk tier). It is loaded as the lookup index `logs-ref_ai.catalogue`.
Jurisdiction here means vendor/model origin for data-residency and policy purposes. It is not a judgment on any model.

Unapproved/shadow entries use FICTIONAL product names so no real product is singled out.
serverip values come from the public GeoIP test ranges, so the real pipeline's GeoIP step resolves a plausible country.
"""
from dataclasses import dataclass, field

# Customer data-residency policy (CUSTOMER CONFIGURATION): origins whose use needs a residency review. A policy attribute, not a judgment on any model.
JURISDICTION_POLICY = {"CN": "restricted"}

# GeoIP test-database addresses (resolve in the real Zscaler pipeline)
IP_US, IP_GB, IP_SE, IP_CN, IP_JP = "216.160.83.56", "81.2.69.144", "89.160.20.112", "175.16.199.1", "202.196.224.0"


@dataclass(frozen=True)
class Tool:
    id: str
    name: str
    vendor: str
    kind: str               # assistant | coding | writing | image | api | local_runtime | search
    domains: tuple
    approved: str           # yes | no | conditional
    jurisdiction: str       # ISO country of vendor / model origin
    risk_tier: str          # low | medium | high
    hosting: str            # saas | hosted_api | local
    serverip: str = IP_US
    weight: float = 1.0     # relative popularity for baseline traffic
    zscaler_app: str = ""   # the SASE's own app label (free text)


T = Tool
CATALOGUE = [
    # mainstream commercial assistants and coding tools (approved baseline)
    T("chatgpt-ent", "ChatGPT Enterprise", "OpenAI", "assistant", ("chatgpt.com", "chat.openai.com"), "yes", "US", "low", "saas", IP_US, 10, "ChatGPT"),
    T("openai-api", "OpenAI API", "OpenAI", "api", ("api.openai.com",), "yes", "US", "low", "hosted_api", IP_US, 4, "OpenAI API"),
    T("claude", "Claude", "Anthropic", "assistant", ("claude.ai",), "yes", "US", "low", "saas", IP_US, 7, "Claude"),
    T("claude-api", "Anthropic API", "Anthropic", "api", ("api.anthropic.com",), "yes", "US", "low", "hosted_api", IP_US, 3, "Anthropic API"),
    T("copilot-web", "Microsoft Copilot", "Microsoft", "assistant", ("copilot.microsoft.com",), "yes", "US", "low", "saas", IP_US, 6, "Microsoft Copilot"),
    T("gh-copilot", "GitHub Copilot", "GitHub", "coding", ("api.githubcopilot.com", "copilot-proxy.githubusercontent.com"), "yes", "US", "low", "saas", IP_US, 6, "GitHub Copilot"),
    T("cursor", "Cursor", "Anysphere", "coding", ("api2.cursor.sh", "cursor.com"), "yes", "US", "medium", "saas", IP_US, 5, "Cursor"),
    T("gemini", "Gemini", "Google", "assistant", ("gemini.google.com",), "conditional", "US", "medium", "saas", IP_US, 4, "Google Gemini"),
    T("perplexity", "Perplexity", "Perplexity AI", "search", ("www.perplexity.ai",), "conditional", "US", "medium", "saas", IP_US, 3, "Perplexity"),
    T("mistral", "Le Chat", "Mistral AI", "assistant", ("chat.mistral.ai", "api.mistral.ai"), "conditional", "FR", "low", "saas", IP_GB, 2, "Mistral"),
    # open-weight models via third-party hosts (jurisdiction depends on host)
    T("together", "Open-weight model host A", "Together AI", "api", ("api.together.xyz",), "conditional", "US", "medium", "hosted_api", IP_US, 1, "Together AI"),
    T("hf-inf", "Open-weight model host B", "Hugging Face", "api", ("api-inference.huggingface.co",), "conditional", "US", "medium", "hosted_api", IP_US, 1, "Hugging Face"),
    # Chinese-origin open-weight models, hosted APIs and chat (data-residency / jurisdiction policy)
    T("deepseek", "DeepSeek", "DeepSeek", "assistant", ("chat.deepseek.com", "api.deepseek.com"), "no", "CN", "high", "hosted_api", IP_CN, 1, "DeepSeek"),
    T("qwen", "Qwen", "Alibaba Cloud", "api", ("dashscope.aliyuncs.com", "chat.qwen.ai"), "no", "CN", "high", "hosted_api", IP_CN, 1, "Qwen"),
    T("kimi", "Kimi", "Moonshot AI", "assistant", ("www.kimi.com", "api.moonshot.cn"), "no", "CN", "high", "hosted_api", IP_CN, 0.6, "Kimi"),
    T("glm", "GLM", "Zhipu AI", "api", ("open.bigmodel.cn", "chat.z.ai"), "no", "CN", "high", "hosted_api", IP_CN, 0.6, "GLM"),
    # fictional unapproved shadow tools
    T("inkwell", "Inkwell AI", "Inkwell Labs", "writing", ("app.inkwellai.io", "api.inkwellai.io"), "no", "US", "medium", "saas", IP_US, 0.0, "Inkwell AI"),
    T("chatterly", "Chatterly", "Chatterly Inc", "assistant", ("chat.chatterly.app",), "no", "US", "high", "saas", IP_US, 0.0, "Chatterly"),
    T("pixelmuse", "PixelMuse", "PixelMuse GmbH", "image", ("studio.pixelmuse.ai",), "no", "DE", "medium", "saas", IP_SE, 0.0, "PixelMuse"),
    # model hosts behind the customer-facing assistant (sanctioned, company-owned accounts; the traffic is server-side, so no SASE baseline)
    T("bedrock", "Amazon Bedrock", "Amazon Web Services", "api", ("bedrock-runtime.eu-central-1.amazonaws.com",), "yes", "US", "low", "hosted_api", IP_US, 0.0, "Amazon Bedrock"),
    T("azure-openai", "Azure OpenAI", "Microsoft", "api", ("kamino-openai.openai.azure.com",), "yes", "US", "low", "hosted_api", IP_US, 0.0, "Azure OpenAI"),
    # local runtime download sites (a local runtime has no network destination except model hubs)
    T("ollama", "Ollama (local runtime)", "Ollama", "local_runtime", ("ollama.com", "registry.ollama.ai"), "conditional", "US", "medium", "local", IP_US, 0.0, "Ollama"),
]
BY_ID = {t.id: t for t in CATALOGUE}

APPROVED_BASELINE = [t for t in CATALOGUE if t.approved in ("yes", "conditional") and t.weight > 0]

# per-department monthly token/cost budgets (CUSTOMER CONFIGURATION, loaded as `logs-ref_ai.budgets`).
# USD budgets = token budget x ~$3.45 per 1M tokens (blended illustrative price, see PRICING) so token and cost views agree.
# Scale (2026-12-10): an AI-forward company of about 2,000 staff, about $500k of priced model usage a month. Coding is sized from Anthropic's published
# Claude Code average of $150 to $250 per developer per month (600 engineers); the other areas follow the same order of magnitude. Illustrative, see docs/sources.md.
BUDGETS = {
    "Engineering": {"tokens": 56_700_000_000, "usd": 195615.0},
    "Sales": {"tokens": 7_200_000_000, "usd": 24840.0},
    "Support": {"tokens": 15_600_000_000, "usd": 53820.0},
    "Operations": {"tokens": 4_500_000_000, "usd": 15500.0},
    "Marketing": {"tokens": 8_400_000_000, "usd": 28980.0},
    "Finance": {"tokens": 2_400_000_000, "usd": 8280.0},
    "HR": {"tokens": 1_500_000_000, "usd": 5160.0},
    "Legal": {"tokens": 1_800_000_000, "usd": 6240.0},
    "Digital Business": {"tokens": 7_200_000_000, "usd": 24840.0},
}

# Department -> relative AI propensity (requests per user per working day, baseline)
DEPT_RATE = {"Engineering": 5.0, "Marketing": 3.0, "Support": 2.5, "Sales": 2.0, "Operations": 1.2,
             "Finance": 1.0, "HR": 0.8, "Legal": 0.8, "Digital Business": 3.0}


def catalogue_docs():
    """Documents for the lookup index logs-ref_ai.catalogue (one row per domain, so LOOKUP JOIN can key on domain)."""
    for t in CATALOGUE:
        for d in t.domains:
            yield {"domain": d, "tool_id": t.id, "tool_name": t.name, "vendor": t.vendor, "kind": t.kind,
                   "approved": t.approved, "jurisdiction": t.jurisdiction, "risk_tier": t.risk_tier, "hosting": t.hosting,
                   "jurisdiction_policy": JURISDICTION_POLICY.get(t.jurisdiction, "allowed")}


def project_id(dept: str) -> str:
    """OpenAI organisation project id used for a department (the usage API only returns ids)."""
    return f"proj_{dept.lower().replace(' ', '_')}"


# Cost budget for an AI system the company serves (CUSTOMER CONFIGURATION, same lookup). Keyed by the application service name, which is the `asset_id` of the priced usage
# (see `use_areas`). Illustrative: set a little above the Claims Assistant's priced usage of the trailing 30 days, so it is near its boundary and not over it.
AI_SYSTEM_BUDGETS = {"claims-assistant": {"department": "Claims Assistant", "owner": "Digital Business", "usd": 262500.0}}   # owner: the accountable department (Digital Business, led by the Head of Digital in the story)


def budget_docs():
    """`logs-ref_ai.budgets`: customer configuration mapping provider project -> department -> budget (evaluated over a trailing 30 days), plus cost budgets for served AI systems."""
    for dept, b in BUDGETS.items():
        yield {"project_id": project_id(dept), "department": dept, "monthly_token_budget": b["tokens"],
               "monthly_cost_budget_usd": b["usd"]}
    for asset_id, b in AI_SYSTEM_BUDGETS.items():
        yield {"project_id": asset_id, "department": b["department"], "owner": b["owner"], "monthly_cost_budget_usd": b["usd"]}


if __name__ == "__main__":
    print(len(CATALOGUE), "tools,", sum(len(t.domains) for t in CATALOGUE), "domains")
    print("approved:", sum(t.approved == "yes" for t in CATALOGUE), "conditional:", sum(t.approved == "conditional" for t in CATALOGUE),
          "no:", sum(t.approved == "no" for t in CATALOGUE))
    assert sum(b["tokens"] > 0 for b in BUDGETS.values()) == 9


# Illustrative USD per 1M tokens (input, output). CUSTOMER CONFIGURATION (`logs-ref_ai.pricing`): real contracts differ. The OpenAI
# usage API returns token counts only, so cost has to be derived from a price list the customer maintains.
PRICING = {"gpt-4o": (2.50, 10.00), "gpt-4.1": (2.00, 8.00), "gpt-4o-mini": (0.15, 0.60), "o3-mini": (1.10, 4.40),
           "anthropic.claude-3-5-sonnet-20240620-v1:0": (3.00, 15.00), "gpt-35-turbo": (0.50, 1.50),
           "gpt-chat-pilot": (2.50, 10.00), "deepseek-chat": (0.30, 1.10)}  # the hosted model one in-house app calls (S9); priced below the frontier models above


def pricing_docs():
    for model, (i, o) in PRICING.items():
        yield {"model": model, "usd_per_1m_input": i, "usd_per_1m_output": o}


# Approved MCP servers (CUSTOMER CONFIGURATION, loaded as `logs-ref_ai.mcp_servers`): names exactly as the tenant audit log records them. A server
# that is not listed is "not on the approved list". Used by the cross-lane rule that joins the coding-agent lane to the tenant audit.
APPROVED_MCP_SERVERS = ["Company Wiki Search", "Ticket Lookup", "Design Docs"]


def mcp_server_docs():
    for name in APPROVED_MCP_SERVERS:
        yield {"mcp_server": name, "approved": "yes", "owner": "Platform Engineering"}


# Use areas and AI systems (CUSTOMER CONFIGURATION, loaded as `logs-ref_ai.use_areas`): which of the company's ways of using AI an asset belongs to. `asset_id` is whatever
# the data carries: a provider project id or an application service name.
CODING, PRODUCTIVITY, CUSTOMER_FACING, OPERATIONS = ("Product development and coding", "Productivity", "Customer-facing AI applications", "AI for operations")
USE_AREAS = [
    # provider projects (token usage)
    ("proj_engineering", "provider_project", CODING), ("proj_operations", "provider_project", OPERATIONS),
    ("proj_support", "provider_project", PRODUCTIVITY), ("proj_sales", "provider_project", PRODUCTIVITY), ("proj_marketing", "provider_project", PRODUCTIVITY),
    ("proj_finance", "provider_project", PRODUCTIVITY), ("proj_hr", "provider_project", PRODUCTIVITY), ("proj_legal", "provider_project", PRODUCTIVITY), ("proj_digital_business", "provider_project", CODING),
    # AI systems the company builds or serves (application services)
    ("claims-assistant", "ai_system", CUSTOMER_FACING),
    ("support-assistant", "ai_system", PRODUCTIVITY),
    ("ops-automation-agent", "ai_system", OPERATIONS),
]


def use_area_docs():
    for asset_id, kind, area in USE_AREAS:
        yield {"asset_id": asset_id, "asset_kind": kind, "use_area": area}
