#!/usr/bin/env python3
"""Scaffold, check and rank a bayou project folder (see references/project-layout.md).

Commands:
  init <root> --id ID --name NAME [--track ID:TYPE[:DECISION[:DECISION_MAKER[:CLOCK]]]]...
  seed <root> --track ID --type TYPE
  add <root> --track T --kind K --question Q [--bears-on] [--closes-with] [--depends-on] [--status]
  set-status <root> O-012 STATUS --evidence TEXT [--answer LINK] [--date YYYY-MM-DD]
  audit <root> [--json] [--as-of DATE]
  next <root> [--json] [--as-of DATE] [--limit N]
  summary <root> [--as-of DATE]
  types

init never overwrites a file. audit, next and summary never write. OPEN.md is append-only: add and
set-status only append items or log lines, and never renumber or regenerate the register.

Stdlib only.
"""
import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
SKILL_ROOT = HERE.parents[1]
PLUGIN_ROOT = HERE.parents[3]
SEED_CSV = SKILL_ROOT / "references" / "seed-questions.csv"

STATUSES = ("active", "waiting", "paused", "completed", "abandoned", "unclassified")
PRIORITIES = ("high", "normal", "low")
KINDS = ("unknown", "ask", "records", "user", "lead")
ITEM_STATUSES = ("open", "lead", "deferred", "blocked", "resolved", "superseded")
LIVE = ("open", "lead", "blocked")
CLOSED = ("resolved", "superseded")
PROJECT_BODY_BUDGET = 80
LONG_FILE_LINES = 500
HASH_LIMIT_BYTES = 512 * 1024 * 1024
SKIP_DIRS = {".git", "node_modules", "__pycache__", "_work", ".ocr-work", ".venv", "venv"}
SHARED_ROOT_FILES = {"PROJECT.md", "CLAUDE.md", "README.md", "OPEN.md", "FACTS.md", "CHRONOLOGY.md",
                     "ENTITIES.md", "FINANCIERS.md", "COMMITMENTS.md", "ISSUE-MATRIX.md", "HANDOFF.md", "TODO.md"}
HUB_NAMES = re.compile(r"^(00-INDEX|INDEX|FINDINGS[-A-Z]*|RESEARCH-TODO|README|FACT-BASE|fact-base|findings)\.md$")
BACKUP = re.compile(r"(\.bak([-.].*)?$|[-.]backup([-.].*)?\.[a-z0-9]+$|\.pre-[a-z0-9-]+(\.[a-z0-9]+)?$| copy(\s\d+)?\.[A-Za-z0-9]+$|^~\$)", re.I)
STRANDED = re.compile(r"^#{1,6}\s.*\b(open questions?|still open|open items?|open follow-?ups?|open threads|outstanding questions?"
                      r"|\bleads\b|\b(strongest|open|new|internal|remaining) leads?\b|not (yet )?established|unresolved"
                      r"|research limits|what we don.t know"
                      r"|open checks|remaining unknowns?|not yet run)", re.I)
MD_LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
ITEM_HEAD = re.compile(r"^###\s+(O-(\d+))\b\s*(.*)$")
FIELD = re.compile(r"^-\s+([a-z][a-z-]*):\s?(.*)$")
LOGLINE = re.compile(r"^\s+-\s+(\d{4}-\d{2}-\d{2})\b(.*)$")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


# ---------- small YAML subset (PROJECT.md frontmatter) ----------

def _scalar(raw):
    v = raw.strip()
    if not v:
        return None
    if v[0] in "\"'":
        q = v[0]
        end = v.find(q, 1)
        return v[1:end] if end > 0 else v[1:]
    v = re.split(r"\s+#", v, 1)[0].strip()
    if v in ("null", "~", "Null", "NULL"):
        return None
    if v in ("true", "false"):
        return v == "true"
    if v == "[]":
        return []
    return v


def parse_frontmatter(text):
    """Return (data, body, error). Handles scalars and lists of flat mappings, which is all PROJECT.md uses."""
    if not text.startswith("---"):
        return None, text, "no frontmatter"
    lines = text.split("\n")
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    except StopIteration:
        return None, text, "frontmatter not closed"
    data, key, item = {}, None, None
    for raw in lines[1:end]:
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        s = raw.strip()
        if indent == 0:
            m = re.match(r"^([A-Za-z_][\w-]*):\s*(.*)$", s)
            if not m:
                return None, text, "cannot read line: %s" % s
            key, val = m.group(1), m.group(2)
            data[key] = _scalar(val) if val.strip() else []
            item = None
        elif s.startswith("- "):
            if key is None or not isinstance(data.get(key), list):
                return None, text, "list item outside a list: %s" % s
            rest = s[2:]
            m = re.match(r"^([A-Za-z_][\w-]*):\s*(.*)$", rest)
            if m:
                item = {m.group(1): _scalar(m.group(2))}
                data[key].append(item)
            else:
                data[key].append(_scalar(rest))
                item = None
        else:
            m = re.match(r"^([A-Za-z_][\w-]*):\s*(.*)$", s)
            if not m or item is None:
                return None, text, "cannot read line: %s" % s
            item[m.group(1)] = _scalar(m.group(2))
    return data, "\n".join(lines[end + 1:]), None


