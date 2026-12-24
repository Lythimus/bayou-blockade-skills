#!/usr/bin/env python3
"""Question-bank tools for bayou:permit-analysis.

  python3 bank.py select --types Air,EAS [--process portable-source] [--include-group tribal]
                         [--exclude-group wetlands-404] [--add AIR-019] [--posture permit]
                         [-o permit-questions-proposed.csv]
  python3 bank.py conditions
  python3 bank.py scaffold permit-questions-proposed.csv [--out verification] [--project NAME]
                           [--posture permit] [--force]
  python3 bank.py lint

select    Step 2: apply the group include rules and the per-row permit-type filter, and write the
          proposed CSV with each row's defect type and tier hint. Conditional groups are never
          admitted by the script: they depend on another skill's output or on the campaign, so it
          prints their conditions and the orchestrator includes them with --include-group.
scaffold  Step 4: number the confirmed questions, write verification/ (index, one file per
          section, per-question anchors and the defect test), and seed RESEARCH-TODO.md with the
          bank's follow-ups, one item per distinct skill call listing every question it serves.
lint      Check the bank against its vocabularies. Exit 1 on any error.

Standard library only.
"""
import argparse
import csv
import re
import sys
from collections import OrderedDict, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
Q = HERE / "questions"
TEMPLATES = HERE / "templates"
PLUGIN = HERE.parent.parent

POSTURES = {"permit": "tier_permit", "land-use": "tier_land_use", "financing": "tier_financing",
            "private-finance": "tier_private_finance", "section-106": "tier_section_106",
            "federal-review": "tier_federal_review", "title-v-petition": "tier_title_v_petition"}
EXTERNAL_PLUGINS = ("bayou-lab:", "scp-civics:")
ID_RE = re.compile(r"^[A-Z]+-\d{3}$")


def read_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def split(cell, sep=";"):
    return [x.strip() for x in (cell or "").split(sep) if x.strip()]


def load():
    bank = read_csv(Q / "question-bank.csv")
    sections = OrderedDict((r["group"], r) for r in read_csv(Q / "sections.csv"))
    defects = OrderedDict((r["code"], r) for r in read_csv(Q / "defect-types.csv"))
    types = OrderedDict((r["code"], r) for r in read_csv(Q / "permit-types.csv"))
    return bank, sections, defects, types


def expand_types(codes, types):
    """Close a set of permit-type codes over `implies` (Air-PSD brings Air)."""
    out, todo = set(), list(codes)
    while todo:
        c = todo.pop()
        if c in out:
            continue
        out.add(c)
        todo.extend(split(types.get(c, {}).get("implies", "")))
    return out


def processes_known(bank, sections):
    known = {r["process"] for r in bank if r["process"]}
    known |= {s["include_when"][8:] for s in sections.values() if s["include_when"].startswith("process:")}
    return known


def group_admitted(group, sec, rows, types, procs, include, exclude):
    """Return (admitted, reason). A group is the unit of admission; rows still filter by type."""
    if group in exclude:
        return False, "excluded"
    if group in include:
        return True, "included"
    rule = sec["include_when"] if sec else "match"
    if rule == "always":
        return True, "always"
    if rule.startswith("permit:"):
        hit = sorted(set(split(rule[7:], ",")) & types)
        return (True, "permit " + ",".join(hit)) if hit else (False, rule)
    if rule.startswith("process:"):
        return (True, rule) if rule[8:] in procs else (False, rule)
    if rule == "condition":
        return False, "condition"
    # match: the group is admitted when any of its rows names one of the action's permit types
    hit = sorted({t for r in rows for t in split(r["permit_types"])} & types)
    return (True, "match " + ",".join(hit)) if hit else (False, "match")


def row_fires(row, types, procs):
    """Always-include admits the group, not every row: a non-blank permit_types still filters."""
    if row["process"] and row["process"] not in procs:
        return False
    rt = split(row["permit_types"])
    return not rt or bool(set(rt) & types)


def tier_hint(row, defects, posture):
    d = defects.get(row.get("defect_type", ""))
    return d.get(POSTURES[posture], "") if d else ""


