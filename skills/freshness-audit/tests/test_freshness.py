"""Tests for freshness.py: frontmatter parsing, due-date math, basis labels, inline-date harvest,
lint rules, and a whole-tree lint so a skill or shared reference cannot ship without a cadence.

Run: python3 -B -m unittest discover -s skills/freshness-audit/tests
"""
import datetime as dt
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve()
spec = importlib.util.spec_from_file_location("freshness", HERE.parents[1] / "freshness.py")
fr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fr)
D = dt.date
PLUGIN_ROOT = HERE.parents[3]

SKILL = """---
name: demo
description: Demo skill, with a colon: in the description
allowed-tools: Bash
metadata:
  freshness-cadence: "quarterly"
  freshness-watch: "portal HTML layout; login wall"
  freshness-sources: "Demo dataset | annual | 2025 | 2027-03"
  freshness-review-by: "2027-01-15"
---

# Demo

Rate limit (verified 2026-06-09) applies.
As of 2026-08-20 the API returns 2023 data.
An unrelated date 2020-01-01 in a table.
"""


class Parse(unittest.TestCase):
    def test_metadata_block(self):
        fm, body_line = fr.parse_frontmatter(SKILL)
        self.assertEqual(fm["name"], "demo")
        self.assertEqual(fm["metadata"]["freshness-cadence"], "quarterly")
        self.assertEqual(fm["metadata"]["freshness-watch"], "portal HTML layout; login wall")
        self.assertEqual(fm["metadata"]["freshness-review-by"], "2027-01-15")
        self.assertEqual(body_line, 11)

    def test_no_frontmatter(self):
        fm, body_line = fr.parse_frontmatter("# Title\n\ntext\n")
        self.assertEqual(fm, {})
        self.assertEqual(body_line, 1)

    def test_single_quotes_and_bare(self):
        fm, _ = fr.parse_frontmatter("---\nname: x\nmetadata:\n  freshness-cadence: annual\n"
                                     "  freshness-watch: 'a b'\n---\n")
        self.assertEqual(fm["metadata"], {"freshness-cadence": "annual", "freshness-watch": "a b"})


class Inline(unittest.TestCase):
    def test_harvest_skips_unlabelled_dates(self):
        claims = fr.inline_claims(SKILL, 11)
        self.assertEqual([c[1] for c in claims], [D(2026, 6, 9), D(2026, 8, 20)])
        self.assertEqual(claims[0][0], 14)

    def test_frontmatter_dates_not_harvested(self):
        self.assertEqual(fr.inline_claims("---\nmetadata:\n  freshness-verified: \"2026-01-01\"\n---\n", 5), [])


class Due(unittest.TestCase):
    def test_add_months_clamps(self):
        self.assertEqual(fr.add_months(D(2026, 8, 31), 6), D(2027, 2, 28))
        self.assertEqual(fr.add_months(D(2026, 11, 21), 3), D(2027, 2, 21))

    def test_review_by_wins_when_earlier(self):
        self.assertEqual(fr.due_date("quarterly", D(2026, 11, 1), D(2026, 12, 1)), D(2026, 12, 1))
        self.assertEqual(fr.due_date("annual", D(2026, 1, 1), D(2028, 1, 1)), D(2027, 1, 1))

    def test_evergreen_has_no_due(self):
        self.assertIsNone(fr.due_date("evergreen", D(2020, 1, 1), None))

    def test_status(self):
        today = D(2026, 11, 21)
        self.assertEqual(fr.status(None, today, 30), "evergreen")
        self.assertEqual(fr.status(D(2026, 11, 1), today, 30), "OVERDUE")
        self.assertEqual(fr.status(D(2026, 12, 10), today, 30), "due-soon")
        self.assertEqual(fr.status(D(2027, 6, 1), today, 30), "ok")


class Sources(unittest.TestCase):
    def test_parse(self):
        src, errs = fr.parse_sources("CPRA Coastal Master Plan | 6y | 2023 | 2029; "
                                     "SC-GHG | final | 2023 (withdrawn) | -")
        self.assertEqual(errs, [])
        self.assertEqual(src[0]["next_date"], "2029-01-01")
        self.assertIsNone(src[1]["next_date"])

    def test_month_precision(self):
        src, _ = fr.parse_sources("GHGRP | annual | RY2023 | 2027-10")
        self.assertEqual(src[0]["next_date"], "2027-10-01")

    def test_errors(self):
        self.assertTrue(fr.parse_sources("only | three | parts")[1])
        self.assertTrue(fr.parse_sources("X | sometimes | 1 | 2027")[1])
        self.assertTrue(fr.parse_sources("X | 8y | 2019 | soon")[1])

    def test_source_date_drives_due(self):
        today = D(2026, 11, 21)
        self.assertEqual(fr.due_date("quarterly", D(2026, 11, 1), None, [D(2026, 12, 1)]), D(2026, 12, 1))
        # An evergreen skill can still depend on a data edition.
        self.assertEqual(fr.due_date("evergreen", D(2026, 1, 1), None, [D(2029, 1, 1)]), D(2029, 1, 1))
        src, _ = fr.parse_sources("Comp plan | 8y | 2019 | 2026-06")
        self.assertEqual(fr.due_reason("annual", D(2026, 11, 1), None, src), "new Comp plan")
        self.assertEqual(fr.status(fr.due_date("annual", D(2026, 11, 1), None, [D(2026, 6, 1)]), today, 30),
                         "OVERDUE")


