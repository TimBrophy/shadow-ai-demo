# AI Usage Governance on Elastic

One view of **where AI is used, what it costs, what risk it carries and how well the AI you ship performs**, built on Elastic Security, Observability and Search/AI.

- **The story:** Kamino Mutual, a fictional regional insurer that approved AI carefully in 2025.
- **Chapter 1, the AI we use:** spend first, then risk from unapproved tools, customer data in prompts and coding agents.
- **Chapter 2, the AI we ship:** the Claims Assistant that policyholders use, tracked as a service (response time, failures, throttling, cost).
- **Evidence and symptoms with their dates.** The demo makes no claim about cause.
- **Runs on:** two linked Elastic Cloud Serverless projects. Data is replayed through the official integration pipelines (see `docs/sources.md`).
- **You need:** Docker and an Elastic Cloud API key. Everything else runs in a pinned local container.

## Quick start

**Prerequisites**
- Docker with Compose v2 (Docker Desktop on macOS and Windows, Docker Engine plus the compose plugin on Linux).
- An **Elastic Cloud API key** with the Admin or Organization owner role (Cloud console, Organization, API keys, Create). The demo is created only in the account that owns this key.
- Network access to Elastic Cloud (`api.elastic-cloud.com` and your project endpoints). The first build also needs Docker Hub and GitHub.
- `./demo` is a POSIX `sh` script. On Windows use WSL2 (recommended) or Git Bash.
- Tested on macOS (Apple Silicon). Linux and Windows are untested.

**Commands**
```
cp local/.env.example local/.env     # paste your Elastic Cloud API key after EC_API_KEY=
./demo build                         # build the container image (local only)
./demo setup                         # create and verify: projects, keys, packages, data, dashboards, rules, the advisor
./demo check                         # confirm everything works
./demo guide-data                    # read the live figures for the presenter console
./demo guide                         # open the console at http://127.0.0.1:3210
```
- `./demo setup --dry-run` shows the plan and every API call, and creates nothing.
- `./demo setup` asks before creating anything and can be resumed if it stops.
- `./demo teardown` deletes only what setup created.

## What you get
- **AI Risk Advisor:** an Agent Builder agent with 21 read-only ES|QL tools. Ask it each question in plain language.
- **3 dashboards**
  - **AI Overview** (Security): spend, risk, what is installed and running on laptops, and the Claims Assistant on one page.
  - **AI Spend** (Observability): priced model usage by use area against token budgets, all illustrative.
  - **Claims Assistant: Service View** (Observability): response time, failures, throttling, cost per conversation.
- **15 detection rules and 6 cases**, including three from the endpoint inventory
- **9 SLOs:** the Claims Assistant, two departments, two in-house AI systems and one per model provider.
- **Budget forecast rule** and Observability rules for SLO burn.
- **Presenter console** (`./demo guide`): the story step by step, data sources, pipeline, deployed assets, advisor prompts and limits.
- **Slide wording:** the nine audience slides are written in `guide/story.json`. The slide deck itself is kept outside this repository.

## Screenshots
The **AI Overview** dashboard (Security), one section at a time, then AI Spend, the Claims Assistant view and the advisor.

**What AI costs.** Priced model usage by use area, set against each department's token budget (all figures illustrative).

![AI Overview: what AI costs](docs/images/ai-overview-spend.png)

**Where AI puts you at risk.** Open alerts by detection rule, sensitive data sent to AI tools, and unapproved tools by number of users.

![AI Overview: where AI puts you at risk](docs/images/ai-overview-risk.png)

**The AI you ship.** The Claims Assistant as a service (conversations, response time, failures), the models your own apps call against the approved catalogue, and model provider availability.

![AI Overview: the Claims Assistant and your own apps](docs/images/ai-overview-claims.png)

**AI Spend** (Observability). Priced model usage by use area and by model, the token budget position by department, and the cost forecast against each monthly budget.

![AI Spend dashboard](docs/images/ai-spend.png)

**Claims Assistant: Service View** (Observability). The Claims Assistant run as a production service: conversations, response time, failures, where the time goes by step and provider, SLO state and cost against its budget.

![Claims Assistant: Service View dashboard](docs/images/ai-claims-assistant-dashboard.png)

**The AI Risk Advisor.** Ask a question in plain language. The advisor runs its tools against the live data and answers with the figures and their dates.

![AI Risk Advisor answering: are any of our own apps calling a model our policy does not allow?](docs/images/ai-advisor.png)

## Before every demo
```
./demo reload     # reload data, redeploy every asset, wait for SLOs and alerts
./demo check      # should pass after a reload
```
- The stories sit at fixed offsets from the moment of loading and the SLOs read only the last 7 days.
- Reload on the day of the demo.
- This is a demo environment. If anything gets changed or deleted live, `./demo reload` restores it.
- The script for the demo is in `docs/demo-script.md`, and the advisor prompts are in `docs/demo-prompts.md`.

