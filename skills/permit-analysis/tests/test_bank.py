"""Offline tests for bank.py: the bank's vocabularies, the selection rules, and the scaffold.

Run: python3 -B -m unittest discover -s skills/permit-analysis/tests
"""
import csv
import importlib.util
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
BANK = HERE.parent / "bank.py"
spec = importlib.util.spec_from_file_location("bank", BANK)
B = importlib.util.module_from_spec(spec)
spec.loader.exec_module(B)


def select(*args):
    """Run `bank.py select` and return {id: row}."""
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "sel.csv"
        subprocess.run([sys.executable, "-I", str(BANK), "select", *args, "-o", str(out)],
                       check=True, capture_output=True, text=True)
        with open(out, encoding="utf-8") as f:
            return {r["id"]: r for r in csv.DictReader(f)}


class TestBankLint(unittest.TestCase):
    def test_bank_passes_lint(self):
        self.assertEqual(B.lint(), [])

    def test_case_citations_carry_the_hooks_caveat(self):
        # RISE St. James reversed the district court and reinstated Formosa's permits; a row that
        # cites it must point the drafter at louisiana-hooks.md rather than state a holding.
        bank, *_ = B.load()
        for r in bank:
            if re.search(r"rise st\.? james|formosa", r["question"], re.I):
                self.assertIn("louisiana-hooks.md", r["question"], r["id"])

    def test_every_tier1_permit_type_is_in_the_vocabulary(self):
        _, _, defects, _ = B.load()
        tier1 = {c for c, d in defects.items() if d["tier_permit"] == "1"}
        for code in ("missing-element", "narrative-only-limit", "contradiction", "unverifiable-limit",
                     "uncompliable-condition", "unmet-predicate", "missing-consultation", "staff-objection"):
            self.assertIn(code, tier1)

    def test_lint_catches_bad_followup(self):
        self.assertIsNotNone(B.check_followup("bayou:no-such-skill-here"))
        self.assertIsNone(B.check_followup("bayou:epa-echo-search"))
        self.assertIsNone(B.check_followup("bayou-lab:lf-acoustic-baselines"))
        self.assertIsNotNone(B.check_followup("epa-echo-search"))


class TestSelectionRules(unittest.TestCase):
    def test_implies(self):
        _, _, _, types = B.load()
        self.assertEqual(B.expand_types(["Air-PSD"], types), {"Air-PSD", "Air", "LDEQ"})
        self.assertEqual(B.expand_types(["Class-VI"], types), {"Class-VI", "UIC"})

    def test_always_include_admits_group_not_every_row(self):
        cup = select("--types", "CUP")
        air = select("--types", "Air")
        sw = select("--types", "Solid-Waste")
        self.assertNotIn("EJ-008", cup)
        self.assertIn("EJ-008", air)
        self.assertNotIn("CSR-003", air)
        self.assertIn("CSR-003", sw)
        # CSR-001 has blank permit types: it runs on every action the always-included group reaches.
        self.assertIn("CSR-001", select("--types", "LDOTD-Access"))

    def test_condition_groups_need_explicit_include(self):
        everything = ",".join(B.load()[3].keys())
        sel = select("--types", everything)
        groups = {r["group"] for r in sel.values()}
        for g in ("tribal", "fisheries", "pipeline-route", "decision-makers", "private-finance"):
            self.assertNotIn(g, groups)
        self.assertIn("TRB-006", select("--types", "CUP", "--include-group", "tribal"))

    def test_process_rows_need_their_process(self):
        self.assertNotIn("LFO-001", select("--types", "Solid-Waste"))
        self.assertIn("LFO-001", select("--types", "Solid-Waste", "--process", "landfill"))

    def test_rows_that_produced_past_findings_still_fire(self):
        # Each of these produced a report-relevant finding in a past campaign on this classification;
        # a narrower permit-type tag would silently drop it.
        minor_air = select("--types", "Air")
        for i in ("AIR-012", "BACT-004", "BACT-001", "AIR-004"):
            self.assertIn(i, minor_air, i)
        ccs_cup = select("--types", "CUP,LNO,Class-VI", "--process", "CCS,class-vi-uic")
        for i in ("SAF-002", "SAF-009", "SAF-011", "SAF-013", "SAF-014", "CLM-005", "CLM-007", "FIN-004"):
            self.assertIn(i, ccs_cup, i)

    def test_tier_hint_follows_posture(self):
        sel = select("--types", "TEFRA", "--posture", "financing")
        self.assertEqual(sel["BOND-002"]["tier_hint"], "1")   # unmet-predicate under financing
        self.assertEqual(sel["BOND-010"]["tier_hint"], "")    # context carries no tier

    def test_federal_review_posture_reads_its_own_column(self):
        defects = {r["code"]: r for r in B.read_csv(B.Q / "defect-types.csv")}
        # Consultations build the NEPA record (Tier 2) but force a step under a permit (Tier 1).
        self.assertEqual(B.tier_hint({"defect_type": "missing-consultation"}, defects, "federal-review"), "2")
        self.assertEqual(B.tier_hint({"defect_type": "missing-consultation"}, defects, "permit"), "1")
        # Whole-project benefits pull the whole project into scope (33 C.F.R. 333.18(c)(4)).
        self.assertEqual(B.tier_hint({"defect_type": "benefit-claim"}, defects, "federal-review"), "1")
        sel = select("--types", "404-Sec10,Sec408", "--posture", "federal-review")
        fed = {i: r for i, r in sel.items() if i.startswith("FED-")}
        self.assertEqual(len(fed), 6)
        for i, r in fed.items():
            self.assertIn(r["tier_hint"], ("1", "2", "3"), i)

    def test_title_v_petition_tiers(self):
        defects = {r["code"]: r for r in B.read_csv(B.Q / "defect-types.csv")}
        hint = lambda code: B.tier_hint({"defect_type": code}, defects, "title-v-petition")
        # Monitoring that can't show compliance is Title V's own objection ground (40 C.F.R. 70.6(a)(3)).
        self.assertEqual(hint("unverifiable-limit"), "1")
        # Alternatives and BACT go to the state appeal, not the petition (91 FR 61026).
        self.assertEqual(hint("unevaluated-alternative"), "")
        sel = select("--types", "Air-Part70", "--posture", "title-v-petition")
        self.assertTrue(any(r["tier_hint"] == "1" for r in sel.values()))

    def test_no_ldeq_forum_law_outside_ldeq_actions(self):
        # An LDEQ appeal or hearing statute cited to a bond board or parish council costs the letter.
        pat = re.compile(r"30:20[0-9][0-9]|2050\.|LAC 33:|EDMS|Save Ourselves|RISE St", re.I)
        for args in (("--types", "TEFRA", "--posture", "financing"),
                     ("--types", "Land-Use", "--posture", "land-use", "--include-group", "decision-makers")):
            for i, r in select(*args).items():
                self.assertIsNone(pat.search(r["question"] + " " + r["authority"]), (args[1], i))

    def test_unknown_type_is_refused(self):
        p = subprocess.run([sys.executable, "-I", str(BANK), "select", "--types", "Air (PSD)", "-o", "/dev/null"],
                           capture_output=True, text=True)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("unknown permit type", p.stderr)


