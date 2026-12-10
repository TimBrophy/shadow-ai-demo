<!-- Generated from guide/story.json by scripts/build_guide.py. Edit the story, not this file. -->

# Demo cheat sheet: Demo environment: a regional insurer

This is the printable form of the presenter console (`./demo guide`). The slides carry no live figures. The console's Live demo tab shows the live figures; here a figure appears as a label in angle quotes, so this page can never show a stale number.

**A regional insurer.** A regional insurer with about 2,000 staff. It is regulated, and its board asks what could go wrong before it asks what could be gained. Enterprise ChatGPT for staff, an enterprise Anthropic account for the analytics team, Cursor for IT development, and a Claims Assistant that policyholders use, built in-house on Amazon Bedrock and Azure OpenAI. Cast: The CFO (AI cost), the CISO (risk) and the Head of Digital (the Claims Assistant). The approvals were careful, and usage has since grown beyond the list of approved tools.

**Tone:** Talk about what Elastic does. Never name or compare other vendors.

## Before you present

1. Reload on the day, so the stories sit at the right offsets from the moment of loading: `./demo reload` (or `./demo setup` for a new environment). Wait a couple of minutes for the Observability alerts to appear. `./demo reload`
2. Check everything returns data. `./demo check`
3. Reload already refreshed the console's links and figures. Once the alerts have appeared, refresh them again so the alert counts are current, then open the AI Overview and the Claims Assistant: Service View in Kibana and confirm every tile shows a value. `./demo guide-data`

**Presenter rule.** The AI Risk Advisor is read-only because its instructions say so. Its role does not enforce that: the platform gives every Agent Builder agent generic API tools that cannot be removed, and you present as an admin. Never ask it to change, close, delete or create anything, and never ask it about its tools or APIs. Use only the prompts in this guide.

---

## The slides (about eight minutes)

### 1. Take control of AI use and token consumption across the enterprise

*AI use across the enterprise*

One view of AI use across security and observability telemetry. Shown on a synthetic environment modelled on a regional insurer, so every figure is illustrative.

**Notes:**
- Open with the audience's problem and keep the company story for the agenda slide.
- Say once that the environment is synthetic and modelled on a regional insurer. After that talk about the CFO, the CISO and your AI estate.

---

### 2. Most companies now use enterprise AI, and a large share of that use sits outside what IT approved

*Where companies are today*

88% of organisations use AI in at least one business function. Companies buy enterprise subscriptions, build their own assistants and let developers use coding agents, and the board's three questions follow.

- **Where is AI in use?**: The tools staff use and the apps the company builds 48% of employees say they use AI tools their employer has not approved. (Censuswide survey of 2,001 UK and US employees for TrustedTech, March 2026)
- **What does it cost?**: The model usage behind the tools staff use and the apps the company builds About one in five organisations say AI operating costs, token costs included, have limited their use of AI. (McKinsey, The state of AI in 2026)
- **Does it work?**: The speed and reliability of the AI that customers rely on 51% of organisations have seen at least one negative outcome from AI, most often inaccurate output. (McKinsey, The state of AI in 2025)

**Notes:**
- This slide is about the audience's own company. The example insurer is introduced on the agenda slide, just before the demo. Ask the room which of the three questions their board asks first, and whether the statistics match what they see.
- Sources are on the slide: McKinsey's 2025 survey for the 88% and the 51%, and a March 2026 Censuswide survey of 2,001 UK and US employees for the 48%. The one-in-five on AI operating costs is from McKinsey's 2026 published summary.
- If asked for more: IBM's Cost of a Data Breach 2026 (with Ponemon) puts the global average breach at $4.99M, up 12%. Press coverage of the same report puts shadow AI in 43% of breaches, up from 20% in 2025. Check the report itself before quoting the shadow AI figures.

---

### 3. AI use shows up in two kinds of telemetry that normally sit apart

*Two worlds of telemetry*

- **Security telemetry**: Answers who is using which tool and what data left; Web gateway logs; Sign-in logs; Laptop security events; Code repository alerts; Laptop AI inventory
- **Observability telemetry**: Answers whether an app is fast, failing or costing more than planned; Activity records from the apps the company builds; Usage from cloud AI services; Response time and errors

AI use spans both. A model call made by an app is a security fact and an operations fact at the same time, so each team sees half of it. A third ingredient sits in yet another place: the company's own records, such as the approved-tools list, token budgets and the price list. The demo's first question starts there.

**Notes:**
- Each team already has tools for its own world.
- Every AI call is made by a person or an app, over a network, to a model that has a cost.

---

### 4. Seeing it today takes a separate tool for each view

*Today*

- **Web and SaaS control (CASB)**: Shows which AI sites and apps staff reach
- **Data loss prevention (DLP)**: Flags sensitive data on its way out
- **Cost management (FinOps)**: Tracks what AI costs
- **Security monitoring (SIEM)**: Collects security events and alerts
- **Application monitoring (APM)**: Shows how the apps the company builds perform

