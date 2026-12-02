#!/usr/bin/env python3
"""SessionStart hook: one status line when a session opens in a bayou project folder.

Plugin hooks run in every session, so this stays silent unless the session's working directory
holds both PROJECT.md and OPEN.md (references/project-layout.md). It reads only those two files,
never writes, makes no network calls, and exits 0 with no output on any error so it can never block
a session.
"""
import datetime as dt
import importlib.util
import json
import os
import sys
from pathlib import Path


def main():
    try:
        raw = sys.stdin.read() if not sys.stdin.isatty() else ""
        cwd = (json.loads(raw).get("cwd") if raw.strip() else None) or os.getcwd()
        root = Path(cwd)
        if not (root / "PROJECT.md").is_file() or not (root / "OPEN.md").is_file():
            return
        script = Path(__file__).resolve().parents[1] / "skills" / "project" / "scripts" / "project.py"
        spec = importlib.util.spec_from_file_location("bayou_project", script)
        mod = importlib.util.module_from_spec(spec)
        sys.dont_write_bytecode = True
        spec.loader.exec_module(mod)
        line = mod.summary_line(root, dt.date.today())
        if not line:
            return
        print(json.dumps({"systemMessage": line,
                          "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": line}}))
    except Exception:
        return


if __name__ == "__main__":
    main()
    sys.exit(0)
