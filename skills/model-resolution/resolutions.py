#!/usr/bin/env python3
"""Tracker of local bodies that have taken up a resolution (or a binding measure) on a project.

One CSV in the user's project. Stdlib only. Commands: init, add, set, list, render, check.
"""
import argparse
import csv
import io
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # the plugin folder may be a read-only snapshot
HERE = Path(__file__).resolve().parent
PLUGIN_ROOT = HERE.parents[1]
KNOWN = HERE / "known.csv"
# A topic folder, not the root: project-layout keeps the root for the shared files.
DEFAULT_NAME = "resolution/resolutions.csv"

COLUMNS = ["id", "body", "parish", "body_type", "instrument", "date", "number", "title", "topic",
           "position", "status", "vote", "source_url", "source_kind", "note"]
BODY_TYPES = ("police_jury", "parish_council", "municipal", "school_board", "other")
INSTRUMENTS = ("resolution", "ordinance", "moratorium")
BINDING = ("ordinance", "moratorium")
STATUSES = ("asked", "sponsor", "agenda", "committee", "passed", "failed", "tabled", "withdrawn",
            "rescinded", "enjoined")
# Statuses that claim something happened at a meeting or in court, so a source must back them.
OUTCOMES = ("passed", "failed", "tabled", "withdrawn", "rescinded", "enjoined")
# Rescinded and enjoined rows were adopted first; they count as having passed for "who acted".
ADOPTED = ("passed", "rescinded", "enjoined")
SOURCE_KINDS = ("minutes", "legal_notice", "certified_copy", "agenda", "court_ruling", "bill_text",
                "press")
# What shows a body actually adopted something. An agenda shows only that it was scheduled.
PRIMARY = ("minutes", "legal_notice", "certified_copy", "court_ruling")
SECONDHAND = ("press", "bill_text")
DATE_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])(-(0[1-9]|[12]\d|3[01]))?$")


# ---------- files ----------

def inside_plugin(p):
    r = Path(p).resolve()
    return r == PLUGIN_ROOT or PLUGIN_ROOT in r.parents


def find_project_root(start):
    """Nearest folder at or above start, below $HOME, that holds PROJECT.md (references/project-layout.md)."""
    home = Path.home().resolve()
    p = Path(start).resolve()
    for d in [p, *p.parents]:
        if d == home or home not in d.parents:
            break
        if (d / "PROJECT.md").is_file():
            return d
    return None


def tracker_path(arg_file, cwd=None):
    if arg_file:
        path = Path(arg_file)
    else:
        root = find_project_root(cwd or Path.cwd())
        if root is None:
            sys.exit("No PROJECT.md found here or above. Pass --file <path>, or set the project up "
                     "with bayou:project init.")
        path = root / DEFAULT_NAME
    if inside_plugin(path):
        sys.exit("%s is inside the plugin. The tracker holds campaign details and goes in the "
                 "user's project folder." % path)
    return path


def read_rows(path):
    with open(path, newline="", encoding="utf-8") as f:
        rdr = csv.DictReader(f)
        missing = [c for c in COLUMNS if c not in (rdr.fieldnames or [])]
        if missing:
            sys.exit("%s lacks columns: %s" % (path, ", ".join(missing)))
        return [{c: (r.get(c) or "").strip() for c in COLUMNS} for r in rdr]


def write_rows(path, rows):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(str(path) + ".tmp")
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        for r in rows:
            w.writerow({c: r.get(c, "") for c in COLUMNS})
    tmp.replace(path)


def next_id(rows):
    n = 0
    for r in rows:
        m = re.match(r"^R(\d+)$", r["id"])
        if m:
            n = max(n, int(m.group(1)))
    return "R%03d" % (n + 1)


# ---------- validation ----------

