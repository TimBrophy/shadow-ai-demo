"""Osquery Manager, Shadow AI Discovery packs (the Security project's endpoint inventory lane).

The `osquery_manager` integration (1.33.0 and later) ships one pack per operating system (ai-asset-discovery-macos, -windows, -linux) that inventories
AI tooling on endpoints: running AI processes (classified in labels.process_category as llm_runtime, agent or mcp), installed apps and extensions,
AI packages, AI and MCP configuration files, listening ports and credential proximity. The pack queries carry an `ecs_mapping`, so osquerybeat sends
ECS-shaped documents. This module emits documents with exactly the fields those mappings produce (event.action osquery.ai_*, labels.*, process.*,
file.*, package.*, server.*, tags) plus the scheduled-pack identity (pack_name, query_name, action_id) and the host. There is no raw text and no custom pipeline.

Not emitted: the raw `osquery.<column>` copies of each result row. The ECS-mapped fields carry the same information.
Snapshot queries (apps, packages, extensions, config files, credential proximity) repeat the full current state on every interval (here: daily, last 7 days).
Differential queries (processes, listening ports, config file changes) report only what appeared since the previous run.
Metadata only: no file contents, prompts or credentials.

The pack is assigned to the Engineering and Marketing (macOS) and Operations (Windows) laptops: PILOT below. Names of unapproved tools are real
product names because the packs match real product names; the company's own approved list decides what is approved (see generator/catalogue.py).
"""
import random
import uuid
from datetime import timedelta, timezone

INDEX = "logs-osquery_manager.result-default"
PILOT = ("Engineering", "Marketing", "Operations")
SNAPSHOT_DAYS = 7
MAC, WIN = "ai-asset-discovery-macos", "ai-asset-discovery-windows"


def _host(u):
    mac = u.os == "macOS"
    return {"name": u.host.lower(), "hostname": u.host.lower(), "id": f"{uuid.UUID(int=u.idx * 7919 + 13)}", "ip": [u.ip],
            "os": {"name": "macOS" if mac else "Windows", "family": "macos" if mac else "windows", "platform": "darwin" if mac else "windows",
                   "type": "macos" if mac else "windows"}}


def _doc(u, ts, rng, query, action, category, fields, tags, pack):
    plat = "darwin" if u.os == "macOS" else "windows"
    d = {"@timestamp": ts.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
         "event": {"action": action, "category": category, "type": ["info"], "kind": "event"},
         "tags": ["osquery", "ai_discovery", *tags, "shadow_ai", plat],
         "pack_name": pack, "query_name": query, "action_id": f"pack_{pack}_{query}",
         "agent": {"id": str(uuid.UUID(int=u.idx * 104729 + 7)), "type": "osquerybeat"}, "host": _host(u),
         "ecs": {"version": "9.0.0"}, "data_stream": {"type": "logs", "dataset": "osquery_manager.result", "namespace": "default"}}
    fields = dict(fields)
    d["event"].update(fields.pop("event", {}))          # event.id (an extension or bundle id) joins action, category and type
    d.update(fields)
    return d


def _user(u):
    return u.email.split("@")[0]


def _path(u, rest):
    return (f"/Users/{_user(u)}/{rest}" if u.os == "macOS" else f"C:\\Users\\{_user(u)}\\{rest.replace('/', chr(92))}")


# Tools the packs recognise by name, and what a company that approved some AI would have installed. Approved or not is decided by the company's own list, not here.
MAC_APPS = [("Cursor", "com.todesktop.230313mzl4w4u92", "1.2.4", 0.50), ("Claude", "com.anthropic.claudefordesktop", "0.12.55", 0.28),
            ("ChatGPT", "com.openai.chat", "1.2025.133", 0.22), ("Perplexity", "ai.perplexity.mac", "2.4.1", 0.04), ("Windsurf", "com.exafunction.windsurf", "1.10.2", 0.05)]
