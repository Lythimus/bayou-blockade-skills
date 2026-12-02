#!/usr/bin/env python3
"""Report which bayou skills and shared references are due for re-verification.

Reads the `metadata:` freshness keys from skills/*/SKILL.md and references/*.md (schema in the
README's Freshness section) and works out a due date for each from two kinds of staleness:

  access   endpoints, portals and page layouts drift; freshness-cadence says how often to re-check
  editions the data itself is re-issued on its own cycle (a 6-year master plan, an annual inventory,
           a legislative session); freshness-sources records the edition in use and when the next
           one is expected, so a skill is flagged once a newer edition should exist

It also lists the oldest inline-dated claim ("verified 2026-06-09", "as of 2026-08-20") in each
body, since those are the specific facts that go stale first.

The basis date is labelled so an edit is never presented as a verification:
  verified   freshness-verified, set only after someone re-checked the live sources
  committed  the file's last git commit (no recorded verification)
  edited     the file has uncommitted changes, or is not in git; its mtime is used

Usage:
  python3 -I freshness.py                 # every file, most overdue first
  python3 -I freshness.py --due-within 60 # only overdue or due in the next 60 days
  python3 -I freshness.py --missing       # files with no valid freshness block
  python3 -I freshness.py --lint          # exit 1 on any schema error
  python3 -I freshness.py --json
"""
import argparse
import calendar
import datetime as dt
import json
import re
import subprocess
import sys
from pathlib import Path

CADENCE_MONTHS = {"quarterly": 3, "semiannual": 6, "annual": 12, "evergreen": None}
KEYS = {"freshness-cadence", "freshness-watch", "freshness-sources", "freshness-review-by", "freshness-verified"}
# Release cycle of a data source the skill depends on: Ny / Nm, or a word for sources with no
# fixed period. Used for display and lint only; the next-expected date is what drives "due".
CYCLE_RE = re.compile(r"^(?:\d+(?:\.\d+)?[ym]|annual|semiannual|quarterly|monthly|weekly|daily|continuous|irregular|session|final)$")
# A date counts as a dated claim only when a verification word sits just before it, so dates
# that are data (filing dates, table rows) don't masquerade as checks.
CLAIM_RE = re.compile(
    r"(?i)\b(?:verified|confirmed|checked|tested|as of|status as of|read on|retrieved)\b"
    r"[^\n]{0,40}?\b(\d{4}-\d{2}-\d{2})\b")


def parse_frontmatter(text):
    """Return (frontmatter dict with a nested 'metadata' dict, 1-based line where the body starts).

    Only flat `key: value` lines and one level of `metadata:` children are read, which is all the
    schema uses; a full YAML parser would add a dependency for nothing.
    """
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        return {}, 1
    fm, meta, in_meta = {}, {}, False
    for i, line in enumerate(lines[1:], start=2):
        if line.strip() == "---":
            if meta:
                fm["metadata"] = meta
            return fm, i + 1
        if in_meta and line.startswith((" ", "\t")):
            key, _, val = line.strip().partition(":")
            meta[key.strip()] = _unquote(val.strip())
            continue
        in_meta = False
        if line and not line.startswith((" ", "\t")) and ":" in line:
            key, _, val = line.partition(":")
            key = key.strip()
            if key == "metadata" and not val.strip():
                in_meta = True
            else:
                fm[key] = _unquote(val.strip())
    return {}, 1


def _unquote(val):
    if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
        return val[1:-1]
    return val


def _date(val):
    try:
        return dt.date.fromisoformat(val)
    except (TypeError, ValueError):
        return None


def inline_claims(text, body_line):
    """[(line number, date, snippet)] for dated verification claims in the body."""
    out = []
    for n, line in enumerate(text.split("\n"), start=1):
        if n < body_line:
            continue
        for m in CLAIM_RE.finditer(line):
            d = _date(m.group(1))
            if d:
                out.append((n, d, line.strip()[:100]))
    return out