def as_date(v):
    if isinstance(v, dt.date):
        return v
    if isinstance(v, str) and DATE.match(v.strip()):
        try:
            return dt.date.fromisoformat(v.strip())
        except ValueError:
            return None
    return None


# ---------- OPEN.md ----------

def parse_open(text):
    """Return a list of items. Each item: id, num, title, fields{}, log[], line."""
    items, cur, in_log = [], None, False
    for n, raw in enumerate(text.split("\n"), 1):
        m = ITEM_HEAD.match(raw)
        if m:
            cur = {"id": m.group(1), "num": int(m.group(2)), "title": m.group(3).strip(), "fields": {}, "log": [], "line": n}
            items.append(cur)
            in_log = False
            continue
        if cur is None:
            continue
        if raw.startswith("#"):
            cur, in_log = None, False
            continue
        f = FIELD.match(raw)
        if f:
            k, v = f.group(1), f.group(2).strip()
            cur["fields"][k] = v
            in_log = k == "log"
            continue
        lg = LOGLINE.match(raw)
        if lg and in_log:
            cur["log"].append((lg.group(1), lg.group(2).strip()))
    return items


def deps(item):
    raw = item["fields"].get("depends-on", "")
    return [d for d in re.findall(r"O-\d+", raw)]


def read_project(root):
    p = root / "PROJECT.md"
    if not p.is_file():
        return None, "", "no PROJECT.md"
    data, body, err = parse_frontmatter(p.read_text(encoding="utf-8", errors="replace"))
    return data, body, err


def read_open(root):
    p = root / "OPEN.md"
    if not p.is_file():
        return None
    return parse_open(p.read_text(encoding="utf-8", errors="replace"))


# ---------- writing (init / seed / add / set-status) ----------

def refuse_plugin(root):
    r = root.resolve()
    if r == PLUGIN_ROOT or PLUGIN_ROOT in r.parents:
        sys.exit("%s is inside the plugin. Project files hold case details and go in the user's project folder." % root)