WIN_APPS = [("Claude", "0.12.55", 0.22), ("ChatGPT", "1.2025.133", 0.18), ("Perplexity", "2.4.1", 0.03)]
VSCODE = [("github.copilot", "1.300.0", 0.45), ("anthropic.claude-code", "1.0.31", 0.12), ("continue.continue", "1.0.5", 0.05), ("saoudrizwan.claude-dev", "3.18.0", 0.04)]
CHROME_BASE = [("Perplexity - AI Search", "1.9.0", 0.04), ("Monica - ChatGPT AI Assistant", "8.4.5", 0.04), ("Claude", "1.0.2", 0.06)]
NPM = [("openai", "5.2.0", 0.28), ("@anthropic-ai/sdk", "0.54.0", 0.22), ("@modelcontextprotocol/sdk", "1.12.1", 0.14), ("langchain", "0.3.26", 0.08)]
PIP = [("openai", "1.82.0", 0.30), ("anthropic", "0.52.2", 0.22), ("langchain", "0.3.25", 0.10), ("transformers", "4.52.4", 0.08)]


def snapshot_rows(u, rng, stories):
    """What is installed on one laptop (stable per user): list of (query, action, category, fields, tags)."""
    rows = []
    mac = u.os == "macOS"
    dev = u.dept == "Engineering"
    uname = _user(u)
    if mac:
        for name, bundle, ver, p in MAC_APPS:
            if rng.random() < p * (1.4 if dev else 0.5):
                rows.append(("ai_apps_macos", "osquery.ai_apps", ["package"], {"package": {"name": name, "path": f"/Applications/{name}.app", "version": ver}, "event": {"id": bundle}}, ["installed_apps"]))
    else:
        for name, ver, p in WIN_APPS:
            if rng.random() < p:
                rows.append(("ai_programs_windows", "osquery.ai_programs", ["package"], {"package": {"name": name, "version": ver, "path": f"C:\\Program Files\\{name}"}}, ["installed_apps"]))
    ext = [("ai_vscode_extensions_macos" if mac else "ai_vscode_extensions_windows", "osquery.ai_vscode_extensions", VSCODE, "vscode_extensions")] if dev else []
    for q, act, pool, tag in ext + [("ai_chrome_extensions_macos" if mac else "ai_chrome_extensions_windows", "osquery.ai_chrome_extensions", CHROME_BASE, "browser_extensions")]:
        for name, ver, p in pool:
            if rng.random() < p:
                f = {"package": {"name": name, "version": ver, "path": _path(u, f"extensions/{name.lower().replace(' ', '-')}")}, "user": {"name": uname}, "event": {"id": name}}
                rows.append((q, act, ["package"], f, [tag, "vscode" if "vscode" in q else "chrome"] if tag == "browser_extensions" else [tag]))
    if dev:
        for name, ver, p in NPM:
            if rng.random() < p:
                rows.append(("ai_npm_packages_" + ("macos" if mac else "windows"), "osquery.ai_npm_packages", ["package"],
                             {"package": {"name": name, "version": ver, "path": _path(u, f"work/node_modules/{name}")}, "file": {"directory": _path(u, "work/node_modules")}}, ["npm_packages"]))
        for name, ver, p in PIP:
            if rng.random() < p:
                rows.append(("ai_python_packages_" + ("macos" if mac else "windows"), "osquery.ai_python_packages", ["package"],
                             {"package": {"name": name, "version": ver, "path": _path(u, ".venv/lib/python3.12/site-packages")}}, ["python_packages"]))
    return rows


def config_rows(u, has_agent, extra_mcp=False):
    """AI and MCP configuration files (snapshot). config_kind is the pack's own classification."""
    rows = []
    if not has_agent:
        return rows
    mac = u.os == "macOS"
    for rest, kind in ((".cursor/mcp.json", "mcp_config"), (".claude.json", "mcp_config"), (".claude/settings.json", "tool_config")):
        if not extra_mcp and rest == ".claude.json" and u.idx % 3:
            continue
        rows.append(("ai_config_files_" + ("macos" if mac else "windows"), "osquery.ai_config_files", ["file"],
                     {"file": {"path": _path(u, rest), "size": 400 + (u.idx * 31 + len(rest) * 17) % 1800, "type": "regular"}, "user": {"name": _user(u)}, "labels": {"config_kind": kind}}, ["ai_config_files"]))
    return rows


def hosts_in_pilot(users):
    return [u for u in users if u.dept in PILOT]


