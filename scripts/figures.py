#!/usr/bin/env python3
"""C14 stable-figure probe: the figures a rehearsed script quotes, measured from the LIVE data with ES|QL.
Prints JSON. Compare runs made at different `generator.run --now` values: the values must be identical.
  S3 token % of budget (Operations) and cost %; Inkwell users per RELATIVE 7-day period.
Relative periods are anchored on the load clock stored in out/ground_truth.json, not on the calendar."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from generator import home  # noqa: E402
from scripts._q import run  # noqa: E402

anchor = json.loads((home.OUT / "ground_truth.json").read_text())["now"]
A = f'TO_DATETIME("{anchor}")'
out = {"load_clock": anchor}
r = run("observability", '''FROM logs-openai.completions-default | EVAL project_id=openai.base.project_id | LOOKUP JOIN logs-ref_ai.budgets ON project_id
| STATS used=SUM(openai.base.usage_tokens), budget=MAX(monthly_token_budget) BY department | EVAL pct=ROUND(100.0*used/budget,2) | KEEP department, pct | SORT department''', 20)
out["token_pct_of_budget"] = {x[0]: x[1] for x in r["rows"]}
r = run("observability", '''FROM logs-openai.completions-default | EVAL model=openai.base.model | LOOKUP JOIN logs-ref_ai.pricing ON model
| EVAL cost=openai.completions.input_tokens/1000000.0*usd_per_1m_input+openai.completions.output_tokens/1000000.0*usd_per_1m_output
| STATS cost_usd=SUM(cost) BY project_id=openai.base.project_id | LOOKUP JOIN logs-ref_ai.budgets ON project_id
| EVAL pct=ROUND(100.0*cost_usd/monthly_cost_budget_usd,2) | KEEP department, pct | SORT department''', 20)
out["cost_pct_of_budget"] = {x[0]: x[1] for x in r["rows"]}
r = run("security", f'''FROM logs-zscaler_zia.web-default | EVAL domain=destination.domain | LOOKUP JOIN logs-ref_ai.catalogue ON domain | WHERE tool_id=="inkwell"
| EVAL days_ago=DATE_DIFF("day", DATE_TRUNC(1 day, @timestamp), DATE_TRUNC(1 day, {A})), period=days_ago/7
| STATS users=COUNT_DISTINCT(user.email) BY period | SORT period''', 20)
out["inkwell_users_by_7day_period_ago"] = {f"p{int(x[1])}": x[0] for x in r["rows"]}
print(json.dumps(out, indent=1, sort_keys=True))