def load_seeds():
    with open(SEED_CSV, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def seed_types():
    out = []
    for r in load_seeds():
        if r["type"] not in out:
            out.append(r["type"])
    return out


def next_id(items):
    return max([i["num"] for i in items] or [0]) + 1


def render_item(oid, title, track, kind, status, bears, closes, depends, opened, seed=None):
    lines = ["", "### %s %s" % (oid, title), "- track: %s" % track, "- kind: %s" % kind, "- status: %s" % status,
             "- bears-on: %s" % (bears or ""), "- closes-with: %s" % (closes or ""), "- depends-on: %s" % (depends or ""),
             "- opened: %s" % opened, "- answer:"]
    if seed:
        lines.append("- seed: %s" % seed)
    lines.append("- log:")
    return "\n".join(lines) + "\n"


OPEN_HEADER = """# Open items

The register of everything not yet known or not yet done on this project, kept in one place. The
format and the rules are in the bayou plugin's `references/project-layout.md`. In short:

- **Append only.** Never renumber, reorder, delete or regenerate items.
- **Status changes need evidence.** Each change gets a dated `log` line, and a resolved item gets an
  `answer` link.
- **Contradictions become new items.** A contradiction is never a silent overwrite.

Add items with `project.py add` and change status with `project.py set-status`.
"""


def seed_track(root, track, typ, today, existing):
    """Append seed rows for one track. Returns the number appended. Skips seeds already present for the track."""
    rows = [r for r in load_seeds() if r["type"] == typ]
    if not rows:
        sys.exit("unknown track type %r; known: %s" % (typ, ", ".join(seed_types())))
    have = {(i["fields"].get("track"), i["fields"].get("seed")): i["id"] for i in existing}
    seed_to_oid = {s: oid for (t, s), oid in have.items() if s}
    n = next_id(existing)
    chunks, planned = [], []
    for r in rows:
        if (track, r["seed_id"]) in have:
            continue
        oid = "O-%03d" % n
        n += 1
        seed_to_oid[r["seed_id"]] = oid
        planned.append((oid, r))
    for oid, r in planned:
        dep = ", ".join(seed_to_oid[d] for d in r["depends_on"].split(";") if d.strip() and d.strip() in seed_to_oid)
        chunks.append(render_item(oid, r["question"], track, r["kind"], "open", r["bears_on"], r["closes_with"], dep,
                                  today.isoformat(), seed=r["seed_id"]))
    p = root / "OPEN.md"
    if not p.exists():
        p.write_text(OPEN_HEADER, encoding="utf-8")
    with open(p, "a", encoding="utf-8") as f:
        if chunks:
            f.write("\n## %s\n" % track if not any(i["fields"].get("track") == track for i in existing) else "")
            f.write("".join(chunks))
    return len(chunks)


def parse_track_arg(s):
    parts = s.split(":")
    if len(parts) < 2:
        sys.exit("--track takes ID:TYPE[:DECISION[:DECISION_MAKER[:CLOCK]]], got %r" % s)
    parts += [""] * (5 - len(parts))
    tid, typ, decision, maker, clock = [p.strip() for p in parts[:5]]
    if not re.match(r"^[a-z0-9][a-z0-9-]*$", tid):
        sys.exit("track id must be lowercase letters, digits and hyphens: %r" % tid)
    if clock and not DATE.match(clock):
        sys.exit("track clock must be YYYY-MM-DD: %r" % clock)
    return {"id": tid, "type": typ, "decision": decision, "decision_maker": maker, "clock": clock or None}


def yq(v):
    if v is None or v == "":
        return "null"
    v = str(v)
    return '"%s"' % v.replace('"', "'") if re.search(r"[:#\[\]{}&*!|>'\"%@`,]", v) or v != v.strip() else v


def project_md(pid, name, status, priority, tracks, ledger):
    fm = ["---", "id: %s" % pid, "name: %s" % yq(name), "status: %s" % status, "priority: %s" % priority,
          "last_reviewed: null", "next_review: null", "milestones: []"]
    if tracks:
        fm.append("tracks:")
        for t in tracks:
            fm += ["  - id: %s" % t["id"], "    type: %s" % t["type"], "    decision: %s" % yq(t["decision"]),
                   "    decision_maker: %s" % yq(t["decision_maker"]), "    clock: %s" % (t["clock"] or "null")]
    fm.append("---")
    body = """
## Purpose

(One or two sentences: what decision this project is about and what outcome it is working toward.)

## Current situation

(A few lines. Link to the file that holds each fact instead of restating it.)

## Next actions

See [OPEN.md](OPEN.md). List the top three or so here by ID (O-001) with one line each.

## Blockers

None recorded.

## Detailed trackers

- [Open items](OPEN.md)
- [Claim ledger](%s)
- [Chronology](CHRONOLOGY.md)
- [Source manifest](SOURCES.csv)
""" % ledger
    return "\n".join(fm) + "\n" + body


def claude_md(name, ledger, tracks):
    skills = []
    types = {t["type"] for t in tracks} | {"general"}
    for r in load_seeds():
        if r["type"] in types:
            for s in re.findall(r"bayou:[a-z0-9-]+", r["closes_with"]):
                if s not in skills:
                    skills.append(s)
    return """# CLAUDE.md

Rules for working in this project folder: %s. The layout follows the bayou plugin's
`references/project-layout.md`.

- **Claim ledger:** `%s`. Facts live there once; other files cite it and do not restate it.
- **Open items:** `OPEN.md`. It is append-only, and every status change gets a dated log line with
  evidence.
- **Chronology:** `CHRONOLOGY.md`. **Source manifest:** `SOURCES.csv` says which file to cite.
- **Working files** (OCR scratch, logs, bulk downloads) go in `_work/`.

## Citing sources

- Cite the PDF; search the `.txt`. Text files mark pages `=== PAGE n ===`.
- Check numbers, names, lot designations and map values against the page image before quoting them.
- Label each claim's record layer: record, extra-record, third-party, unverified or inference.

## Goals and limits

(What the user is trying to achieve, who the allies are and where their goals differ, and what
Claude must not do: send, post, sign, pay.)

## Skills this project's tracks draw on

%s
""" % (name, ledger, "\n".join("- `%s`" % s for s in skills))


FACTS_MD = """# Claim ledger

One entry per sourced claim. Other files cite this ledger by ID (`FACTS.md F-001`) instead of
restating the claim. When sources conflict, record both values side by side and open an item in
OPEN.md; never overwrite one with the other.

Layers:

- `record`: in the decision-maker's record.
- `extra-record`: our own evidence, not before the agency until submitted.
- `third-party`: someone else's claim.
- `unverified`: captions, raw OCR or a visual reading not yet checked.
- `inference`: our reasoning from other entries. Name the entries it rests on.

| ID | Claim | Source (doc, page) | Layer | Checked | Public use |
|---|---|---|---|---|---|
"""

CHRONO_MD = """# Chronology

Dated events with record citations. Keep the rows in date order.

| Date | Event | Record | Track |
|---|---|---|---|
"""

SOURCES_HEADER = "file,canonical,cite_as,text,variants,retrieved,url,layer,sensitive,note\n"


def cmd_init(a):
    root = Path(a.root).expanduser()
    refuse_plugin(root)
    root.mkdir(parents=True, exist_ok=True)
    tracks = [parse_track_arg(t) for t in a.track]
    for t in tracks:
        if t["type"] not in seed_types():
            sys.exit("unknown track type %r; known: %s" % (t["type"], ", ".join(seed_types())))
    if not re.match(r"^[a-z0-9][a-z0-9-]*$", a.id):
        sys.exit("--id must be lowercase letters, digits and hyphens")
    ledger = a.claim_ledger or "FACTS.md"
    today = as_date(a.date) or dt.date.today()
    created, kept = [], []

    def make(name, content):
        p = root / name
        if p.exists():
            kept.append(name)
            return False
        p.write_text(content, encoding="utf-8")
        created.append(name)
        return True

    make("PROJECT.md", project_md(a.id, a.name, a.status, a.priority, tracks, ledger))
    make("CLAUDE.md", claude_md(a.name, ledger, tracks))
    if ledger == "FACTS.md":
        make("FACTS.md", FACTS_MD)
    make("CHRONOLOGY.md", CHRONO_MD)
    make("SOURCES.csv", SOURCES_HEADER)
    open_new = not (root / "OPEN.md").exists()
    seeded = 0
    if open_new:
        (root / "OPEN.md").write_text(OPEN_HEADER, encoding="utf-8")
        created.append("OPEN.md")
    else:
        kept.append("OPEN.md")
    if not a.no_seed:
        seeded += seed_track(root, "general", "general", today, read_open(root) or [])
        for t in tracks:
            seeded += seed_track(root, t["id"], t["type"], today, read_open(root) or [])
    out = {"root": str(root), "created": created, "kept_existing": kept, "seeded_items": seeded}
    if "PROJECT.md" in kept and tracks:
        out["add_to_project_md"] = "tracks:\n" + "".join(
            "  - id: %s\n    type: %s\n    decision: %s\n    decision_maker: %s\n    clock: %s\n"
            % (t["id"], t["type"], yq(t["decision"]), yq(t["decision_maker"]), t["clock"] or "null") for t in tracks)
    print(json.dumps(out, indent=2))


def cmd_seed(a):
    root = Path(a.root).expanduser()
    refuse_plugin(root)
    today = as_date(a.date) or dt.date.today()
    n = seed_track(root, a.track, a.type, today, read_open(root) or [])
    print(json.dumps({"track": a.track, "type": a.type, "seeded_items": n}))


def cmd_add(a):
    root = Path(a.root).expanduser()
    refuse_plugin(root)
    if a.kind not in KINDS:
        sys.exit("--kind must be one of %s" % ", ".join(KINDS))
    if a.status not in ITEM_STATUSES or a.status in CLOSED:
        sys.exit("--status for a new item must be open, lead, deferred or blocked")
    items = read_open(root)
    if items is None:
        (root / "OPEN.md").write_text(OPEN_HEADER, encoding="utf-8")
        items = []
    known = {i["id"] for i in items}
    for d in re.findall(r"O-\d+", a.depends_on or ""):
        if d not in known:
            sys.exit("depends-on %s is not in OPEN.md" % d)
    oid = "O-%03d" % next_id(items)
    today = as_date(a.date) or dt.date.today()
    text = render_item(oid, a.question.strip(), a.track, a.kind, a.status, a.bears_on, a.closes_with, a.depends_on,
                       today.isoformat())
    if a.source:
        text = text.rstrip("\n") + "\n  - %s new: %s\n" % (today.isoformat(), a.source)
    with open(root / "OPEN.md", "a", encoding="utf-8") as f:
        f.write(text)
    print(oid)


def cmd_set_status(a):
    root = Path(a.root).expanduser()
    refuse_plugin(root)
    if a.status not in ITEM_STATUSES:
        sys.exit("status must be one of %s" % ", ".join(ITEM_STATUSES))
    if a.status == "resolved" and not a.answer:
        sys.exit("a resolved item needs --answer (a link to where the answer now lives)")
    if not a.evidence.strip():
        sys.exit("--evidence is required")
    p = root / "OPEN.md"
    lines = p.read_text(encoding="utf-8").split("\n")
    start = next((i for i, l in enumerate(lines) if (m := ITEM_HEAD.match(l)) and m.group(1) == a.item), None)
    if start is None:
        sys.exit("%s is not in OPEN.md" % a.item)
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("#")), len(lines))
    old = None
    log_at = None
    for i in range(start + 1, end):
        f = FIELD.match(lines[i])
        if f and f.group(1) == "status":
            old = f.group(2).strip()
            lines[i] = "- status: %s" % a.status
        elif f and f.group(1) == "answer" and a.answer:
            prev = f.group(2).strip()
            lines[i] = "- answer: %s" % (a.answer if not prev else prev + "; " + a.answer)
        elif f and f.group(1) == "log":
            log_at = i
    if old is None:
        sys.exit("%s has no status line; fix it by hand" % a.item)
    today = as_date(a.date) or dt.date.today()
    entry = "  - %s %s → %s: %s" % (today.isoformat(), old, a.status, a.evidence.strip())
    if log_at is None:
        insert = end
        while insert > start + 1 and not lines[insert - 1].strip():
            insert -= 1
        lines[insert:insert] = ["- log:", entry]
    else:
        insert = log_at + 1
        while insert < end and LOGLINE.match(lines[insert]):
            insert += 1
        lines.insert(insert, entry)
    p.write_text("\n".join(lines), encoding="utf-8")
    print("%s: %s → %s" % (a.item, old, a.status))