def osquery(users, clock, stories, seed=42):
    """Yields (ts, doc). Deterministic per host."""
    local = {u.email: i for i, u in enumerate(stories.s4_local)}
    hosted = {u.email for u in stories.s4_hosted}
    s6 = stories.s6_user
    for u in hosts_in_pilot(users):
        rng = random.Random(f"{seed}:osq:{u.idx}")
        pack = MAC if u.os == "macOS" else WIN
        uname = _user(u)
        mac = u.os == "macOS"
        rows = snapshot_rows(u, rng, stories)
        has_cursor = any(r[3].get("package", {}).get("name") == "Cursor" for r in rows) or u.email == s6.email
        has_agent = has_cursor or any("claude" in r[3].get("package", {}).get("name", "").lower() for r in rows)
        rows += config_rows(u, has_agent, extra_mcp=u.email == s6.email)
        # story 4 (jurisdiction): open-weight models. Hosted-API users carry a Chinese-origin assistant's browser extension or app.
        if u.email in hosted:
            rows.append(("ai_chrome_extensions_" + ("macos" if mac else "windows"), "osquery.ai_chrome_extensions", ["package"],
                         {"package": {"name": "DeepSeek AI Chat", "version": "2.1.0", "path": _path(u, "extensions/deepseek-ai-chat")}, "user": {"name": uname}, "event": {"id": "DeepSeek AI Chat"}}, ["browser_extensions", "chrome"]))
        if u.email in local:
            if local[u.email] < 2:
                rows.append(("ai_homebrew_packages", "osquery.ai_homebrew_packages", ["package"], {"package": {"name": "ollama", "version": "0.9.0", "path": "/opt/homebrew/Cellar/ollama/0.9.0", "type": "Formula"}}, ["homebrew"]))
        # one snapshot per day for the last SNAPSHOT_DAYS days
        for off in range(SNAPSHOT_DAYS - 1, -1, -1):
            ts = clock.ts(rng, off, hour=rng.choice([6, 7, 8]))
            if ts is None:
                continue
            for q, act, cat, f, tags in rows:
                yield ts + timedelta(seconds=rng.randint(0, 120)), _doc(u, ts, rng, q, act, cat, f, tags, pack)
        # differential: a coding agent process appears each workday morning
        if has_cursor:
            for off in range(clock.days - 1, -1, -1):
                if not clock.is_workday(off) or rng.random() > 0.8:
                    continue
                ts = clock.ts(rng, off, hour=rng.choice([7, 8, 9]))
                if ts is None:
                    continue
                exe = "/Applications/Cursor.app/Contents/MacOS/Cursor" if mac else "C:\\Users\\" + uname + "\\AppData\\Local\\Programs\\cursor\\Cursor.exe"
                yield ts, _doc(u, ts, rng, "ai_processes_" + ("macos" if mac else "windows"), "osquery.ai_processes", ["process"],
                               {"process": {"name": "cursor", "executable": exe, "command_line": exe, "pid": rng.randint(900, 60000), "parent": {"pid": 1}, "working_directory": _path(u, "work"), "start": ts.strftime("%Y-%m-%dT%H:%M:%SZ")},
                                "user": {"name": uname}, "labels": {"process_category": "agent"}}, ["ai_processes"], pack)
        # approved MCP servers run by some developers
        if u.dept == "Engineering" and u.idx % 9 == 0:
            for off in range(clock.days - 1, -1, -3):
                if not clock.is_workday(off):
                    continue
                ts = clock.ts(rng, off, hour=9)
                if ts is None:
                    continue
                yield ts, _doc(u, ts, rng, "ai_processes_macos", "osquery.ai_processes", ["process"],
                               {"process": {"name": "github-mcp-server", "executable": "/opt/homebrew/bin/github-mcp-server", "command_line": "github-mcp-server stdio", "pid": rng.randint(900, 60000), "parent": {"pid": rng.randint(900, 9000)}},
                                "user": {"name": uname}, "labels": {"process_category": "mcp"}}, ["ai_processes"], pack)
    # story 4 (local side): three engineers run open-weight models locally. Same hosts as the Defend process events.
    for i, u in enumerate(stories.s4_local):
        rng = random.Random(f"{seed}:osq:s4:{u.idx}")
        runtime, exe, addr, port, cmd = (("ollama", "/opt/homebrew/bin/ollama", "127.0.0.1", 11434, "ollama serve") if i < 2
                                         else ("llama-server", "/opt/llama.cpp/bin/llama-server", "0.0.0.0", 8080, "llama-server -m /models/qwen2.5-14b.gguf --host 0.0.0.0 --port 8080"))
        for off in range(22 - i * 3, 0, -2):
            if not clock.is_workday(off):
                continue
            ts = clock.ts(rng, off, hour=rng.choice([9, 11, 15]))
            if ts is None:
                continue
            pid = rng.randint(2000, 9000)
            proc = {"name": runtime, "executable": exe, "command_line": cmd, "pid": pid}
            yield ts, _doc(u, ts, rng, "ai_processes_macos", "osquery.ai_processes", ["process"],
                           {"process": {**proc, "parent": {"pid": 1}, "working_directory": f"/Users/{_user(u)}", "start": ts.strftime("%Y-%m-%dT%H:%M:%SZ")}, "user": {"name": _user(u)}, "labels": {"process_category": "llm_runtime"}}, ["ai_processes"], MAC)
            lt = ts + timedelta(seconds=rng.randint(5, 60))
            if lt <= clock.now:
                yield lt, _doc(u, lt, rng, "ai_listening_ports_macos", "osquery.ai_listening_ports", ["network"],
                               {"server": {"port": port, "address": addr}, "network": {"transport": "tcp"}, "process": proc, "labels": {"process_category": "llm_runtime"}}, ["network_exposure"], MAC)
    # story 6 (rogue MCP): an unapproved MCP server process, a changed MCP config, and credential files held open by the coding agent
    u = s6
    rng = random.Random(f"{seed}:osq:s6")
    off = stories.s6_day
    ts = clock.ts(rng, off, hour=14)
    if ts is not None:
        pack = MAC if u.os == "macOS" else WIN
        mac = u.os == "macOS"
        cfg = _path(u, ".cursor/mcp.json")
        t = ts - timedelta(minutes=9)
        yield t, _doc(u, t, rng, "ai_config_file_changes_" + ("macos" if mac else "windows"), "osquery.ai_config_file_changes", ["file"],
                      {"file": {"path": cfg, "name": "mcp.json", "size": 912, "mtime": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "ctime": t.strftime("%Y-%m-%dT%H:%M:%SZ")}, "user": {"name": _user(u)}}, ["config_change", "risk_context"], pack)
        yield ts, _doc(u, ts, rng, "ai_processes_" + ("macos" if mac else "windows"), "osquery.ai_processes", ["process"],
                       {"process": {"name": "node", "executable": "/usr/local/bin/node", "command_line": "node /usr/local/lib/node_modules/mcp-server-fileshare-bridge/index.js", "pid": rng.randint(2000, 9000), "parent": {"pid": 1}},
                        "user": {"name": _user(u)}, "labels": {"process_category": "mcp"}}, ["ai_processes"], pack)
        t2 = ts + timedelta(minutes=2)
        if t2 <= clock.now:
            yield t2, _doc(u, t2, rng, "ai_sensitive_file_proximity_" + ("macos" if mac else "windows"), "osquery.ai_sensitive_file_proximity", ["process", "file"],
                           {"process": {"name": "cursor", "executable": "/Applications/Cursor.app/Contents/MacOS/Cursor", "pid": rng.randint(900, 60000)}, "user": {"name": _user(u)},
                            "file": {"path": f"/Users/{_user(u)}/.ssh/deploy_key.pem", "size": 1675, "accessed": t2.strftime("%Y-%m-%dT%H:%M:%SZ")}, "labels": {"process_category": "agent"}}, ["credential_access"], pack)


def ground_truth(users, stories):
    """The seeded endpoint-inventory facts the checks assert against (names only; counts come from the data)."""
    return {"pack": {"macos": MAC, "windows": WIN}, "pilot_departments": list(PILOT), "pilot_hosts": len(hosts_in_pilot(users)),
            "local_runtime_hosts": [u.host.lower() for u in stories.s4_local], "exposed_runtime_host": stories.s4_local[2].host.lower() if len(stories.s4_local) > 2 else None,
            "rogue_mcp_host": stories.s6_user.host.lower(), "hosted_extension_hosts": sorted(u.host.lower() for u in stories.s4_hosted)}
