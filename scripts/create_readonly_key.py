#!/usr/bin/env python3
"""Create a READ-ONLY Cloud API key (viewer on both projects, 30 days) for the adversarial advisor checks: the agent holds platform-internal API tools that cannot be removed,
so write attempts must be proven to fail for a user without write privileges. Same hygiene as create_rules_key.py: the key goes into .env as READONLY_CLOUD_API_KEY (+ _ID), never printed.
Projects are found from the Elasticsearch URLs in .env. Usage: python3 scripts/create_readonly_key.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cloud  # noqa: E402
from generator.run import read_env  # noqa: E402

env = read_env()
projects = cloud.find_projects(env)
cloud.create_key(env, cloud.key_body("shadow-ai-readonly-checker", "security-viewer", "viewer", "observability-viewer", "viewer", projects), "READONLY_CLOUD_API_KEY")