# ---------- audit ----------

def walk(root):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")
                             and not os.path.islink(os.path.join(dirpath, d)))
        for fn in sorted(filenames):
            p = Path(dirpath) / fn
            if not p.is_symlink():
                yield p


def finding(out, severity, code, msg, path=None, line=None):
    out.append({"severity": severity, "code": code, "message": msg, "path": path, "line": line})


def resolves(base, target):
    t = target.split("#", 1)[0].split("?", 1)[0]
    if not t or re.match(r"^[a-z][a-z0-9+.-]*:", t, re.I) or t.startswith("/"):
        return True
    from urllib.parse import unquote
    return (base / unquote(t)).exists()


def audit(root, as_of):
    out = []
    data, body, err = read_project(root)
    tracks = {}
    if err == "no PROJECT.md":
        finding(out, "error", "PROJECT-MISSING", "No PROJECT.md: this folder is not set up as a project (bayou:project init)")
    elif err:
        finding(out, "error", "FM-PARSE", "PROJECT.md frontmatter unreadable: %s" % err, "PROJECT.md")
    if data is not None:
        for k in ("id", "name", "status", "priority", "last_reviewed", "next_review", "milestones"):
            if k not in data:
                finding(out, "error", "FM-KEY", "PROJECT.md frontmatter has no %s" % k, "PROJECT.md")
        if data.get("status") not in STATUSES:
            finding(out, "error", "FM-STATUS", "status %r is not one of %s" % (data.get("status"), ", ".join(STATUSES)), "PROJECT.md")
        if data.get("priority") not in PRIORITIES:
            finding(out, "warn", "FM-PRIORITY", "priority %r is not one of %s" % (data.get("priority"), ", ".join(PRIORITIES)), "PROJECT.md")
        live_project = data.get("status") in ("active", "waiting", "paused")
        nr = as_date(data.get("next_review"))
        if live_project and nr and nr < as_of:
            finding(out, "warn", "REVIEW-DUE", "next_review %s has passed" % nr, "PROJECT.md")
        if live_project and data.get("last_reviewed") is None:
            finding(out, "info", "NEVER-REVIEWED", "last_reviewed is null", "PROJECT.md")
        for m in data.get("milestones") or []:
            if not isinstance(m, dict):
                continue
            d = as_date(m.get("date"))
            desc = (m.get("description") or "")[:90]
            if m.get("state") == "open" and d and d < as_of:
                finding(out, "warn", "MILESTONE-OVERDUE",
                        "open milestone %s is past: %s (close it if settled, or move the date)" % (d, desc), "PROJECT.md")
            if m.get("state") == "open" and len(m.get("description") or "") > 400:
                finding(out, "info", "MILESTONE-LONG", "milestone %s carries %d characters of narrative; move it to the topic file"
                        % (d, len(m.get("description"))), "PROJECT.md")
            src = m.get("source")
            if src and not resolves(root, src):
                finding(out, "error", "MILESTONE-SOURCE", "milestone source does not resolve: %s" % src, "PROJECT.md")
        for t in data.get("tracks") or []:
            if isinstance(t, dict) and t.get("id"):
                tracks[t["id"]] = t
        n_body = len([l for l in body.split("\n")])
        if n_body > PROJECT_BODY_BUDGET:
            finding(out, "warn", "PROJECT-LONG", "PROJECT.md body is %d lines (budget %d); move detail to topic files and link it"
                    % (n_body, PROJECT_BODY_BUDGET), "PROJECT.md")
        ms_dates = {as_date(m.get("date")) for m in (data.get("milestones") or []) if isinstance(m, dict)}
        ms_dates |= {as_date(t.get("clock")) for t in tracks.values()}
        loose = sorted({d for d in (as_date(x) for x in re.findall(r"\b\d{4}-\d{2}-\d{2}\b", body))
                        if d and d >= as_of and d not in ms_dates})
        if loose:
            finding(out, "info", "DATE-NOT-MILESTONE", "future dates in the body with no milestone or track clock: %s"
                    % ", ".join(d.isoformat() for d in loose[:8]), "PROJECT.md")
        for n, l in enumerate(body.split("\n"), 1):
            for t in MD_LINK.findall(l):
                if not resolves(root, t):
                    finding(out, "error", "PROJECT-LINK", "link does not resolve: %s" % t, "PROJECT.md")

    items = read_open(root)
    if items is None:
        finding(out, "info", "OPEN-MISSING", "No OPEN.md: open items have no single home (bayou:project init adds it without touching other files)")
        items = []
    ids = {}
    for it in items:
        f, where = it["fields"], ("OPEN.md", it["line"])
        if it["id"] in ids:
            finding(out, "error", "OPEN-DUP-ID", "%s appears twice (lines %d and %d)" % (it["id"], ids[it["id"]], it["line"]), *where)
        ids.setdefault(it["id"], it["line"])
        st = f.get("status", "")
        if st not in ITEM_STATUSES:
            finding(out, "error", "OPEN-STATUS", "%s status %r is not one of %s" % (it["id"], st, ", ".join(ITEM_STATUSES)), *where)
        if f.get("kind", "") not in KINDS:
            finding(out, "error", "OPEN-KIND", "%s kind %r is not one of %s" % (it["id"], f.get("kind", ""), ", ".join(KINDS)), *where)
        tr = f.get("track", "")
        if not tr:
            finding(out, "warn", "OPEN-TRACK", "%s has no track" % it["id"], *where)
        elif tracks and tr != "general" and tr not in tracks:
            finding(out, "warn", "OPEN-TRACK", "%s track %r is not declared in PROJECT.md tracks" % (it["id"], tr), *where)
        if st == "resolved" and not f.get("answer"):
            finding(out, "error", "OPEN-ANSWER", "%s is resolved but has no answer link" % it["id"], *where)
        if st not in ("open", "") and st in ITEM_STATUSES and not it["log"] and st != "lead":
            finding(out, "warn", "OPEN-LOG", "%s is %s with no dated log line saying why" % (it["id"], st), *where)
        if not f.get("closes-with") and st in LIVE:
            finding(out, "info", "OPEN-ROUTE", "%s says nothing about what would close it" % it["id"], *where)
    for it in items:
        for d in deps(it):
            if d not in ids:
                finding(out, "error", "OPEN-DEP", "%s depends on %s, which is not in OPEN.md" % (it["id"], d), "OPEN.md", it["line"])

    root_text = ""
    for p in sorted(root.glob("*.md")):
        root_text += p.read_text(encoding="utf-8", errors="replace") + "\n"
    root_text_dec = root_text.replace("%20", " ")
    root_md = [p.name for p in root.glob("*.md") if p.name not in SHARED_ROOT_FILES]
    if len(root_md) > 12:
        finding(out, "info", "ROOT-CLUTTER", "%d topic .md files sit at the root; topic work belongs in track or topic folders" % len(root_md))

    sizes = {}
    for p in walk(root):
        rel = p.relative_to(root).as_posix()
        name = p.name
        if BACKUP.search(name):
            finding(out, "warn", "BACKUP-COPY", "backup copy beside the original; write a -vN version instead, or move it to _work/", rel)
        if p.suffix == ".md":
            try:
                text = p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            nlines = text.count("\n") + 1
            if nlines > LONG_FILE_LINES and rel not in ("OPEN.md",):
                finding(out, "info", "LONG-FILE", "%d lines" % nlines, rel)
            # verification/ keeps its own queue (RESEARCH-TODO.md), which OPEN.md links rather than copies.
            if rel != "OPEN.md" and not rel.startswith("verification/"):
                for n, l in enumerate(text.split("\n"), 1):
                    if STRANDED.match(l):
                        finding(out, "info", "STRANDED-UNKNOWNS", "open-item heading outside OPEN.md: %s" % l.strip()[:100], rel, n)
            if "/" in rel and HUB_NAMES.match(name) and rel not in root_text_dec and rel.rsplit("/", 1)[0] + "/" not in root_text_dec:
                finding(out, "warn", "HUB-UNLINKED", "index or findings file that no root file links to", rel)
        try:
            sz = p.stat().st_size
        except OSError:
            continue
        if 0 < sz <= HASH_LIMIT_BYTES:
            sizes.setdefault(sz, []).append(p)
    for sz, ps in sizes.items():
        if len(ps) < 2 or sz < 1024:
            continue
        hashes = {}
        for p in ps:
            h = hashlib.sha256()
            try:
                with open(p, "rb") as f:
                    for chunk in iter(lambda: f.read(1 << 20), b""):
                        h.update(chunk)
            except OSError:
                continue
            hashes.setdefault(h.hexdigest(), []).append(p.relative_to(root).as_posix())
        for group in hashes.values():
            if len(group) > 1:
                finding(out, "info", "DUPLICATE", "byte-identical copies: %s; record the canonical one in SOURCES.csv"
                        % ", ".join(group), group[0])

    claude = root / "CLAUDE.md"
    ledger_named = claude.is_file() and re.search(r"claim ledger", claude.read_text(encoding="utf-8", errors="replace"), re.I)
    if not ledger_named and not (root / "FACTS.md").exists():
        finding(out, "info", "NO-LEDGER", "no claim ledger named in CLAUDE.md and no FACTS.md: facts have no single home")
    return out