class Basis(unittest.TestCase):
    def test_verified_beats_git(self):
        meta = {"freshness-verified": "2026-10-01"}
        self.assertEqual(fr.basis(meta, git_state="clean", commit=D(2026, 11, 1), mtime=D(2026, 11, 2)),
                         ("verified", D(2026, 10, 1)))

    def test_committed_and_edited(self):
        self.assertEqual(fr.basis({}, "clean", D(2026, 9, 1), D(2026, 11, 2)), ("committed", D(2026, 9, 1)))
        self.assertEqual(fr.basis({}, "dirty", D(2026, 9, 1), D(2026, 11, 2)), ("edited", D(2026, 11, 2)))
        self.assertEqual(fr.basis({}, "clean", None, D(2026, 11, 2)), ("edited", D(2026, 11, 2)))


class MetaOnlyEdits(unittest.TestCase):
    """Adding or editing the freshness block must not reset a file's basis date."""

    def test_strip_meta_skill(self):
        before = "---\nname: x\ndescription: y\n---\n\nBody\n"
        after = "---\nname: x\ndescription: y\nmetadata:\n  freshness-cadence: \"annual\"\n---\n\nBody\n"
        self.assertEqual(fr.strip_meta(before), fr.strip_meta(after))
        self.assertNotEqual(fr.strip_meta(after), fr.strip_meta(after.replace("Body", "Body2")))

    def test_strip_meta_reference_gaining_frontmatter(self):
        before = "# Ref\n\ntext\n"
        after = "---\nmetadata:\n  freshness-cadence: \"evergreen\"\n---\n\n# Ref\n\ntext\n"
        self.assertEqual(fr.strip_meta(before), fr.strip_meta(after))

    def test_substantive_patch(self):
        meta_only = ["--- a/SKILL.md", "+++ b/SKILL.md", "@@ -4,0 +5,3 @@", "+metadata:",
                     '+  freshness-cadence: "annual"', '+  freshness-watch: "x"', "+---", "+"]
        self.assertFalse(fr.substantive_patch(meta_only))
        self.assertTrue(fr.substantive_patch(meta_only + ["-old body line", "+new body line"]))


class Lint(unittest.TestCase):
    def errs(self, meta, today=D(2026, 11, 21)):
        return fr.lint_meta(meta, today)

    def test_good(self):
        self.assertEqual(self.errs({"freshness-cadence": "annual", "freshness-watch": "x"}), [])
        self.assertEqual(self.errs({"freshness-cadence": "evergreen"}), [])

    def test_bad(self):
        self.assertTrue(self.errs({}))
        self.assertTrue(self.errs({"freshness-cadence": "weekly", "freshness-watch": "x"}))
        self.assertTrue(self.errs({"freshness-cadence": "annual"}))
        self.assertTrue(self.errs({"freshness-cadence": "annual", "freshness-watch": "x",
                                   "freshness-review-by": "2027-13-01"}))
        self.assertTrue(self.errs({"freshness-cadence": "annual", "freshness-watch": "x",
                                   "freshness-verified": "2027-01-01"}))
        self.assertTrue(self.errs({"freshness-cadence": "annual", "freshness-watch": "x",
                                   "freshness-cadance": "annual"}))


class Collect(unittest.TestCase):
    def test_finds_skills_and_references(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "skills" / "demo").mkdir(parents=True)
            (root / "skills" / "demo" / "SKILL.md").write_text(SKILL)
            (root / "skills" / "demo" / "postures").mkdir()
            (root / "skills" / "demo" / "postures" / "p.md").write_text("Rule text (verified 2025-01-02).\n")
            (root / "references").mkdir()
            (root / "references" / "ref.md").write_text("# no frontmatter\n")
            rows = fr.collect(root, D(2026, 11, 21), 30)
            by = {r["name"]: r for r in rows}
            self.assertEqual(by["demo"]["kind"], "skill")
            self.assertEqual(by["demo"]["due"], "2027-01-15")
            self.assertEqual(by["demo"]["due_reason"], "review-by")
            self.assertEqual(by["demo"]["sources"][0]["next_date"], "2027-03-01")
            self.assertEqual(by["demo"]["oldest_claim"], "2025-01-02")
            self.assertEqual(by["demo"]["oldest_claim_at"], "skills/demo/postures/p.md:1")
            self.assertEqual(by["demo"]["claims"], 3)
            self.assertTrue(by["references/ref.md"]["errors"])


class WholeTree(unittest.TestCase):
    """Every shipped skill and shared reference must declare a valid freshness block."""

    def test_repo_lints_clean(self):
        rows = fr.collect(PLUGIN_ROOT, dt.date.today(), 30, use_git=False)
        bad = {r["name"]: r["errors"] for r in rows if r["errors"]}
        self.assertEqual(bad, {}, "add or fix the metadata freshness-* keys (README: Freshness)")


if __name__ == "__main__":
    unittest.main()