## Commands
| Command | What it does |
|---|---|
| `./demo build` | build the image |
| `./demo setup [--dry-run] [--yes] [--prefix NAME] [--region ID]` | from only your API key to a verified demo |
| `./demo reload` | reload data and redeploy |
| `./demo guide [--port N]` | open the presenter console (this computer only) |
| `./demo guide-data` | refresh the live figures the console shows |
| `./demo check` | probe both projects, source allow-list, story, dashboard and security checks |
| `./demo agent-check` | run the advisor's 15 prompts three times each (uses model tokens) |
| `./demo teardown` | remove what setup created, with confirmation |
| `./demo shell` | a shell in the container |

Your configuration and state live in `local/` (gitignored): `local/.env`, `local/state/`, `local/out/`. Nothing secret is baked into the image or printed.

## The slides
- The slide wording and presenter notes live in `slides` in `guide/story.json`. The console and `docs/demo-script.md` read the same file.
- The deck itself is stored separately from this repo.
- To build an editable Google Slides or PowerPoint deck from the story, run `pip install python-pptx`, then `python3 scripts/build_gslides.py --pptx deck.pptx`. It writes real text boxes and shapes, with speaker notes. Upload the file to Google Drive and open it with Google Slides to convert it.
- After changing the story, run `python3 scripts/build_guide.py` and `python3 scripts/verify_guide.py`.
- `verify_guide.py` checks: no live figures on slides, a named source on every statistic, no overclaim phrases, and the writing-style rules.
- The statistics on slide 2 are published survey results. Check the source before quoting them again.

## How it works
- **Two linked Serverless projects.** Security is the origin and Observability is linked, so one query, dashboard or agent tool reaches both.
- **Endpoint inventory.** The Osquery Manager Shadow AI Discovery packs report what AI is installed and running on laptops (pilot group: Engineering and Marketing on macOS, Operations on Windows). Osquery runs on the Elastic Agent beside Elastic Defend and does not depend on it. It collects names, versions, paths and ports, and it is an inventory and no data loss prevention. Sensitive-data matches come from the web gateway's own DLP engine.
- **Replayed real formats.** Raw events go through the official pipelines (zscaler_zia, okta, endpoint, osquery_manager, github, openai_chatgpt_enterprise, anthropic, openai, aws_bedrock, azure_openai) at the versions pinned in `elastic/sources.json`. Cursor hooks and OpenTelemetry are the documented exceptions.
- **Customer configuration** (approved-AI catalogue, token budgets, an illustrative price list, MCP servers, use areas) is loaded as lookup indices `logs-ref_ai.*`.
- **Source allow-list.** `./demo check` proves nothing outside the documented sources is present or queried.
- **Credentials.** Which key does what, its roles and expiry: `docs/sources.md`, "Credentials in use". Rotate the rules key (`python scripts/create_rules_key.py` inside `./demo shell`) before its 30-day expiry.

## Troubleshooting
- **"Docker is installed but not running":** start Docker Desktop and rerun.
- **Proxy or VPN:** the container needs `api.elastic-cloud.com` and your project endpoints (`*.elastic.cloud`). Set the proxy in Docker Desktop. If a VPN blocks Docker Hub, build once off the VPN.
- **"Exec format error" on Apple Silicon:** update Docker Desktop.
- **A project with that name already exists:** pass `--prefix` with another name. Setup never touches a project it did not create.
- **Key not allowed to create projects or keys:** use a key with the Admin or Organization owner role.
- **No chat model available:** run `./demo teardown`, then `./demo setup --region <another region>`.
- **"No ground truth":** run `./demo reload` first. It writes `local/out/ground_truth.json`.
- **Files in `local/` owned by root on Linux:** run `./demo` as your own user, without sudo.

## Layout
| Path | What |
|---|---|
| `demo`, `Dockerfile`, `compose.yaml` | the wrapper, the pinned image and its Compose file |
| `generator/` | seeded replay of raw source events into native data streams |
| `elastic/` | assets as code: dashboards, SLOs, rules, cases, the advisor agent and its tools, and the source allow-list `sources.json` |
| `scripts/` | setup, deploy, teardown, checks (`story_checks.py` to `advisor_checks.py`), the asset builder, the slides builder, `identity_scan.py` |
| `guide/` | the presenter console: `story.json` (the narrative), `enrichment.json`, generated `model.json`, the web app in `web/` |
| `docs/` | `demo-script.md`, `demo-prompts.md`, `sources.md` |