def _loose_date(val):
    """YYYY, YYYY-MM or YYYY-MM-DD -> the first day it could mean (a new edition may land then)."""
    val = (val or "").strip()
    for fmt, fix in (("%Y-%m-%d", ""), ("%Y-%m", "-01"), ("%Y", "-01-01")):
        try:
            dt.datetime.strptime(val, fmt)
            return dt.date.fromisoformat(val + fix)
        except ValueError:
            continue
    return None


def parse_sources(val):
    """'Name | cycle | edition | next; ...' -> [{name, cycle, edition, next, next_date}], [errors].

    `next` is when the following edition is expected (YYYY, YYYY-MM or YYYY-MM-DD), or '-' when
    none is expected (a final or withdrawn dataset, or an irregular one with no announced date).
    """
    out, errs = [], []
    for entry in (val or "").split(";"):
        if not entry.strip():
            continue
        parts = [p.strip() for p in entry.split("|")]
        if len(parts) != 4:
            errs.append("freshness-sources entry needs 'name | cycle | edition | next': %r" % entry.strip())
            continue
        name, cycle, edition, nxt = parts
        if not CYCLE_RE.match(cycle):
            errs.append("freshness-sources cycle %r for %s is not Ny/Nm or a known word" % (cycle, name))
        nd = None if nxt in ("-", "none", "") else _loose_date(nxt)
        if nxt not in ("-", "none", "") and nd is None:
            errs.append("freshness-sources next %r for %s is not YYYY[-MM[-DD]] or '-'" % (nxt, name))
        out.append({"name": name, "cycle": cycle, "edition": edition, "next": nxt,
                    "next_date": nd.isoformat() if nd else None})
    return out, errs


def add_months(d, months):
    y, m = divmod(d.month - 1 + months, 12)
    y, m = d.year + y, m + 1
    return dt.date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def due_date(cadence, basis_date, review_by, source_dates=()):
    """Earliest of: basis + cadence, review-by, and each source's next expected edition.

    Evergreen skills have no access cadence, but a source date or review-by still applies.
    """
    months = CADENCE_MONTHS.get(cadence)
    cands = [add_months(basis_date, months)] if months is not None else []
    cands += [d for d in (review_by, *source_dates) if d]
    return min(cands) if cands else None


def due_reason(cadence, basis_date, review_by, sources):
    """Which input set the due date, for the report."""
    months = CADENCE_MONTHS.get(cadence)
    cands = [(add_months(basis_date, months), "re-check")] if months is not None else []
    if review_by:
        cands.append((review_by, "review-by"))
    cands += [(dt.date.fromisoformat(x["next_date"]), "new " + x["name"]) for x in sources if x["next_date"]]
    return min(cands)[1] if cands else ""


def status(due, today, window):
    if due is None:
        return "evergreen"
    if due < today:
        return "OVERDUE"
    if (due - today).days <= window:
        return "due-soon"
    return "ok"


def basis(meta, git_state, commit, mtime):
    v = _date(meta.get("freshness-verified"))
    if v:
        return "verified", v
    if git_state == "clean" and commit:
        return "committed", commit
    return "edited", mtime


def lint_meta(meta, today):
    errs = []
    for k in meta:
        if k.startswith("freshness") and k not in KEYS:
            errs.append("unknown key %s" % k)
    cadence = meta.get("freshness-cadence")
    if cadence not in CADENCE_MONTHS:
        errs.append("freshness-cadence must be one of %s (got %r)" % ("|".join(CADENCE_MONTHS), cadence))
    elif cadence != "evergreen" and not meta.get("freshness-watch", "").strip():
        errs.append("freshness-watch is required unless evergreen")
    errs += parse_sources(meta.get("freshness-sources"))[1]
    for k in ("freshness-review-by", "freshness-verified"):
        if k in meta and not _date(meta[k]):
            errs.append("%s is not a YYYY-MM-DD date: %r" % (k, meta[k]))
    v = _date(meta.get("freshness-verified"))
    if v and v > today:
        errs.append("freshness-verified is in the future")
    return errs