def problems(rows):
    """Return (errors, warnings), each a list of (id, message)."""
    errs, warns = [], []
    seen = set()
    for i, r in enumerate(rows, 2):
        rid = r["id"] or "line %d" % i
        if not r["id"]:
            errs.append((rid, "no id"))
        elif r["id"] in seen:
            errs.append((rid, "duplicate id"))
        seen.add(r["id"])
        for col, allowed in (("body_type", BODY_TYPES), ("instrument", INSTRUMENTS),
                             ("status", STATUSES)):
            if r[col] not in allowed:
                errs.append((rid, "%s %r is not one of %s" % (col, r[col], ", ".join(allowed))))
        if r["source_kind"] and r["source_kind"] not in SOURCE_KINDS:
            errs.append((rid, "source_kind %r is not one of %s" % (r["source_kind"], ", ".join(SOURCE_KINDS))))
        if not r["body"]:
            errs.append((rid, "no body"))
        if r["date"] and not DATE_RE.match(r["date"]):
            errs.append((rid, "date %r is not YYYY-MM-DD or YYYY-MM" % r["date"]))
        if r["status"] in OUTCOMES:
            if not r["source_url"] or not r["source_kind"]:
                errs.append((rid, "status %s needs a source_url and source_kind" % r["status"]))
            elif r["source_kind"] in SECONDHAND:
                warns.append((rid, "%s rests on %s only: confirm in the body's minutes before citing"
                              % (r["status"], r["source_kind"])))
            elif r["status"] == "passed" and r["source_kind"] == "agenda":
                warns.append((rid, "an agenda shows the item was scheduled, not that it passed"))
            if not r["date"]:
                warns.append((rid, "no date"))
        if r["instrument"] in BINDING and r["status"] == "passed":
            warns.append((rid, "binding %s: see Livingston (enjoined) and Allen (rescinded) in SKILL.md; "
                          "counsel, not this skill" % r["instrument"]))
    return errs, warns


def is_model(r):
    """A row fit to show as a model: an adopted non-binding resolution with a primary source."""
    return (r["instrument"] == "resolution" and r["status"] == "passed"
            and r["source_kind"] in PRIMARY and bool(r["source_url"]))


# ---------- commands ----------

def cmd_init(a):
    path = tracker_path(a.file)
    if path.exists():
        sys.exit("%s exists; use add or set." % path)
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    if a.seed:
        for r in read_rows(KNOWN):
            r["id"] = next_id(rows)
            rows.append(r)
    write_rows(path, rows)
    print("wrote %s (%d rows)" % (path, len(rows)))


def row_from_args(a, base=None):
    r = dict(base) if base else {c: "" for c in COLUMNS}
    for c in COLUMNS[1:]:
        v = getattr(a, c, None)
        if v is not None:
            r[c] = v.strip()
    return r


def cmd_add(a):
    path = tracker_path(a.file)
    rows = read_rows(path) if path.exists() else []
    r = row_from_args(a)
    r["instrument"] = r["instrument"] or "resolution"
    r["status"] = r["status"] or "asked"
    r["id"] = next_id(rows)
    errs, _ = problems(rows + [r])
    mine = [m for rid, m in errs if rid == r["id"]]
    if mine:
        sys.exit("not added: " + "; ".join(mine))
    rows.append(r)
    write_rows(path, rows)
    print(r["id"])


def cmd_set(a):
    path = tracker_path(a.file)
    rows = read_rows(path)
    for i, r in enumerate(rows):
        if r["id"] == a.id:
            new = row_from_args(a, r)
            errs, _ = problems([new])
            if errs:
                sys.exit("not changed: " + "; ".join(m for _, m in errs))
            rows[i] = new
            write_rows(path, rows)
            print("updated %s" % a.id)
            return
    sys.exit("no row %s" % a.id)


def select(rows, a):
    out = []
    for r in rows:
        if a.parish and r["parish"].lower() != a.parish.lower():
            continue
        if a.status and r["status"] != a.status:
            continue
        if a.topic and r["topic"] != a.topic:
            continue
        if a.body_type and r["body_type"] != a.body_type:
            continue
        out.append(r)
    return sorted(out, key=lambda r: (r["date"], r["id"]))


def readable_path(arg_file):
    """Reading is allowed anywhere, including the plugin's own known.csv; only writes are fenced."""
    return Path(arg_file) if arg_file else tracker_path(None)


def cmd_list(a):
    rows = select(read_rows(readable_path(a.file)), a)
    w = csv.writer(sys.stdout)
    w.writerow(["id", "date", "body", "instrument", "status", "position", "source_kind"])
    for r in rows:
        w.writerow([r["id"], r["date"], r["body"], r["instrument"], r["status"], r["position"], r["source_kind"]])


