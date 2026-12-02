"""Offline tests for project.py and the SessionStart hook.

The fixtures copy failure shapes seen in real campaign folders: open milestones left past their
date, a PROJECT.md body grown into a log, open-question headings scattered across topic files,
.bak copies beside originals, a findings index that nothing links to, and a register whose
resolved items a script once reset to open.

Run: python3 -B -m unittest discover -s skills/project/tests
"""
import csv
import datetime as dt
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve()
PLUGIN = HERE.parents[3]
SCRIPT = HERE.parents[1] / "scripts" / "project.py"
HOOK = PLUGIN / "hooks" / "session-start.py"
spec = importlib.util.spec_from_file_location("project", SCRIPT)
pj = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pj)
AS_OF = dt.date(2026, 11, 24)


def run(*argv):
    buf = io.StringIO()
    with redirect_stdout(buf):
        pj.main([str(a) for a in argv])
    return buf.getvalue()


LEGACY_PROJECT = """---
id: legacy
name: Legacy fight
status: active
priority: high
last_reviewed: 2026-10-10
next_review: 2026-11-02
milestones:
  - date: 2026-10-22
    description: "LPSC session: public comment on cost and schedule."
    state: open
    source: NOTES.md
  - date: 2026-12-16
    description: Comment deadline
    state: open
---

## Purpose

Track it. The hearing is 2026-12-02. See [notes](NOTES.md) and [gone](missing.md).
"""


def legacy_tree(root):
    (root / "PROJECT.md").write_text(LEGACY_PROJECT)
    (root / "NOTES.md").write_text("# Notes\n\n## Open items not checked\n\n- ITEP is likely not the vehicle.\n")
    (root / "NOTES.md.bak-20261010-191033").write_text("old")
    (root / "verification").mkdir()
    (root / "verification" / "00-INDEX.md").write_text("# Index\n\n## Q66. unresolved violations?\n")
    (root / "docs").mkdir()
    blob = b"%PDF-1.4 " + b"x" * 4096
    (root / "docs" / "a.pdf").write_bytes(blob)
    (root / "docs" / "a-copy-in.pdf").write_bytes(blob)
    (root / "_work").mkdir()
    (root / "_work" / "scratch.md").write_text("## Still open\n")
    (root / "chem.md").write_text("## X. Lead exceeded its PSD significance level\n")
    os.symlink(root, root / "static")


class Frontmatter(unittest.TestCase):
    def test_reads_lists_of_mappings_quotes_and_nulls(self):
        data, body, err = pj.parse_frontmatter(LEGACY_PROJECT)
        self.assertIsNone(err)
        self.assertEqual(data["milestones"][0]["description"], "LPSC session: public comment on cost and schedule.")
        self.assertEqual(data["milestones"][1]["state"], "open")
        self.assertEqual(pj.as_date(data["next_review"]), dt.date(2026, 11, 2))
        self.assertIn("## Purpose", body)

    def test_empty_list_and_comments(self):
        data, _, err = pj.parse_frontmatter("---\nid: x  # comment\nmilestones: []\nlast_reviewed: null\n---\n")
        self.assertIsNone(err)
        self.assertEqual(data["id"], "x")
        self.assertEqual(data["milestones"], [])
        self.assertIsNone(data["last_reviewed"])