META_LINE = re.compile(r"^(?:metadata:\s*|[ \t]+freshness-[a-z-]+:.*)$")


def strip_meta(text):
    """Text with the freshness metadata removed, so edits to it alone don't reset the basis date.

    A frontmatter block left holding nothing (a shared reference whose only frontmatter is the
    freshness block) is dropped entirely.
    """
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        return text.lstrip("\n")
    try:
        end = lines.index("---", 1)
    except ValueError:
        return text.lstrip("\n")
    head = [ln for ln in lines[1:end] if not META_LINE.match(ln)]
    rest = "\n".join(lines[end + 1:]).lstrip("\n")
    return ("---\n" + "\n".join(head) + "\n---\n" + rest) if head else rest


def substantive_patch(patch_lines):
    """True if a diff touches anything besides freshness metadata and frontmatter fences."""
    for ln in patch_lines:
        if ln.startswith(("+++ ", "--- ")):
            continue
        if ln[:1] in "+-":
            content = ln[1:]
            if content.strip() in ("", "---") or META_LINE.match(content):
                continue
            return True
    return False


def _git(root, *args):
    try:
        r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=30)
        return r.stdout if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def _last_substantive_commit(root, rel):
    """Date of the newest commit that changed the file beyond its freshness metadata."""
    out = _git(root, "log", "--format=@@COMMIT %cs", "-p", "--no-color", "--unified=0", "--", rel)
    if not out:
        return None
    commits, cur = [], None
    for ln in out.split("\n"):
        if ln.startswith("@@COMMIT "):
            cur = (_date(ln.split()[1]), [])
            commits.append(cur)
        elif cur is not None:
            cur[1].append(ln)
    for d, patch in commits:
        if substantive_patch(patch):
            return d
    return commits[-1][0] if commits else None


def _git_info(root, rels):
    """({rel: last substantive commit date}, {rels whose content differs from HEAD or untracked}).

    A working-tree change that touches only freshness metadata does not make a file dirty.
    """
    out = _git(root, "status", "--porcelain", "-uall", "--", "skills", "references")
    if out is None:
        return {}, set(rels)
    changed = {line[3:].split(" -> ")[-1].strip('"') for line in out.splitlines()}
    commits, dirty = {}, set()
    for rel in rels:
        d = _last_substantive_commit(root, rel)
        if d:
            commits[rel] = d
        if rel in changed:
            head = _git(root, "show", "HEAD:" + rel)
            try:
                work = (Path(root) / rel).read_text(encoding="utf-8")
            except OSError:
                work = ""
            if head is None or strip_meta(head) != strip_meta(work):
                dirty.add(rel)
    return commits, dirty


def targets(root):
    files = [(p.parent.name, "skill", p) for p in sorted(root.glob("skills/*/SKILL.md"))]
    files += [("references/" + p.name, "reference", p) for p in sorted(root.glob("references/*.md"))]
    return files


