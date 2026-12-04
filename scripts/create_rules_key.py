#!/usr/bin/env python3
"""Create the dedicated least-privilege Cloud API key used to create and run the Security detection rules.

Roles: write on the Security project, READ on the Observability project (the two cross-project rules read it), 30-day expiry.
The org-level EC_API_KEY stays only for project and link management.
Projects are found from the Elasticsearch URLs in .env, so this works in whichever Cloud account owns EC_API_KEY.

Credential hygiene: every 2xx is success, the response body of the key-creating call is NEVER printed, the key goes straight
into .env (atomic, mode 600) as RULES_CLOUD_API_KEY with its id as RULES_CLOUD_API_KEY_ID; only the key id and expiry are printed. Re-running creates a second key (revoke the old one).
Usage: python3 scripts/create_rules_key.py [security-role-id application-role]   (default security-rule-author rule_author)
Role choice (tested 2026-10-16): security-editor can modify the Security project itself (too powerful). security-rule-author with application role `rule_author` can update
detection rules and cannot manage the project. Cloud role ids use hyphens; the application role is the Kibana role name and uses an underscore.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cloud  # noqa: E402
from generator.run import read_env  # noqa: E402

env = read_env()
role = sys.argv[1] if len(sys.argv) > 1 else "security-rule-author"
app_role = sys.argv[2] if len(sys.argv) > 2 else "rule_author"
projects = cloud.find_projects(env)
cloud.create_key(env, cloud.key_body("shadow-ai-rules-manager", role, app_role, "observability-viewer", "viewer", projects), "RULES_CLOUD_API_KEY")
