#!/usr/bin/env python3
"""PostToolUse hook (Write, Edit): when a search plan is written, say that it must be
checked against the earlier work with tools/prior_work.py --check-plan.

A file counts as a plan when it is Markdown and has "plan" as a word in its
name (2026-11-30-seiler-search-plan.md). The hook stays silent once the plan
carries a 'Prior work checked (tools/prior_work.py --check-plan, <date>): <IDs>'
line that covers every @I...@ the plan names; until then it exits with status
2, and Claude Code shows its message to the model after each write. The write
itself has already happened and is not undone.

A plan is written from what its author remembers of the session, and its
"not yet searched" list is where finished work gets planned a second time; see
rules-rationale.md. If the hook itself fails (no tools/prior_work.py, an
unreadable file), it says nothing.
"""
import importlib.util
import json
import os
import sys

try:
    data = json.load(sys.stdin)
except Exception:
    sys.exit(0)
if not isinstance(data, dict) or data.get("tool_name") not in ("Write", "Edit", "MultiEdit"):
    sys.exit(0)
path = (data.get("tool_input") or {}).get("file_path") or ""
if not isinstance(path, str) or not path.lower().endswith(".md"):
    sys.exit(0)
project = os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or os.getcwd()
if not os.path.isabs(path):
    path = os.path.join(project, path)
tool = os.path.join(project, "tools", "prior_work.py")
try:
    if os.path.commonpath([os.path.realpath(path), os.path.realpath(project)]) != os.path.realpath(project):
        sys.exit(0)
    spec = importlib.util.spec_from_file_location("prior_work", tool)
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, os.path.dirname(tool))
    spec.loader.exec_module(mod)
    if not mod.is_plan_name(path):
        sys.exit(0)
    with open(path, encoding="utf-8") as f:
        problems = mod.check_plan_stamp(f.read())
except SystemExit:
    raise
except Exception:
    sys.exit(0)
if not problems:
    sys.exit(0)
relpath = os.path.relpath(path, project)
sys.stderr.write(f"Plan guard ({relpath}): " + " ".join(problems) + " Do this before anyone acts on the plan: "
                 f"python3 tools/prior_work.py --check-plan {relpath}\n")
sys.exit(2)
