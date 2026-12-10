"""Custom HTML panels (Kibana `custom_content`) and collapsible sections for the AI Overview.

A custom panel is an HTML and CSS template plus at most one ES|QL query. The template sees `rows` (one object per result row, `row["col"].value`,
`row["col"].pct` as a percentage of the column maximum). The renderer is sandboxed: no JavaScript, no links, no external fonts or images. The static panels below use a trivial
query so that they take the same rendering path as the data panels. Colours come from Kibana's `--cc-*` variables so the panels follow
light and dark mode; the hero is branded on purpose and paints its own background.

Sections are collapsible groups inside the dashboard (Dashboards API, Kibana 9.4 and later): {"title", "collapsed", "grid": {"y"}, "panels": [...]}.
Panel coordinates inside a section are relative to the section. A section's own y is the running total of the sections above it plus one row each."""

HERO = """<style>
.k{font-family:var(--cc-font-family);height:100%;box-sizing:border-box;display:flex;align-items:center;gap:28px;padding:16px 28px;border-radius:10px;
background:linear-gradient(110deg,#0B64DD 0%,#1B4DB3 62%,#12295F 100%);color:#fff}
.k h1{margin:0;font-size:26px;line-height:1.15;font-weight:800}.k p{margin:6px 0 0;font-size:14px;line-height:1.4;opacity:.92;max-width:520px}
.k .ch{display:flex;gap:14px;margin-left:auto}.k .c{background:rgba(255,255,255,.14);border-left:5px solid #48EFCF;border-radius:10px;padding:12px 16px;width:250px}
.k .c.s{border-left-color:#FEC514}.k .c b{display:block;font-size:16px}.k .c span{display:block;font-size:12.5px;line-height:1.4;opacity:.92;margin-top:4px}
</style>
<div class="k"><div><h1>AI across the company</h1><p>One view of where AI is used, what it costs, the risk it carries and how well the AI the company ships performs.</p></div>
<div class="ch"><div class="c"><b>The AI we use</b><span>Spend first, then the risk from unapproved tools, customer data in prompts and coding agents.</span></div>
<div class="c s"><b>The AI we ship</b><span>The Claims Assistant that policyholders use, run as a service: speed, failures and cost.</span></div></div></div>"""


def strip(text, accent="#48EFCF"):
    """A one-sentence reading guide at the top of a section."""
    return ("<style>.n{font-family:var(--cc-font-family);height:100%;box-sizing:border-box;display:flex;align-items:center;padding:6px 16px;"
            f"border-left:5px solid {accent};background:var(--cc-color-surface);color:var(--cc-color-text);border-radius:8px;font-size:13.5px;line-height:1.45}}</style>"
            f"<div class=\"n\">{text}</div>")


STRIP_COST = strip("Model usage priced with an illustrative price list, set against each team's token budget. "
                   "The forecast scales the last 7 days to 30 days and shows which budgets the current pace would reach. "
                   "Cloud-platform bills, seat licences and AI used to run operations are not in this data.")
STRIP_RISK = strip("Risk from how people use AI: which tools, what sensitive data goes into them, where it goes and what coding agents do. "
                   "The platform counts matches and shows no prompt content.")
STRIP_ENDPOINT = strip("AI installed and running on laptops, from the Shadow AI Discovery packs of the Osquery Manager integration, assigned to the pilot group. "
                       "The packs collect names, versions, paths and ports only. They do not read file contents or prompts, and they are an inventory, not data loss prevention.", "#0B64DD")
STRIP_SHIP = strip("The Claims Assistant that policyholders use, tracked as a service. The platform reports symptoms with their dates and makes no claim about cause. "
                   "The SLO table shows the availability of each model provider.", "#FEC514")

READ_ME = """<style>
.h{font-family:var(--cc-font-family);color:var(--cc-color-text);font-size:13.5px;line-height:1.5;padding:4px 10px}.h ul{margin:0;padding-left:18px}.h li{margin:4px 0}
</style>
<div class="h"><ul>
<li>Model cost is token counts multiplied by an illustrative price list, so every dollar figure here is illustrative. The Claims Assistant is part of the total, so its cost is never added to it.</li>
<li>Counts of sensitive-data matches come from the web gateway's own DLP. This dashboard shows how many, never what matched.</li>
<li>Coding-agent activity covers Cursor only, as behaviour. Prompts are not captured.</li>
<li>Consumer tools on personal devices and apps nobody has instrumented are not seen.</li>
<li>Reload the data before each demo. The windows are relative to the load time.</li></ul></div>"""