def collect(root, today, window, use_git=True):
    root = Path(root)
    files = targets(root)
    rels = [str(p.relative_to(root)) for _, _, p in files]
    commits, dirty = _git_info(root, rels) if use_git else ({}, set(rels))
    rows = []
    for (name, kind, path), rel in zip(files, rels):
        text = path.read_text(encoding="utf-8")
        fm, body_line = parse_frontmatter(text)
        meta = fm.get("metadata", {})
        errs = lint_meta(meta, today)
        mtime = dt.date.fromtimestamp(path.stat().st_mtime)
        label, bdate = basis(meta, "dirty" if rel in dirty else "clean", commits.get(rel), mtime)
        cadence = meta.get("freshness-cadence")
        sources = parse_sources(meta.get("freshness-sources"))[0]
        review_by = _date(meta.get("freshness-review-by"))
        sdates = [dt.date.fromisoformat(x["next_date"]) for x in sources if x["next_date"]]
        due = due_date(cadence, bdate, review_by, sdates) if not errs else None
        reason = due_reason(cadence, bdate, review_by, sources) if not errs else ""
        claims = [(rel, n, d, snip) for n, d, snip in inline_claims(text, body_line)]
        if kind == "skill":
            # Bundled references and postures often hold the most volatile claims (legal hooks,
            # endpoint notes), so they count toward the skill's oldest claim too.
            for extra in sorted(path.parent.rglob("*.md")):
                if extra == path or "tests" in extra.relative_to(path.parent).parts:
                    continue
                xt = extra.read_text(encoding="utf-8", errors="replace")
                xrel = str(extra.relative_to(root))
                claims += [(xrel, n, d, snip) for n, d, snip in inline_claims(xt, parse_frontmatter(xt)[1])]
        oldest = min(claims, key=lambda c: c[2]) if claims else None
        rows.append({
            "name": name, "kind": kind, "path": rel, "cadence": cadence,
            "watch": meta.get("freshness-watch", ""), "basis": label, "basis_date": bdate.isoformat(),
            "due": due.isoformat() if due else None, "due_reason": reason, "sources": sources,
            "status": "INVALID" if errs else status(due, today, window),
            "days": (due - today).days if due else None,
            "claims": len(claims),
            "oldest_claim": oldest[2].isoformat() if oldest else None,
            "oldest_claim_at": "%s:%d" % (oldest[0], oldest[1]) if oldest else None,
            "errors": errs,
        })
    order = {"INVALID": 0, "OVERDUE": 1, "due-soon": 2, "ok": 3, "evergreen": 4}
    rows.sort(key=lambda r: (order[r["status"]], r["days"] if r["days"] is not None else 10 ** 6, r["name"]))
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--root", default=str(Path(__file__).resolve().parents[2]), help="plugin root")
    ap.add_argument("--today", help="YYYY-MM-DD; defaults to the system date")
    ap.add_argument("--due-within", type=int, metavar="DAYS",
                    help="show only overdue files and those due within DAYS")
    ap.add_argument("--missing", action="store_true", help="list files with no valid freshness block")
    ap.add_argument("--lint", action="store_true", help="exit 1 if any file has a schema error")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    today = _date(a.today) if a.today else dt.date.today()
    window = a.due_within if a.due_within is not None else 30
    # Lint and --missing only need the schema, so skip the per-file git history (seconds per run).
    rows = collect(a.root, today, window, use_git=not (a.lint or a.missing))

    if a.lint or a.missing:
        bad = [r for r in rows if r["errors"]]
        for r in bad:
            print("%s: %s" % (r["path"], "; ".join(r["errors"])))
        if a.lint:
            print("%d file(s) checked, %d with errors" % (len(rows), len(bad)), file=sys.stderr)
        return 1 if (a.lint and bad) else 0

    if a.due_within is not None:
        rows = [r for r in rows if r["status"] in ("INVALID", "OVERDUE", "due-soon")]
    if a.json:
        print(json.dumps(rows, indent=2))
        return 0
    print("%-9s %-10s %6s  %-28s %-10s %-20s %-30s %s" % (
        "status", "due", "days", "file", "cadence", "basis", "due because", "oldest inline claim"))
    for r in rows:
        claim = "%s (%s, %d dated)" % (r["oldest_claim"], r["oldest_claim_at"], r["claims"]) \
            if r["oldest_claim"] else "-"
        print("%-9s %-10s %6s  %-28s %-10s %-20s %-30s %s" % (
            r["status"], r["due"] or "-", "" if r["days"] is None else r["days"], r["name"][:28],
            r["cadence"] or "-", "%s %s" % (r["basis"], r["basis_date"]), r["due_reason"][:30], claim))
    counts = {}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    print("\n" + ", ".join("%s %d" % kv for kv in sorted(counts.items())), "as of", today.isoformat())
    return 0


if __name__ == "__main__":
    sys.exit(main())