class Audit(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        legacy_tree(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def codes(self):
        return [(f["code"], f["path"]) for f in pj.audit(self.root, AS_OF)]

    def test_flags_the_known_failure_shapes(self):
        found = self.codes()
        codes = {c for c, _ in found}
        for c in ("MILESTONE-OVERDUE", "REVIEW-DUE", "PROJECT-LINK", "BACKUP-COPY", "DUPLICATE", "STRANDED-UNKNOWNS",
                  "HUB-UNLINKED", "OPEN-MISSING", "NO-LEDGER", "DATE-NOT-MILESTONE"):
            self.assertIn(c, codes, c)
        self.assertEqual(sum(1 for c, _ in found if c == "MILESTONE-OVERDUE"), 1)
        self.assertIn(("STRANDED-UNKNOWNS", "NOTES.md"), found)

    def test_skips_work_dirs_verification_symlinks_and_the_pollutant(self):
        found = self.codes()
        paths = [p or "" for _, p in found]
        self.assertFalse(any(p.startswith("_work/") for p in paths))
        self.assertFalse(any(p.startswith("static/") for p in paths))
        self.assertNotIn(("STRANDED-UNKNOWNS", "chem.md"), found)
        self.assertNotIn(("STRANDED-UNKNOWNS", "verification/00-INDEX.md"), found)

    def test_date_check_ignores_dates_that_are_milestones(self):
        msg = next(f["message"] for f in pj.audit(self.root, AS_OF) if f["code"] == "DATE-NOT-MILESTONE")
        self.assertIn("2026-12-02", msg)
        self.assertNotIn("2026-12-16", msg)

    def test_linking_the_hub_clears_the_warning(self):
        (self.root / "PROJECT.md").write_text(LEGACY_PROJECT + "\n- [Index](verification/00-INDEX.md)\n")
        self.assertNotIn(("HUB-UNLINKED", "verification/00-INDEX.md"), self.codes())

    def test_audit_never_writes(self):
        def snapshot():
            out = {}
            for dp, dn, fn in os.walk(self.root):
                dn[:] = [d for d in dn if not os.path.islink(os.path.join(dp, d))]
                for f in fn:
                    p = os.path.join(dp, f)
                    st = os.lstat(p)
                    out[p] = (st.st_mtime_ns, st.st_size)
            return out
        before = snapshot()
        run("audit", self.root, "--as-of", "2026-11-24")
        run("audit", self.root, "--json")
        run("next", self.root)
        run("summary", self.root)
        self.assertEqual(before, snapshot())


class Register(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "proj"

    def tearDown(self):
        self.tmp.cleanup()

    def init(self, *extra):
        return json.loads(run("init", self.root, "--id", "launch-site", "--name", "Launch site", "--date", "2026-11-24",
                              "--track", "cup:cup:Coastal use permit:OCM:2026-12-16", *extra))

    def test_init_creates_layout_and_seeds_general_plus_track(self):
        out = self.init()
        for f in ("PROJECT.md", "CLAUDE.md", "OPEN.md", "FACTS.md", "CHRONOLOGY.md", "SOURCES.csv"):
            self.assertTrue((self.root / f).is_file(), f)
        items = pj.read_open(self.root)
        tracks = {i["fields"]["track"] for i in items}
        self.assertEqual(tracks, {"general", "cup"})
        self.assertEqual(out["seeded_items"], len(items))
        self.assertEqual([i["num"] for i in items], list(range(1, len(items) + 1)))
        data, _, err = pj.read_project(self.root)
        self.assertIsNone(err)
        self.assertEqual(data["tracks"][0]["clock"], "2026-12-16")
        errors = [f for f in pj.audit(self.root, AS_OF) if f["severity"] == "error"]
        self.assertEqual(errors, [])

    def test_seed_dependencies_resolve_to_assigned_ids(self):
        self.init()
        items = {i["fields"].get("seed"): i for i in pj.read_open(self.root)}
        self.assertEqual(pj.deps(items["CUP-02"]), [items["CUP-01"]["id"]])
        self.assertEqual(pj.deps(items["GEN-03"]), [items["GEN-01"]["id"]])

    def test_init_never_overwrites_and_reseeding_is_idempotent(self):
        self.init()
        (self.root / "PROJECT.md").write_text("---\nid: mine\n---\nhand edited\n")
        before_open = (self.root / "OPEN.md").read_text()
        out = self.init()
        self.assertEqual((self.root / "PROJECT.md").read_text(), "---\nid: mine\n---\nhand edited\n")
        self.assertIn("PROJECT.md", out["kept_existing"])
        self.assertEqual(out["seeded_items"], 0)
        self.assertEqual((self.root / "OPEN.md").read_text(), before_open)
        self.assertIn("tracks:", out["add_to_project_md"])

    def test_existing_ledger_is_not_duplicated(self):
        self.init("--claim-ledger", "campaign/fact-base.md")
        self.assertFalse((self.root / "FACTS.md").exists())
        self.assertIn("campaign/fact-base.md", (self.root / "CLAUDE.md").read_text())

    def test_add_appends_with_next_id_and_rejects_dangling_deps(self):
        self.init()
        n = len(pj.read_open(self.root))
        oid = run("add", self.root, "--track", "cup", "--kind", "ask", "--question", "Is the file complete?",
                  "--depends-on", "O-001", "--source", "COMMENT-LOG.md §Leads").strip()
        self.assertEqual(oid, "O-%03d" % (n + 1))
        with self.assertRaises(SystemExit):
            run("add", self.root, "--track", "cup", "--kind", "ask", "--question", "x", "--depends-on", "O-999")
        with self.assertRaises(SystemExit):
            run("add", self.root, "--track", "cup", "--kind", "ask", "--question", "x", "--status", "resolved")

    def test_set_status_logs_requires_answer_and_preserves_other_items(self):
        self.init()
        before = pj.read_open(self.root)
        with self.assertRaises(SystemExit):
            run("set-status", self.root, "O-002", "resolved", "--evidence", "parcel layer")
        run("set-status", self.root, "O-002", "blocked", "--evidence", "no coordinates published", "--date", "2026-11-25")
        run("set-status", self.root, "O-002", "resolved", "--evidence", "CUP gives coordinates", "--answer", "FACTS.md F-001",
            "--date", "2026-11-26")
        after = pj.read_open(self.root)
        self.assertEqual([i["id"] for i in before], [i["id"] for i in after])
        o2 = after[1]
        self.assertEqual(o2["fields"]["status"], "resolved")
        self.assertEqual(o2["fields"]["answer"], "FACTS.md F-001")
        self.assertEqual([d for d, _ in o2["log"]], ["2026-11-25", "2026-11-26"])
        self.assertIn("open → blocked", o2["log"][0][1])
        for a, b in zip(before, after):
            if a["id"] != "O-002":
                self.assertEqual(a["fields"], b["fields"])
        self.assertFalse([f for f in pj.audit(self.root, AS_OF) if f["code"].startswith("OPEN-") and f["severity"] != "info"])

    def test_audit_catches_a_reset_and_bad_rows(self):
        self.init()
        p = self.root / "OPEN.md"
        p.write_text(p.read_text() + "\n### O-001 duplicate\n- track: cup\n- kind: maybe\n- status: resolved\n- depends-on: O-500\n")
        codes = {f["code"] for f in pj.audit(self.root, AS_OF)}
        for c in ("OPEN-DUP-ID", "OPEN-KIND", "OPEN-ANSWER", "OPEN-DEP"):
            self.assertIn(c, codes)

    def test_next_ranks_near_clock_and_fan_out_and_splits_user_items(self):
        self.init("--track", "far:ldeq-air:Air permit:LDEQ:2027-06-01")
        out = json.loads(run("next", self.root, "--json", "--as-of", "2026-11-24", "--limit", "50"))
        ids = [r["id"] for r in out["next"]]
        items = {i["fields"].get("seed") + "@" + i["fields"]["track"]: i["id"] for i in pj.read_open(self.root)}
        self.assertLess(ids.index(items["CUP-01@cup"]), ids.index(items["AIR-02@far"]))
        self.assertTrue(all(r["kind"] != "user" for r in out["next"]))
        self.assertTrue(all(r["kind"] == "user" for r in out["for_the_user"]))
        waiting = next(r for r in out["next"] if r["id"] == items["CUP-02@cup"])
        self.assertFalse(waiting["ready"])

    def test_refuses_plugin_paths(self):
        with self.assertRaises(SystemExit):
            run("init", PLUGIN / "skills" / "x", "--id", "x", "--name", "x")


class SeedBank(unittest.TestCase):
    def test_rows_are_well_formed_and_route_to_real_skills(self):
        with open(pj.SEED_CSV, newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        ids = {r["seed_id"] for r in rows}
        self.assertEqual(len(ids), len(rows))
        skills = set(os.listdir(PLUGIN / "skills"))
        by_id = {r["seed_id"]: r for r in rows}
        for r in rows:
            self.assertIn(r["kind"], pj.KINDS, r["seed_id"])
            self.assertTrue(r["question"].strip() and r["closes_with"].strip(), r["seed_id"])
            for s in re.findall(r"bayou:([a-z0-9-]+)", r["closes_with"]):
                self.assertIn(s, skills, "%s routes to missing skill %s" % (r["seed_id"], s))
            for d in filter(None, (x.strip() for x in r["depends_on"].split(";"))):
                self.assertIn(d, ids, r["seed_id"])
                self.assertIn(by_id[d]["type"], (r["type"], "general"), r["seed_id"])


class Hook(unittest.TestCase):
    def call(self, cwd, payload=None):
        stdin = json.dumps(payload if payload is not None else {"cwd": str(cwd)})
        t = time.monotonic()
        p = subprocess.run([sys.executable, "-I", str(HOOK)], input=stdin, capture_output=True, text=True, timeout=10)
        return p.returncode, p.stdout, time.monotonic() - t

    def test_silent_outside_projects(self):
        with tempfile.TemporaryDirectory() as d:
            for where in (PLUGIN, Path(d)):
                rc, out, _ = self.call(where)
                self.assertEqual((rc, out), (0, ""), where)
            (Path(d) / "PROJECT.md").write_text(LEGACY_PROJECT)
            self.assertEqual(self.call(d)[:2], (0, ""))

    def test_one_line_in_a_project_and_fast(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "p"
            run("init", root, "--id", "p", "--name", "Launch site", "--track", "cup:cup:CUP:OCM:2099-01-01")
            rc, out, secs = self.call(root)
            self.assertEqual(rc, 0)
            msg = json.loads(out)
            line = msg["hookSpecificOutput"]["additionalContext"]
            self.assertEqual(msg["hookSpecificOutput"]["hookEventName"], "SessionStart")
            self.assertTrue(line.startswith("Bayou project Launch site:"), line)
            self.assertNotIn("\n", line)
            # Measured about 0.15 s from a shell; the bound only catches a hang or a network call.
            self.assertLess(secs, 8.0)

    def test_malformed_input_is_silent(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "PROJECT.md").write_text("---\n: : bad\n")
            (Path(d) / "OPEN.md").write_text("### O-001 x\n")
            self.assertEqual(self.call(d)[:2], (0, ""))
            p = subprocess.run([sys.executable, "-I", str(HOOK)], input="not json", capture_output=True, text=True)
            self.assertEqual((p.returncode, p.stdout), (0, ""))


if __name__ == "__main__":
    unittest.main()