# One row per detection rule that has open alerts: a risk badge, the rule, a bar for the alert count.
RISK_QUERY = ("FROM .alerts-security.alerts-* | WHERE kibana.alert.rule.name LIKE \"Shadow AI*\" AND kibana.alert.workflow_status == \"open\" "
              "| STATS alerts = COUNT(*), risk = MAX(kibana.alert.risk_score) BY rule = kibana.alert.rule.name | SORT risk DESC, alerts DESC | LIMIT 14")
RISK = """<style>
.s{font-family:var(--cc-font-family);color:var(--cc-color-text);padding:2px 8px;font-size:12.5px}
.s .r{display:grid;grid-template-columns:62px 1fr 110px 28px;gap:10px;align-items:center;padding:5px 0;border-top:1px solid var(--cc-color-border)}.s .r:first-child{border-top:0}
.s .b{font-size:10.5px;font-weight:700;text-transform:uppercase;letter-spacing:.04em;border-radius:999px;padding:2px 0;text-align:center;color:#fff}
.s .b.c{background:var(--cc-color-danger)}.s .b.h{background:#E7664C}.s .b.m{background:#C99700}.s .b.l{background:var(--cc-color-primary)}
.s .t{height:7px;border-radius:4px;background:var(--cc-color-border);overflow:hidden}.s .t i{display:block;height:100%;background:var(--cc-color-primary)}
.s .n{text-align:right;font-weight:700}.s .e{opacity:.7;padding:12px 0}
</style>
<div class="s">
{% if rows.size == 0 %}<div class="e">No open Shadow AI alerts in this time range.</div>{% endif %}
{% for row in rows %}{% assign k = row["risk"].value %}
<div class="r"><span class="b {% if k >= 99 %}c{% elsif k >= 73 %}h{% elsif k >= 47 %}m{% else %}l{% endif %}">{% if k >= 99 %}critical{% elsif k >= 73 %}high{% elsif k >= 47 %}medium{% else %}low{% endif %}</span>
<span>{{ row["rule"].value | remove: "Shadow AI (cross-lane): " | remove: "Shadow AI: " }}</span><span class="t"><i style="width:{{ row["alerts"].pct }}%"></i></span><span class="n">{{ row["alerts"].value }}</span></div>
{% endfor %}</div>"""

# The Claims Assistant as a service, last three days, each tile coloured against its SLO (4 seconds, 99 percent).
HEALTH = """<style>
.q{font-family:var(--cc-font-family);color:var(--cc-color-text);height:100%;box-sizing:border-box;display:grid;grid-template-columns:repeat(3,1fr);gap:14px;padding:2px 4px}
.q .t{border-radius:10px;padding:10px 18px;background:var(--cc-color-surface);border-top:6px solid #00BFB3;display:flex;flex-direction:column;justify-content:center}
.q .t.w{border-top-color:#FEC514}.q .t.d{border-top-color:var(--cc-color-danger)}
.q .v{font-size:34px;font-weight:800;line-height:1.1}.q .l{font-size:13px;margin-top:2px}.q .g{font-size:11.5px;opacity:.7;margin-top:2px}
.q .e{grid-column:1 / -1;opacity:.7;padding:14px}
</style>
<div class="q">
{% if rows.size == 0 %}<div class="e">No Claims Assistant conversations in the last 3 days.</div>{% endif %}
{% for row in rows %}
<div class="t"><div class="v">{{ row["convs"].value }}</div><div class="l">conversations, last 3 days</div><div class="g">policyholders using the assistant</div></div>
<div class="t {% if row["p95_s"].value > 4 %}d{% elsif row["p95_s"].value > 3 %}w{% endif %}"><div class="v">{{ row["p95_s"].value }} s</div><div class="l">p95 response time, last 3 days</div><div class="g">SLO: 99 percent of conversations within 4 seconds</div></div>
<div class="t {% if row["failed_pct"].value > 2 %}d{% elsif row["failed_pct"].value > 1 %}w{% endif %}"><div class="v">{{ row["failed_pct"].value }} %</div><div class="l">failed conversations, last 3 days</div><div class="g">SLO: availability of 99 percent</div></div>
{% endfor %}</div>"""