class TestScaffold(unittest.TestCase):
    def run_scaffold(self, rows, out, *extra):
        src = Path(out).parent / "q.csv"
        cols = ["id", "question", "group", "defect_type", "authority", "cure", "followups", "source", "tier_hint"]
        with open(src, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=cols)
            w.writeheader()
            for r in rows:
                w.writerow({c: r.get(c, "") for c in cols})
        return subprocess.run([sys.executable, "-I", str(BANK), "scaffold", str(src), "--out", str(out), *extra],
                              capture_output=True, text=True)

    ROWS = [
        {"id": "AIR-012", "question": "Caps?", "group": "air-emissions-accounting", "defect_type": "narrative-only-limit",
         "followups": "bayou:ldeq-eric-emissions", "source": "bank"},
        {"id": "AIR-007", "question": "Actuals?", "group": "air-emissions-accounting", "defect_type": "contradiction",
         "followups": "bayou:ldeq-eric-emissions", "source": "bank"},
        {"id": "PUB-003", "question": "Attachments?", "group": "public-process", "defect_type": "record-demand", "source": "bank"},
        {"id": "X-001", "question": "Bespoke?", "group": "public-process", "source": "bespoke"},
    ]

    def test_scaffold_writes_tests_anchors_and_deduped_todo(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "verification"
            p = self.run_scaffold(self.ROWS, out, "--project", "T")
            self.assertEqual(p.returncode, 0, p.stderr)
            files = sorted(x.name for x in out.glob("*.md"))
            self.assertEqual(files[0], "00-INDEX.md")
            self.assertTrue(files[1].startswith("01-emissions"))       # air sorts before public process
            sec1 = (out / files[1]).read_text(encoding="utf-8")
            self.assertIn("## Q1. [AIR-012] Caps?", sec1)
            self.assertIn("`narrative-only-limit`, tier hint 1", sec1)
            self.assertIn("<!-- OPUS-VERIFIED:Q2 -->", sec1)
            todo = (out / "RESEARCH-TODO.md").read_text(encoding="utf-8")
            self.assertEqual(todo.count("bayou:ldeq-eric-emissions"), 1)  # one call serves Q1 and Q2
            self.assertIn("**Q1, Q2**", todo)
            self.assertIn("X-001: no defect_type", p.stdout)

    def test_scaffold_refuses_to_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "verification"
            self.assertEqual(self.run_scaffold(self.ROWS, out).returncode, 0)
            again = self.run_scaffold(self.ROWS, out)
            self.assertNotEqual(again.returncode, 0)
            self.assertIn("overwrite", again.stderr)


if __name__ == "__main__":
    unittest.main()