SEV_ORDER = {"error": 0, "warn": 1, "info": 2}


def cmd_audit(a):
    root = Path(a.root).expanduser()
    as_of = as_date(a.as_of) or dt.date.today()
    out = sorted(audit(root, as_of), key=lambda f: (SEV_ORDER[f["severity"]], f["code"], f["path"] or "", f["line"] or 0))
    if a.json:
        print(json.dumps({"root": str(root), "as_of": as_of.isoformat(), "findings": out}, indent=2))
        return
    counts = {s: sum(1 for f in out if f["severity"] == s) for s in SEV_ORDER}
    print("Audit of %s as of %s: %d errors, %d warnings, %d notes" % (root, as_of, counts["error"], counts["warn"], counts["info"]))
    by_code = {}
    for f in out:
        by_code.setdefault((f["severity"], f["code"]), []).append(f)
    for (sev, code), fs in by_code.items():
        print("\n%s %s (%d)" % (sev.upper(), code, len(fs)))
        for f in fs[: a.max_per_code]:
            loc = (f["path"] or "") + (":%d" % f["line"] if f["line"] else "")
            print("  - %s%s" % (loc + "  " if loc else "", f["message"]))
        if len(fs) > a.max_per_code:
            print("  … %d more (use --json for all)" % (len(fs) - a.max_per_code))