Each has its own data and its own screen. A question that crosses two of them becomes a project: several teams, exported spreadsheets and weeks of elapsed time.

**Notes:**
- These are categories and the room will name their own products.
- The gap is the questions that cross categories. Remember this by-hand cost; the demo closes on it.

---

### 5. One layer takes in security, application and company data and powers every view

*One layer*

- **Where the data comes from**: Security sources (Web gateway, Sign-in, Laptop security, Code repositories, Coding agents, Enterprise AI accounts, Laptop AI inventory); Observability sources (Apps the company builds, Cloud AI services); The company's own records (Approved tools, Budgets, Prices)
- **How it arrives**: Ready-made Elastic integrations for most sources, OpenTelemetry for the apps, A small custom build for the two exceptions
- **One layer**: Records are tidied into standard fields, Combined with the company's knowledge base
- **What it powers**: Dashboards, Detection rules and cases, SLOs, The AI Risk Advisor, answering plain-language questions

The same platform holds the security view and the application view, so joining them needs no second product.

The company's lists sit beside the telemetry as data, so a policy or cost question is a query.

**Notes:**
- Most sources are ready-made Elastic integrations. The console's Data sources tab lists every source, with the two custom ones marked.
- The demo runs on two linked projects, one for each world, searched together.

---

### 6. The question only a unified view can answer

*One question*

> Are any of our own apps calling a model our policy does not allow, and what does it cost us?

- **Security**: Knows the policy: which models are approved, and the policy for each vendor's origin.
- **Observability**: Sees the calls: which app calls which model, and how often.
- **Finance**: Prices the calls: what that model use costs, from an illustrative price list.

**Notes:**
- Pause and let the audience try to answer it for their own company.
- Leave it unanswered. The demo ends on it.

---

### 7. Most of what you saw runs on your Elastic subscription as it is

*Coverage*

- **Ready to use**: The integrations, detection rules, SLOs and AI Risk Advisor are standard assets. One integration is pre-release
- **A small build**: Coding-agent activity uses a custom setup and a published pattern
- **From your company**: Your approved-tools list, your budgets and what each AI is used for

Not covered: consumer tools on personal devices and apps nobody has instrumented.

**Notes:**
- Say this early. The audience will ask whether it works with their stack. Cursor is the only coding agent covered, so name no other tool.
- The demo data is replayed through the real entry points, and through the integration pipelines where one exists. Every source and its limits are documented in the console's Data sources tab. Prompt text is held only where a source sends it, and the demo shows counts only.

---

### 8. What we will show you

*The demo*

The worked example is a synthetic regulated insurer with about 2,000 staff that built a Claims Assistant for its policyholders.

- **How people use AI**; AI Overview. Gain: You see what AI usage costs, and the tools and data exposure nobody approved.
- **What the AI we ship is doing**; Claims Assistant: Service View. Gain: The AI you ship is run like any other production service, with response time, failure rate and cost per conversation.
- **The join**; AI Overview, the table of models our apps call. Gain: A question that crosses security, operations and finance is answered from one table.

Every dollar figure is priced from token counts with an illustrative price list.

**Notes:**
- Introduce the advisor first: it is the way into every step. Step 1 is about two minutes: the cost question, then the exposure question.
- Step 2 is about two minutes: the Claims Assistant question, then the APM view and the SLOs.
- Step 3 is about two minutes: the unapproved-model question. Keep the coding-agent and token-budget questions for follow-up.

---

### 9. Where does AI show up in your company?

*Next step*

- **Your AI estate**: Which AI tools and AI-built apps does your company run today, and who could list them all?
- **Your cost answer**: Who answers when the board asks what AI costs, and what does that answer rest on?
- **Your first signal**: If one of your apps started calling a model your policy does not allow, which team would see it first?

A first step: a short working session to map one business unit's AI sources, its approved-tools list and who owns the cost. It yields a map of that unit's AI estate and the gaps in it.

**Notes:**
- Use the answers to choose what to show next.
- Promise no timelines, prices or outcomes.

---

## The live demo (in this order)

### Demo 1. AI usage has a cost, and it spreads across projects, apps and teams with no single view

*Step 1: what AI usage costs (finance and security views)*

**Figures:** Priced model usage, 30 days (illustrative); Priced usage: product development and coding; Priced usage: AI for operations; Departments over their token budget

Every dollar figure is priced from token counts with an illustrative price list. The Claims Assistant is part of the total.

**Ask the advisor (K1):** "What does our AI usage cost, and where does it go?"

**Then show:** **AI Overview**; **AI Spend**

**Notes:**
- Call every dollar figure illustrative each time you say it.
- The Claims Assistant is one of the use areas inside the total, so do not add its cost to it.
- Not shown: cloud bills, seat licences, AI used to run operations.

**A good answer contains:**
- The total and its split by use area, called illustrative
- The Claims Assistant cost called illustrative
- What is not shown

---

### Demo 2. Staff use unapproved tools, paste customer data into prompts and run coding agents

*Step 1: how people use AI (finance and security views)*