# Budget runway: one row per monthly cost budget. Solid bar = spend so far, faded bar = projected 30-day cost at the pace of the last 7 days, the line = 100% of budget.
# The track runs from 0 to 150% of budget (100% sits at two thirds); anything beyond is cut off at the end and the figures on the right carry the true value.
FORECAST_PANEL = """<style>
.f{font-family:var(--cc-font-family);color:var(--cc-color-text);padding:2px 10px;font-size:12.5px}
.f .k{display:flex;gap:16px;font-size:11.5px;opacity:.75;padding:0 0 6px 160px}.f .k i{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:5px;vertical-align:-1px}
.f .r{display:grid;grid-template-columns:150px 1fr 270px;gap:10px;align-items:center;padding:4px 0;border-top:1px solid var(--cc-color-border)}
.f .t{position:relative;height:16px;border-radius:4px;background:var(--cc-color-border)}
.f .g,.f .u{position:absolute;left:0;top:0;height:100%;border-radius:4px}
.f .g{background:var(--cc-color-primary);opacity:.3}.f .u{background:var(--cc-color-primary)}
.f .ok .g,.f .ok .u{background:#00BFB3}.f .wa .g,.f .wa .u{background:#FEC514}.f .ov .g,.f .ov .u{background:var(--cc-color-danger)}
.f .l{position:absolute;left:66.67%;top:-3px;height:22px;border-left:2px dashed var(--cc-color-text)}
.f .n{font-weight:700}.f .d{opacity:.8;text-align:right}.f .e{opacity:.7;padding:12px 0}
</style>
<div class="f">
<div class="k"><span><i style="background:var(--cc-color-primary)"></i>spend so far</span><span><i style="background:var(--cc-color-primary);opacity:.3"></i>projected 30-day cost</span><span>dashed line: monthly budget</span></div>
{% if rows.size == 0 %}<div class="e">No budgets with priced usage in this time range.</div>{% endif %}
{% for row in rows %}{% assign u = row["pct_now"].value | at_most: 150 | times: 0.6667 %}{% assign g = row["pct_projected"].value | at_most: 150 | times: 0.6667 %}
<div class="r"><span class="n">{{ row["department"].value }}</span>
<span class="t {% if row['pct_now'].value > 100 or row['pct_projected'].value >= 100 %}ov{% elsif row['pct_projected'].value >= 85 %}wa{% else %}ok{% endif %}"><span class="g" style="width:{{ g }}%"></span><span class="u" style="width:{{ u }}%"></span><span class="l"></span></span>
<span class="d">{{ row["pct_now"].value }}% used, {{ row["pct_projected"].value }}% projected<br>{{ row["cost_30d"].value | divided_by: 1000.0 | round: 1 }}k of {{ row["budget"].value | divided_by: 1000.0 | round: 1 }}k USD</span></div>
{% endfor %}</div>"""


# ---- Visual replacements for the tables. All of them use `row["col"].value` and `.pct`; every column a template reads must be returned by its query (dashboard_checks verifies it).
_CSS_COMMON = ("font-family:var(--cc-font-family);color:var(--cc-color-text);")

# SLO tiles: one tile per SLO with the availability as the headline, a coloured top edge by status and a bar for the error budget left (an exhausted budget shows an empty bar).
# Query columns: name, status, availability_pct, error_budget_left_pct.
SLO_TILES = """<style>
.o{""" + _CSS_COMMON + """display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;padding:2px 4px;height:100%;box-sizing:border-box}
.o .t{border-radius:10px;padding:10px 16px;background:var(--cc-color-surface);border-top:6px solid var(--cc-color-border);display:flex;flex-direction:column;justify-content:center}
.o .t.h{border-top-color:#00BFB3}.o .t.w{border-top-color:#FEC514}.o .t.v{border-top-color:var(--cc-color-danger)}
.o .v{font-size:30px;font-weight:800;line-height:1.1}.o .l{font-size:12.5px;margin-top:2px;font-weight:600}
.o .s{font-size:11px;opacity:.75;margin-top:2px;text-transform:uppercase;letter-spacing:.04em}
.o .b{height:6px;border-radius:3px;background:var(--cc-color-border);margin-top:8px;overflow:hidden}.o .b i{display:block;height:100%;background:#00BFB3}
.o .t.w .b i{background:#FEC514}.o .t.v .b i{background:var(--cc-color-danger)}
.o .g{font-size:11px;opacity:.7;margin-top:3px}.o .e{opacity:.7;padding:12px;grid-column:1 / -1}
</style>
<div class="o">
{% if rows.size == 0 %}<div class="e">No SLO summaries yet.</div>{% endif %}
{% for row in rows %}{% assign st = row["status"].value %}{% assign bl = row["error_budget_left_pct"].value | at_least: 0 | at_most: 100 %}
<div class="t {% if st == 'HEALTHY' %}h{% elsif st == 'VIOLATED' %}v{% elsif st == 'DEGRADING' %}w{% endif %}"><div class="v">{{ row["availability_pct"].value }}%</div>
<div class="l">{{ row["name"].value | remove: "AI provider availability: " | remove: "Claims Assistant " }}</div><div class="s">{{ st | downcase | replace: "_", " " }}</div>
<div class="b"><i style="width:{{ bl }}%"></i></div><div class="g">error budget left: {{ row["error_budget_left_pct"].value }}%</div></div>
{% endfor %}</div>"""