# ---------- next / summary ----------

def rank(root, as_of):
    data, _, _ = read_project(root)
    data = data or {}
    tracks = {t["id"]: t for t in (data.get("tracks") or []) if isinstance(t, dict) and t.get("id")}
    items = read_open(root) or []
    by_id = {i["id"]: i for i in items}
    live = [i for i in items if i["fields"].get("status") in LIVE]
    dependents = {}
    for i in live:
        for d in deps(i):
            dependents.setdefault(d, set()).add(i["id"])

    def fan(oid, seen=None):
        seen = seen or set()
        for d in dependents.get(oid, ()):
            if d not in seen:
                seen.add(d)
                fan(d, seen)
        return seen

    ranked = []
    for i in live:
        f = i["fields"]
        reasons, score = [], 0.0
        t = tracks.get(f.get("track"))
        clock = as_date(t.get("clock")) if t else None
        if clock:
            days = (clock - as_of).days
            if days < 0:
                reasons.append("track clock %s has passed; update it in PROJECT.md" % clock)
            else:
                # A clock inside a month outranks any amount of fan-out: missing it ends the track.
                score += 12 if days <= 14 else 8 if days <= 30 else 3 if days <= 90 else 0
                reasons.append("track clock in %d days (%s)" % (days, clock))
        unblocks = len(fan(i["id"]))
        if unblocks:
            score += min(unblocks, 6)
            reasons.append("unblocks %d item%s" % (unblocks, "s" if unblocks > 1 else ""))
        waiting = [d for d in deps(i) if d in by_id and by_id[d]["fields"].get("status") not in CLOSED]
        if waiting:
            score -= 4
            reasons.append("waits on %s" % ", ".join(waiting))
        if f.get("status") == "blocked":
            score -= 3
            reasons.append("blocked")
        if f.get("kind") == "records":
            score += 1
            reasons.append("records take weeks; start early")
        if f.get("kind") == "lead":
            reasons.append("lead: check before relying on it")
        if not f.get("bears-on"):
            score -= 1
            reasons.append("bears on nothing stated")
        ranked.append({"id": i["id"], "title": i["title"], "track": f.get("track"), "kind": f.get("kind"),
                       "status": f.get("status"), "closes_with": f.get("closes-with", ""), "score": score,
                       "ready": not waiting, "why": reasons})
    ranked.sort(key=lambda r: (-r["score"], r["id"]))
    return data, tracks, ranked


