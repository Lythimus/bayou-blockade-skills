"""Helpers shared by adapters: HTTP with retries, sibling-skill script calls, text matching."""
import json
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[3]
UA = "Mozilla/5.0 (bayou-campaign-watch)"


class GuardStop(Exception):
    """A sibling script's download guard stopped it (exit code 3)."""


def http(url, data=None, headers=None, timeout=120, tries=3):
    h = {"User-Agent": UA}
    h.update(headers or {})
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, data=data, headers=h)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception:
            if attempt == tries - 1:
                raise
            time.sleep(2 * (attempt + 1))


def post_json(url, body, timeout=120):
    raw = http(url, json.dumps(body).encode(), {"Content-Type": "application/json", "Accept": "application/json"}, timeout)
    return json.loads(raw)


def run_json(script, args, timeout=900, guard_codes=(3,), guard_text=None, with_stderr=False):
    """Run a sibling skill's script with --json and return its parsed stdout.

    Exit code 3 is the plugin's size-guard convention and becomes GuardStop with the script's
    own message; any other failure raises RuntimeError. A script with another convention passes
    guard_codes, and guard_text (a regex on its output) when that code is shared with argparse
    errors. with_stderr=True returns (parsed stdout, stderr text) for scripts that report gaps there.
    """
    path = SKILLS / script
    if not path.exists():
        raise RuntimeError("%s is missing from this plugin" % script)
    cmd = [sys.executable, "-B", str(path)] + list(args)
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=str(path.parent))
    said = (p.stderr or p.stdout).strip()
    if p.returncode in guard_codes and (guard_text is None or re.search(guard_text, said)):
        raise GuardStop(said.splitlines()[-1] if said else "size guard")
    if p.returncode != 0:
        tail = said.splitlines()[-3:]
        raise RuntimeError("%s exited %d: %s" % (path.name, p.returncode, " | ".join(tail)))
    out = json.loads(p.stdout)
    return (out, p.stderr) if with_stderr else out


def term_regex(term):
    return re.compile(r"\s+".join(map(re.escape, term.split())), re.I)


def matches(text, terms):
    return [t for t in terms if term_regex(t).search(text or "")]


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")


def day(s):
    return (s or "")[:10]


MONTH_DAY = re.compile(r"\b(January|February|March|April|May|June|July|August|September|October|November|December)"
                       r"\s+(\d{1,2}),?\s+(\d{4})")


def written_date(text):
    """First 'October 12, 2026' in free text as '2026-10-12', else ''. Hearing dates arrive as prose."""
    import datetime as dt
    m = MONTH_DAY.search(text or "")
    if not m:
        return ""
    try:
        return dt.datetime.strptime("%s %s %s" % m.groups(), "%B %d %Y").date().isoformat()
    except ValueError:
        return ""