**Figures:** Users on tools the data-residency policy restricts; Support users who pasted customer data into prompts; Users running local model runtimes; Alerts raised

‹Detection rules› detection rules raised ‹Alerts raised› alerts, grouped into ‹Cases› cases with the evidence attached.

**Ask the advisor (K2):** "Where are we exposed to AI risk through how our people use it?"

**Then show:** **AI Overview**; **Cases**

**Notes:**
- The platform counts matches and does not show prompt content.
- For coding agents it sees behaviour and no prompts.
- The laptop section of AI Overview adds what is installed and running on the pilot laptops. It is an inventory of what is present on the laptops, shown by names and counts.

**A good answer contains:**
- Unapproved tools, sensitive data, jurisdiction, agents and spend all covered
- The window stated
- Counts only, with no content shown

---

### Demo 3. Policyholders rely on the Claims Assistant, so we track its speed, errors and cost

*Step 2: the AI we ship (observability view)*

On ‹Day of the Claims Assistant slowdown› calls to one model provider were throttled for part of the working day.

**Figures:** p95 response time outside the slowdown (seconds); p95 response time in the eight hours of the slowdown (seconds); Conversations that failed in the eight hours of the slowdown; Model calls throttled (HTTP 429) during the slowdown; Slowest step during the slowdown; Illustrative model cost per conversation

**Ask the advisor (K5):** "How is the Claims Assistant performing, and what is slowing it down?"

**Then show:** **Claims Assistant: Service View**; **APM service**; **SLOs**

**Notes:**
- Report symptoms with dates and leave cause out.
- In the APM trace view, split retrieval time from model time.
- The data is replayed, so it shows what the platform can surface and says nothing about how often it happens.

**A good answer contains:**
- The slowest day and its p95
- Failures and throttled calls by provider
- Symptoms with dates, no cause

**Watch out:** The Claims Assistant view shows the eight hours of the slowdown and the advisor reports whole days, so its numbers for the incident day are lower. The SLOs read the last 7 days, so they show VIOLATED. Over 30 days the same definitions dilute the incident, which is why the hourly charts matter.

---

### Demo 4. Is any of our own software calling a model our policy does not allow, and what does it cost?

*Step 3: the join*

**Ask the advisor (K6):** "Is any of our own software calling an unapproved model, and what does it cost?"

**Then show:** **AI Overview (Models the company's own apps call, against the approved catalogue)**

**Notes:**
- Return to the question on the one-question slide. The app activity comes from the Observability data, the policy from the approved-tools list and the cost from the illustrative price list, in one table.
- Show the table of models the company's own apps call, unapproved first, with its illustrative cost column, then the AI model drift rule among the Observability alerts. The Claims Assistant's own priced cost sits on its Service View; its row here has no price and shows a null cost.
- The cost figure is small and illustrative. The point is that the use of an unapproved model can be priced at all, next to its policy, from one table. Close on the by-hand line from the fourth slide: that answer took one question here.

**A good answer contains:**
- support-assistant called deepseek-chat, which is not approved and has a restricted policy, alongside its approved model
- An illustrative cost for each model on the price list, called illustrative

---

## If they ask

| If they ask... | Ask the advisor | Show | Note |
|---|---|---|---|
| Who is over their AI budget? (CFO) | K4 | **AI Overview (token budget table)** | Operations reached ‹Operations tokens as a share of its monthly budget (seeded by the generator)› of its monthly token budget in one weekend; every other department is under. |
| What are the coding agents doing? (CISO) | K3 | **AI Overview (MCP table)**; **Cases** | By design the coding-agent audit records behaviour and no prompts. |

## Limits to state openly (when relevant)

- Coding agents: Cursor only, and only the hook events the vendor exposes. No prompt or intent visibility.
- Personal accounts are invisible: enterprise tenants only. The provider lanes see only accounts the company owns.
- The laptop AI inventory (Osquery) covers the pilot laptops only and reports names, versions, paths and ports. It shows what is present. It is no proof of use and no data loss prevention.
- Sensitive-data matches come from the web gateway's own data loss prevention engine. The platform correlates and alerts on them and does not perform the matching itself.
- The hooks configuration is read only when Cursor starts.
- LLM observability and the GenAI conventions (OpenTelemetry) are tech preview or in development; they see only applications you instrument.
- Data is replayed through real pipelines and there is no live feed. The Bedrock and Azure OpenAI sources have not run against real tenants.
- openai_chatgpt_enterprise is a pre-1.0 package. Catalogue, budgets, price list and use areas are customer configuration and illustrative here.
- Every figure is generator-chosen by construction, so the demo shows what the platform can detect and says nothing about how often it happens.
- The Claims Assistant slowdown is shown as symptoms with times. The data does not say why it happened.

## If something goes wrong

- The advisor says something unexpected: do not argue with it live. Show the screen that backs the topic and run the advisor checks afterwards.
- The advisor is slow or fails: carry on from the screens. Every part has its screen.
- A panel is empty: re-run `./demo reload`, wait a couple of minutes, refresh. A figure here that differs from the screen: the screen is right.