# Token budget bars, same idea as the cost runway: the track runs to 150 percent of budget with the budget at two thirds.
# Query columns: department, used, budget, pct.
BUDGET_BARS = """<style>
.f{""" + _CSS_COMMON + """padding:2px 10px;font-size:12.5px}
.f .r{display:grid;grid-template-columns:96px 1fr 150px;gap:10px;align-items:center;padding:4px 0;border-top:1px solid var(--cc-color-border)}.f .r:first-child{border-top:0}
.f .t{position:relative;height:14px;border-radius:4px;background:var(--cc-color-border)}.f .u{position:absolute;left:0;top:0;height:100%;border-radius:4px;background:#00BFB3}
.f .wa .u{background:#FEC514}.f .ov .u{background:var(--cc-color-danger)}
.f .l{position:absolute;left:66.67%;top:-3px;height:20px;border-left:2px dashed var(--cc-color-text)}
.f .n{font-weight:700}.f .d{opacity:.8;text-align:right;font-size:12px}.f .e{opacity:.7;padding:12px 0}
</style>
<div class="f">
{% if rows.size == 0 %}<div class="e">No token usage in this time range.</div>{% endif %}
{% for row in rows %}{% assign w = row["pct"].value | at_most: 150 | times: 0.6667 %}{% assign um = row["used"].value | divided_by: 1000000.0 %}{% assign bm = row["budget"].value | divided_by: 1000000.0 %}
<div class="r"><span class="n">{{ row["department"].value }}</span>
<span class="t {% if row['pct'].value > 100 %}ov{% elsif row['pct'].value >= 85 %}wa{% endif %}"><span class="u" style="width:{{ w }}%"></span><span class="l"></span></span>
<span class="d"><b>{{ row["pct"].value }}%</b> &middot; {% if um >= 1000 %}{{ um | divided_by: 1000.0 | round: 2 }}B{% else %}{{ um | round: 0 }}M{% endif %} of {% if bm >= 1000 %}{{ bm | divided_by: 1000.0 | round: 2 }}B{% else %}{{ bm | round: 0 }}M{% endif %}</span></div>
{% endfor %}</div>"""


def ranked(value, label, sub="", badge="", danger="", empty="Nothing to show in this time range."):
    """A ranked bar list. `value` is the column that sizes the bar and is shown as the count; `label`, `sub` and `badge` are Liquid snippets (text with {{ row["col"].value }}).
    `danger` is a Liquid condition (for example row["approved"].value == "no") that turns the bar and the badge red."""
    d = "{% if " + danger + " %}x{% endif %}" if danger else ""
    return ("<style>.q{" + _CSS_COMMON + "padding:2px 8px;font-size:12.5px}"
            ".q .r{display:grid;grid-template-columns:minmax(0,1fr) 34% 46px;gap:10px;align-items:center;padding:4px 0;border-top:1px solid var(--cc-color-border)}.q .r:first-child{border-top:0}"
            ".q .n{font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.q .m{display:block;font-weight:400;font-size:11px;opacity:.7;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}"
            ".q .g{display:inline-block;font-size:10px;font-weight:700;text-transform:uppercase;letter-spacing:.04em;border-radius:999px;padding:1px 7px;margin-left:6px;background:var(--cc-color-border);vertical-align:1px}"
            ".q .g.x{background:var(--cc-color-danger);color:#fff}"
            ".q .t{height:10px;border-radius:5px;background:var(--cc-color-border);overflow:hidden}.q .t i{display:block;height:100%;background:var(--cc-color-primary)}.q .t i.x{background:var(--cc-color-danger)}"
            ".q .c{text-align:right;font-weight:700}.q .e{opacity:.7;padding:12px 0}</style><div class=\"q\">"
            "{% if rows.size == 0 %}<div class=\"e\">" + empty + "</div>{% endif %}"
            "{% for row in rows %}<div class=\"r\"><span class=\"n\">" + label + (("<span class=\"g " + d + "\">" + badge + "</span>") if badge else "")
            + (("<span class=\"m\">" + sub + "</span>") if sub else "") + "</span>"
            "<span class=\"t\"><i class=\"" + d + "\" style=\"width:{{ row[\"" + value + "\"].pct }}%\"></i></span><span class=\"c\">{{ row[\"" + value + "\"].value }}</span></div>{% endfor %}</div>")