def cmd_select(a):
    bank, sections, defects, types = load()
    given = split(a.types, ",")
    bad = [t for t in given if t not in types]
    if bad:
        sys.exit("unknown permit type(s): %s\nknown: %s" % (", ".join(bad), ", ".join(types)))
    tset = expand_types(given, types)
    procs = set(split(a.process, ","))
    badp = procs - processes_known(bank, sections)
    if badp:
        sys.exit("unknown process(es): %s\nknown: %s" % (", ".join(sorted(badp)),
                                                         ", ".join(sorted(processes_known(bank, sections)))))
    include, exclude = set(split(a.include_group, ",")), set(split(a.exclude_group, ","))
    for g in include | exclude:
        if g not in sections:
            sys.exit("unknown group: %s" % g)
    add = set(split(a.add, ","))
    ids = {r["id"] for r in bank}
    if add - ids:
        sys.exit("unknown row id(s): %s" % ", ".join(sorted(add - ids)))

    by_group = defaultdict(list)
    for r in bank:
        by_group[r["group"]].append(r)
    status = {g: group_admitted(g, sections.get(g), by_group[g], tset, procs, include, exclude)
              for g in sections}
    picked = []
    for r in bank:
        ok, why = status[r["group"]]
        if ok and row_fires(r, tset, procs):
            picked.append((r, "group: " + why))
        elif r["id"] in add:
            picked.append((r, "added"))

    cols = list(bank[0].keys()) + ["source", "tier_hint", "selected_by"]
    with open(a.output, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        for r, why in picked:
            w.writerow(dict(r, source="bank", tier_hint=tier_hint(r, defects, a.posture), selected_by=why))

    n_groups = len({r["group"] for r, _ in picked})
    print("Selected %d bank rows in %d groups -> %s (types: %s; posture: %s)"
          % (len(picked), n_groups, a.output, ",".join(sorted(tset)) or "none", a.posture))
    print("\nGroups admitted:")
    for g, sec in sections.items():
        ok, why = status[g]
        if ok:
            n = sum(1 for r, _ in picked if r["group"] == g)
            print("  %-28s %-24s %3d rows" % (g, why, n))
    pending = [g for g, (ok, why) in status.items() if not ok and why == "condition"]
    if pending:
        print("\nConditional groups not included. Include with --include-group if the condition holds:")
        for g in pending:
            print("  %s: %s" % (g, sections[g]["include_note"]))
    tiers = defaultdict(int)
    kinds = defaultdict(int)
    for r, _ in picked:
        tiers[tier_hint(r, defects, a.posture) or "-"] += 1
        kinds[r.get("defect_type") or "?"] += 1
    print("\nTier hint (%s posture): " % a.posture
          + " · ".join("T%s %d" % (k, tiers[k]) for k in ("1", "2", "3") if tiers[k])
          + (" · none %d" % tiers["-"] if tiers["-"] else ""))
    print("Defect types: " + ", ".join("%s %d" % kv for kv in sorted(kinds.items(), key=lambda kv: -kv[1])))


def cmd_conditions(a):
    _, sections, _, _ = load()
    for g, s in sections.items():
        if s["include_when"] != "match" or s["include_note"]:
            print("%-28s %-28s %s" % (g, s["include_when"], s["include_note"]))


# --- scaffold ---------------------------------------------------------------------------------

def slugify(title):
    s = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return re.sub(r"-+", "-", s)


def split_template(text, marker):
    head, _, block = text.partition(marker)
    if not block:
        sys.exit("template is missing %s" % marker)
    return head, block.lstrip("\n")


def fill(text, values):
    for k, v in values.items():
        text = text.replace("{{%s}}" % k, v)
    return text


def cmd_scaffold(a):
    bank, sections, defects, _ = load()
    rows = read_csv(a.csv)
    if not rows:
        sys.exit("no questions in %s" % a.csv)
    for need in ("id", "question", "group"):
        if need not in rows[0]:
            sys.exit("%s has no %s column" % (a.csv, need))
    out = Path(a.out)
    if out.exists() and any(out.glob("*.md")) and not a.force:
        sys.exit("%s already holds .md files; scaffolding would overwrite verification work. "
                 "Pass --force only for a fresh run." % out)
    out.mkdir(parents=True, exist_ok=True)
    bank_by_id = {r["id"]: r for r in bank}

    def order(g):
        s = sections.get(g)
        return (int(s["order"]) if s else 99, g)

    groups = sorted({r["group"] for r in rows}, key=order)
    head_t, block_t = split_template((TEMPLATES / "section.md").read_text(encoding="utf-8"), "<!-- QUESTION-BLOCK -->")
    index_rows, todo = [], OrderedDict()
    n = 0
    warnings = []
    for i, g in enumerate(groups, 1):
        sec = sections.get(g, {"section_title": g, "scope": "", "default_followups": ""})
        nn = "%02d" % i
        title = sec["section_title"]
        slug = slugify(title)
        body = [fill(head_t, {"NN": nn, "Section Title": title, "scope": sec["scope"]})]
        count = 0
        for r in (x for x in rows if x["group"] == g):
            n += 1
            count += 1
            dt = (r.get("defect_type") or "").strip()
            d = defects.get(dt)
            if not d:
                warnings.append("%s: no defect_type; the verifier has no test to establish" % r["id"])
            tier = (r.get("tier_hint") or (d.get(POSTURES[a.posture], "") if d else "")).strip()
            cure = (r.get("cure") or "").strip() or (d["default_cure"] if d else "")
            test = ("> Test — %s (`%s`%s): %s\n> Authority: %s · Cure: %s"
                    % (d["label"], dt, ", tier hint %s" % tier if tier else "", d["test"],
                       (r.get("authority") or "").strip() or "none named", cure or "none")) if d else \
                   "> Test — none assigned. Give this question a defect_type before verifying it."
            body.append(fill(block_t, {"n": str(n), "id": r["id"], "question": r["question"].strip(), "test": test}))
            calls = split(r.get("followups", "")) + split(sec.get("default_followups", ""))
            for c in calls:
                item = todo.setdefault(c, {"q": [], "ids": []})
                item["q"].append(n)
                item["ids"].append(r["id"])
            src = bank_by_id.get(r["id"])
            if r.get("source", "bank") == "bank" and src and src["question"].strip() != r["question"].strip():
                warnings.append("%s: text differs from the bank (edited at the review gate; fine if intended)" % r["id"])
        path = out / ("%s-%s.md" % (nn, slug))
        path.write_text("".join(body).rstrip() + "\n", encoding="utf-8")
        index_rows.append("| %s | [%s](%s) (%d Qs) | TODO | — | — |" % (nn, title, path.name, count))

    idx = (TEMPLATES / "00-INDEX.md").read_text(encoding="utf-8")
    (out / "00-INDEX.md").write_text(fill(idx, {"Project Name": a.project or "Project", "rows": "\n".join(index_rows)}),
                                     encoding="utf-8")
    todo_t = (TEMPLATES / "RESEARCH-TODO.md").read_text(encoding="utf-8")
    seeded = []
    for call, item in todo.items():
        qs = ", ".join("Q%d" % q for q in item["q"])
        seeded.append("- **%s** `⬜ OPEN` — SKILL %s. Seeded from the bank (%s); read its entry in routing.md first."
                      % (qs, call, ", ".join(OrderedDict.fromkeys(item["ids"]))))
    (out / "RESEARCH-TODO.md").write_text(fill(todo_t, {"seeded": "\n".join(seeded) or "(none)"}), encoding="utf-8")

    # Anchors must be unique file-wide or the subagents' Edit calls fail.
    dup = []
    for p in out.glob("[0-9][0-9]-*.md"):
        seen = re.findall(r"<!-- [A-Z-]+:Q\d+ -->", p.read_text(encoding="utf-8"))
        dup += [x for x in set(seen) if seen.count(x) > 1]
    print("Scaffolded %d questions in %d sections -> %s/ ; %d seeded follow-ups." % (n, len(groups), out, len(seeded)))
    for w_ in warnings:
        print("warning: " + w_)
    if dup:
        sys.exit("duplicate anchors: %s" % ", ".join(sorted(dup)))


# --- lint -------------------------------------------------------------------------------------

def check_followup(token):
    if token.startswith("WEBSEARCH:"):
        return None
    if token.startswith(EXTERNAL_PLUGINS):
        return None
    m = re.match(r"^bayou:([a-z0-9-]+)(\s.*)?$", token)
    if not m:
        return "follow-up %r is not bayou:<skill> [args], bayou-lab:/scp-civics:<skill>, or WEBSEARCH:" % token
    if not (PLUGIN / "skills" / m.group(1) / "SKILL.md").exists():
        return "follow-up names a skill that does not exist: bayou:%s" % m.group(1)
    return None


def lint():
    bank, sections, defects, types = load()
    errs = []
    seen = set()
    for r in bank:
        i = r["id"]
        if not ID_RE.match(i):
            errs.append("%s: id is not PREFIX-NNN" % i)
        if i in seen:
            errs.append("%s: duplicate id" % i)
        seen.add(i)
        if r["group"] not in sections:
            errs.append("%s: group %s has no row in sections.csv" % (i, r["group"]))
        for t in split(r["permit_types"]):
            if t not in types:
                errs.append("%s: permit type %r not in permit-types.csv" % (i, t))
        if (r["tier"] == "process") != bool(r["process"]):
            errs.append("%s: tier %r and process %r disagree" % (i, r["tier"], r["process"]))
        d = defects.get(r["defect_type"])
        if not d:
            errs.append("%s: defect_type %r not in defect-types.csv" % (i, r["defect_type"]))
        elif d["needs_authority"] == "yes" and not r["authority"].strip():
            errs.append("%s: defect_type %s needs an authority" % (i, r["defect_type"]))
        for tok in split(r["followups"]):
            e = check_followup(tok)
            if e:
                errs.append("%s: %s" % (i, e))
    procs = processes_known(bank, sections)
    groups_with_rows = {r["group"] for r in bank}
    for g, s in sections.items():
        rule = s["include_when"]
        if rule.startswith("permit:"):
            for t in split(rule[7:], ","):
                if t not in types:
                    errs.append("sections %s: include_when names unknown permit type %s" % (g, t))
        elif rule.startswith("process:"):
            if rule[8:] not in {r["process"] for r in bank if r["process"]}:
                errs.append("sections %s: no bank row has process %s" % (g, rule[8:]))
        elif rule not in ("always", "match", "condition"):
            errs.append("sections %s: include_when %r is not always/match/condition/permit:/process:" % (g, rule))
        if rule == "condition" and not s["include_note"].strip():
            errs.append("sections %s: a condition group needs an include_note" % g)
        if g not in groups_with_rows:
            errs.append("sections %s: no bank rows" % g)
        for tok in split(s["default_followups"]):
            e = check_followup(tok)
            if e:
                errs.append("sections %s: %s" % (g, e))
    for c, d in defects.items():
        for col in POSTURES.values():
            if d[col] not in ("", "1", "2", "3"):
                errs.append("defect-types %s: %s must be blank or 1-3" % (c, col))
        if d["needs_authority"] not in ("yes", "no"):
            errs.append("defect-types %s: needs_authority must be yes or no" % c)
    for c, t in types.items():
        for imp in split(t["implies"]):
            if imp not in types:
                errs.append("permit-types %s: implies unknown %s" % (c, imp))
    return errs


def cmd_lint(a):
    errs = lint()
    for e in errs:
        print(e)
    bank, *_ = load()
    print("%d rows, %d errors" % (len(bank), len(errs)))
    sys.exit(1 if errs else 0)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("select")
    s.add_argument("--types", required=True, help="comma-separated codes from questions/permit-types.csv")
    s.add_argument("--process", default="", help="comma-separated process names (landfill, CCS, ...)")
    s.add_argument("--include-group", default="")
    s.add_argument("--exclude-group", default="")
    s.add_argument("--add", default="", help="comma-separated row ids to add outside the rules")
    s.add_argument("--posture", default="permit", choices=sorted(POSTURES))
    s.add_argument("-o", "--output", default="permit-questions-proposed.csv")
    s.set_defaults(func=cmd_select)
    c = sub.add_parser("conditions")
    c.set_defaults(func=cmd_conditions)
    f = sub.add_parser("scaffold")
    f.add_argument("csv")
    f.add_argument("--out", default="verification")
    f.add_argument("--project", default="")
    f.add_argument("--posture", default="permit", choices=sorted(POSTURES))
    f.add_argument("--force", action="store_true")
    f.set_defaults(func=cmd_scaffold)
    lsub = sub.add_parser("lint")
    lsub.set_defaults(func=cmd_lint)
    a = p.parse_args(argv)
    a.func(a)


if __name__ == "__main__":
    main()