def md_cell(s):
    return s.replace("|", "\\|").replace("\n", " ")


def table(rows):
    out = ["| Date | Body | Title | Position | Status | Vote | Source |", "|---|---|---|---|---|---|---|"]
    for r in rows:
        src = "[%s](%s)" % (r["source_kind"] or "source", r["source_url"]) if r["source_url"] else "none"
        title = r["title"] + (" (No. %s)" % r["number"] if r["number"] else "")
        out.append("| " + " | ".join(md_cell(x) for x in (
            r["date"], r["body"], title, r["position"], r["status"], r["vote"], src)) + " |")
        if r["note"]:
            out.append("| | | ↳ " + md_cell(r["note"]) + " | | | | |")
    return out


def render(rows):
    rows = sorted(rows, key=lambda r: (r["date"], r["id"]))
    models = [r for r in rows if is_model(r)]
    binding = [r for r in rows if r["instrument"] in BINDING]
    rest = [r for r in rows if r not in models and r not in binding]
    buf = io.StringIO()
    p = lambda s="": print(s, file=buf)  # noqa: E731
    p("# Resolutions tracker")
    p()
    p("## Models: adopted non-binding resolutions with a primary source")
    p()
    p("\n".join(table(models)) if models else "None yet.")
    p()
    p("## Binding measures: cautions, not models")
    p()
    p("Ordinances and moratoria. Check status and any ruling before mentioning one; never offer one as a model.")
    p()
    p("\n".join(table(binding)) if binding else "None.")
    p()
    p("## Everything else (in progress, press-only, not adopted)")
    p()
    p("\n".join(table(rest)) if rest else "None.")
    return buf.getvalue()


def cmd_render(a):
    sys.stdout.write(render(select(read_rows(readable_path(a.file)), a)))


def cmd_check(a):
    errs, warns = problems(read_rows(readable_path(a.file)))
    for rid, m in errs:
        print("ERROR %s: %s" % (rid, m))
    for rid, m in warns:
        print("WARN  %s: %s" % (rid, m))
    print("%d error(s), %d warning(s)" % (len(errs), len(warns)))
    return 1 if errs else 0


def build_parser():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def with_file(p):
        p.add_argument("--file", help="tracker CSV (default: <project root>/%s)" % DEFAULT_NAME)
        return p

    def with_fields(p):
        p.add_argument("--body")
        p.add_argument("--parish")
        p.add_argument("--body-type", dest="body_type", choices=BODY_TYPES)
        p.add_argument("--instrument", choices=INSTRUMENTS)
        p.add_argument("--date")
        p.add_argument("--number")
        p.add_argument("--title")
        p.add_argument("--topic")
        p.add_argument("--position", help="semicolon-separated, e.g. oppose;delay;hearing")
        p.add_argument("--status", choices=STATUSES)
        p.add_argument("--vote")
        p.add_argument("--source-url", dest="source_url")
        p.add_argument("--source-kind", dest="source_kind", choices=SOURCE_KINDS)
        p.add_argument("--note")
        return p

    def with_filters(p):
        p.add_argument("--parish")
        p.add_argument("--status", choices=STATUSES)
        p.add_argument("--topic")
        p.add_argument("--body-type", dest="body_type", choices=BODY_TYPES)
        return p

    p = with_file(sub.add_parser("init", help="create the tracker"))
    p.add_argument("--seed", action="store_true", help="copy known.csv's rows in")
    p.set_defaults(fn=cmd_init)
    with_fields(with_file(sub.add_parser("add", help="add a row"))).set_defaults(fn=cmd_add)
    p = with_fields(with_file(sub.add_parser("set", help="change fields of a row")))
    p.add_argument("id")
    p.set_defaults(fn=cmd_set)
    with_filters(with_file(sub.add_parser("list", help="CSV summary"))).set_defaults(fn=cmd_list)
    with_filters(with_file(sub.add_parser("render", help="Markdown tracker"))).set_defaults(fn=cmd_render)
    with_file(sub.add_parser("check", help="validate; exit 1 on errors")).set_defaults(fn=cmd_check)
    return ap


def main(argv=None):
    a = build_parser().parse_args(argv)
    return a.fn(a) or 0


if __name__ == "__main__":
    sys.exit(main())