# Models the company's own apps call, against the approved catalogue: a status list. A row that is not approved gets a red edge and a red badge.
# Query columns: service, model, approved, jurisdiction_policy, calls, first_day, illustrative_cost_usd.
MIX_LIST = """<style>
.m{""" + _CSS_COMMON + """padding:2px 8px;font-size:12.5px}
.m .r{display:grid;grid-template-columns:minmax(0,1fr) 150px 90px;gap:10px;align-items:center;padding:5px 0 5px 8px;border-top:1px solid var(--cc-color-border);border-left:5px solid #00BFB3}.m .r:first-child{border-top:0}
.m .r.x{border-left-color:var(--cc-color-danger)}.m .r.c{border-left-color:#FEC514}
.m .n{font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.m .s{display:block;font-weight:400;font-size:11px;opacity:.7}
.m .g{display:inline-block;font-size:10px;font-weight:700;text-transform:uppercase;letter-spacing:.04em;border-radius:999px;padding:1px 7px;margin-right:4px;background:var(--cc-color-border)}
.m .g.x{background:var(--cc-color-danger);color:#fff}.m .g.c{background:#FEC514;color:#1C1E23}
.m .d{text-align:right;font-size:12px}.m .d b{display:block;font-size:14px}.m .e{opacity:.7;padding:12px 0}
</style>
<div class="m">
{% if rows.size == 0 %}<div class="e">No model calls from the company's own apps in this time range.</div>{% endif %}
{% for row in rows %}{% assign ap = row["approved"].value %}
<div class="r {% if ap == 'no' %}x{% elsif ap == 'conditional' %}c{% endif %}"><span class="n">{{ row["model"].value }}<span class="s">{{ row["service"].value }} &middot; first call {{ row["first_day"].value }}</span></span>
<span><span class="g {% if ap == 'no' %}x{% elsif ap == 'conditional' %}c{% endif %}">{% if ap == 'no' %}unapproved{% elsif ap == 'conditional' %}conditional{% else %}approved{% endif %}</span>{% if row["jurisdiction_policy"].value == 'restricted' %}<span class="g x">restricted</span>{% endif %}</span>
<span class="d"><b>{{ row["calls"].value }} calls</b>{{ row["illustrative_cost_usd"].value }} USD</span></div>
{% endfor %}</div>"""


STATIC = "ROW ok = 1"


def custom(pid, x, y, w, h, template, query=None, title=""):
    """The static panels carry a trivial query on purpose: a panel with no query is only sanitized and never rendered through Liquid,
    and the styled, query-backed path is the one verified to keep the template's <style> block."""
    cfg = {"title": title, "template": template, "esql_query": [query or STATIC]}
    return {"type": "custom_content", "id": pid, "grid": {"x": x, "y": y, "w": w, "h": h}, "config": cfg}


def section(sid, title, panels, collapsed=False):
    """A collapsible section. Its y is set by `stack`; the height is the lowest panel edge inside it."""
    return {"id": sid, "title": title, "collapsed": collapsed, "grid": {"y": 0}, "panels": panels}


def stack(items, start_y):
    """Set each section's y: one row for the header plus the height of the content above it."""
    y = start_y
    for s in items:
        s["grid"]["y"] = y
        y += 1 + max((p["grid"]["y"] + p["grid"]["h"] for p in s["panels"]), default=0)
    return items


def flatten(panels):
    """Every panel, whether at the top level or inside a section (for the checks)."""
    for p in panels:
        if "panels" in p:
            yield from flatten(p["panels"])
        else:
            yield p