def cmd_next(a):
    root = Path(a.root).expanduser()
    as_of = as_date(a.as_of) or dt.date.today()
    data, tracks, ranked = rank(root, as_of)
    claude_items = [r for r in ranked if r["kind"] != "user"][: a.limit]
    user_items = [r for r in ranked if r["kind"] == "user"][: a.limit]
    if a.json:
        print(json.dumps({"as_of": as_of.isoformat(), "next": claude_items, "for_the_user": user_items}, indent=2))
        return
    print("Next on %s (as of %s)" % (data.get("name") or root.name, as_of))
    for r in claude_items:
        print("\n%s [%s/%s/%s] %s\n  closes with: %s\n  why: %s" % (r["id"], r["track"], r["kind"], r["status"], r["title"],
                                                                   r["closes_with"] or "(not stated)", "; ".join(r["why"]) or "-"))
    if user_items:
        print("\nFor the user:")
        for r in user_items:
            print("  %s %s (%s)" % (r["id"], r["title"], r["closes_with"] or "-"))


def summary_line(root, as_of):
    """One line for the SessionStart hook, or None when the folder is not a bayou project."""
    if not (root / "PROJECT.md").is_file() or not (root / "OPEN.md").is_file():
        return None
    data, _, err = read_project(root)
    if err or not data:
        return None
    items = read_open(root) or []
    live = [i for i in items if i["fields"].get("status") in LIVE]
    blocked = sum(1 for i in live if i["fields"].get("status") == "blocked")
    for_user = sum(1 for i in live if i["fields"].get("kind") == "user")
    overdue = sum(1 for m in (data.get("milestones") or []) if isinstance(m, dict) and m.get("state") == "open"
                  and (as_date(m.get("date")) or dt.date.max) < as_of)
    clocks = sorted((as_date(t.get("clock")), t.get("id")) for t in (data.get("tracks") or [])
                    if isinstance(t, dict) and as_date(t.get("clock")) and as_date(t.get("clock")) >= as_of)
    upcoming = sorted([(as_date(m.get("date")), "milestone") for m in (data.get("milestones") or [])
                       if isinstance(m, dict) and m.get("state") == "open" and as_date(m.get("date"))
                       and as_date(m.get("date")) >= as_of] + clocks)
    nxt = ("; next date %s (%s)" % upcoming[0]) if upcoming else ""
    return ("Bayou project %s: %d open item%s (%d blocked, %d for the user), %d overdue milestone%s%s. "
            "Run /bayou:project next to rank what to do." % (data.get("name") or root.name, len(live), "" if len(live) == 1 else "s",
                                                              blocked, for_user, overdue, "" if overdue == 1 else "s", nxt))


def cmd_summary(a):
    line = summary_line(Path(a.root).expanduser(), as_date(a.as_of) or dt.date.today())
    if line:
        print(line)


def cmd_types(a):
    rows = load_seeds()
    for t in seed_types():
        n = sum(1 for r in rows if r["type"] == t)
        print("%-14s %2d seed items" % (t, n))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("init")
    p.add_argument("root")
    p.add_argument("--id", required=True)
    p.add_argument("--name", required=True)
    p.add_argument("--status", default="active", choices=STATUSES)
    p.add_argument("--priority", default="normal", choices=PRIORITIES)
    p.add_argument("--track", action="append", default=[], help="ID:TYPE[:DECISION[:DECISION_MAKER[:CLOCK]]]")
    p.add_argument("--claim-ledger", help="path of an existing claim ledger, if not FACTS.md")
    p.add_argument("--no-seed", action="store_true")
    p.add_argument("--date")
    p.set_defaults(fn=cmd_init)

    p = sub.add_parser("seed")
    p.add_argument("root")
    p.add_argument("--track", required=True)
    p.add_argument("--type", required=True)
    p.add_argument("--date")
    p.set_defaults(fn=cmd_seed)

    p = sub.add_parser("add")
    p.add_argument("root")
    p.add_argument("--track", required=True)
    p.add_argument("--kind", required=True)
    p.add_argument("--question", required=True)
    p.add_argument("--bears-on", default="")
    p.add_argument("--closes-with", default="")
    p.add_argument("--depends-on", default="")
    p.add_argument("--status", default="open")
    p.add_argument("--source", help="where the item came from (file and section, skill run)")
    p.add_argument("--date")
    p.set_defaults(fn=cmd_add)

    p = sub.add_parser("set-status")
    p.add_argument("root")
    p.add_argument("item")
    p.add_argument("status")
    p.add_argument("--evidence", required=True)
    p.add_argument("--answer")
    p.add_argument("--date")
    p.set_defaults(fn=cmd_set_status)

    p = sub.add_parser("audit")
    p.add_argument("root")
    p.add_argument("--json", action="store_true")
    p.add_argument("--as-of")
    p.add_argument("--max-per-code", type=int, default=12)
    p.set_defaults(fn=cmd_audit)

    p = sub.add_parser("next")
    p.add_argument("root")
    p.add_argument("--json", action="store_true")
    p.add_argument("--as-of")
    p.add_argument("--limit", type=int, default=5)
    p.set_defaults(fn=cmd_next)

    p = sub.add_parser("summary")
    p.add_argument("root")
    p.add_argument("--as-of")
    p.set_defaults(fn=cmd_summary)

    p = sub.add_parser("types")
    p.set_defaults(fn=cmd_types)

    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
