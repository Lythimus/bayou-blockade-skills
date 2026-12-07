"""Offline tests for ocm_status.py: index parsing, row parsing of text-layer and OCR text, search, coverage.

Run: python3 -B -m unittest discover -s skills/la-coastal-use-permits/tests
"""
import datetime as dt
import importlib.util
import sys
import types
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve()
spec = importlib.util.spec_from_file_location("ocm_status", HERE.parents[1] / "ocm_status.py")
S = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S)

# Lines copied from tesseract --psm 6 output of SR_10_01_2026 and SR_10_16_2026 (2026-12-04), with
# private individuals replaced by DOE, JANE. Page 2 keeps the logo garbage OCR prints above a heading.
OCR = """=== PAGE 1 ===
DATE: OCTOBER 16, 2026
SUBJECT: COASTAL USE PERMIT STATUS REPORT & NOTICE OF PERMIT DECISIONS
Pare > 01 OCT 26 - 15 OCT 26
CUMULATIVE SUMMARY OF CUMULATIVE SUMMARY OF — SUMMARY OF
01 JAN 25 - 31 DEC 25 01 JAN 26 - 15 OCT 26 01 OCT 26 - 15 OCT 26
UNDER REVIEW 3611
PERMIT ISSUED WITH CONDITIONS | __138_| 1394 | 133. | 1404 [0 | 0.00
=== PAGE 2 ===
ss EZ, OCTOBER 16, 2026
QV Y
Louisiana Department of Conservation and Energy
COASTAL USE PERMITS NOT REQUIRED OF ACTIVITIES EXEMPT FROM PERMITTING
AND/OR CORPS AREA OR GENERAL PERMIT
NAME PARISH CUPNO COENO
PORT OF IBERIA IBERIA P20260810
ENTERGY LOUISIANA, LLC ORLEANS P2026081 1
=== PAGE 3 ===
PERMITS ISSUED WITH CONDITIONS TO MINIMIZE ENVIRONMENTAL IMPACTS
NAME PARISH CUPNO COENO
LA STORAGE, LLC CAMERON P20200955  MVN-2008-03027-
WBB
SABINE PASS LIQUEFACTION, LLC AND SABINE CROSSING CAMERON P20240165
PIPELINE, LLC
SLU- TURTLE COVE ENVIRONMENTAL HEALTH AND SAFETY ST. JOHN THE P20260123 MVN-2004-02318-
BAPTIST WLs
PORT OF SOUTH LOUISANA ST. JOHN THE BAPTIST 20250603 + MVN-2025-00679-ENP
WOODLAND BIOFUELS INC./PORT OF SOUTH LOUISIANA ST. JOHN THE BAPTIST — P20250456
ST. BERNARD P20260145 ~— MVN-2026-00264-
WLS
VERMILION PARISH POLICE JURY VERMILION P20240958 — MVN-2024-00997-
WBB.
=== PAGE 4 ===
PERMITS APPLICATIONS WITHDRAWN
NAME PARISH CUPNO COENO WITHDRAWN DATE
VENTURE GLOBAL CP2 LNG, LLC CAMERON P20260097 11/20/2026
LOCAL CONCERN PERMIT APPLICATIONS
NAME PARISH CUPNO
DOE, JANE CAMERON P20260836
ROBERTSON PRODUCE OF SHREVEPORT CADDO P20250442
"""

# pdftotext -layout of a 2025 report (SR_11_01_2025 shape): columns survive, wraps sit under their column.
LAYOUT = """                                     DATE:                           NOVEMBER 03, 2025
                                     SUBJECT: COASTAL USE PERMIT STATUS REPORT & NOTICE OF PERMIT DECISIONS
                                                                 16 OCT 25 - 31 OCT 25
                   PERMITS ISSUED WITH CONDITIONS TO MINIMIZE ENVIRONMENTAL IMPACTS
 NAME                                                  PARISH          CUPNO       COENO
ST. CHARLES PARISH DEPARTMENT OF PUBLIC                ST. CHARLES     P20250630   MVN-2015-00286-
WORKS                                                                              EDM
AIR PRODUCTS AND CHEMICALS, INC.                       ST. JOHN THE    P20250753
                                                       BAPTIST
"""

INDEX = """<a href="/assets/OCM/PublicNotices/SR_2026/SR_10_16_2026.pdf">01 OCT 2026 - 15 OCT 2026</a>
<a href="https://denr.louisiana.gov/assets/OCM/PublicNotices/SR_2026/SR_10_16_2026.pdf"></a>
<a href="/assets/OCM/PublicNotices/SR_2026/SR_06_16_2026.pdf"></a>
<a href="/assets/OCM/PublicNotices/SR_2021/SR_11_18_21.pdf">01 NOV 2021 - 15 NOV 1021</a>
<a href="/assets/OCM/PublicNotices/SR_2026/SR_04_16_2026.pdf">01- Apr 2026 - 15 April 2026</a>"""


def rows_by_cup(text):
    return {r["cup"]: r for r in S.parse_text(text)["rows"]}


class ParseOCR(unittest.TestCase):
    def setUp(self):
        self.out = S.parse_text(OCR)
        self.rows = {r["cup"]: r for r in self.out["rows"]}

    def test_header(self):
        self.assertEqual((self.out["start"], self.out["end"], self.out["report_date"]),
                         ("2026-10-01", "2026-10-15", "2026-10-16"))

    def test_summary_table_is_not_rows(self):
        self.assertTrue(all(r["page"] >= 2 for r in self.out["rows"]))

    def test_split_and_bare_cup_numbers(self):
        self.assertIn("P20260811", self.rows)  # "P2026081 1"
        self.assertEqual(self.rows["P20250603"]["applicant"], "PORT OF SOUTH LOUISANA")  # P dropped by OCR
        self.assertEqual(self.rows["P20250603"]["corps"], "MVN-2025-00679-ENP")

    def test_sections(self):
        self.assertEqual(self.rows["P20260810"]["section"], "not-required")
        self.assertEqual(self.rows["P20200955"]["section"], "issued")
        self.assertEqual(self.rows["P20260097"]["section"], "withdrawn")
        self.assertEqual(self.rows["P20260836"]["section"], "local-concern")

    def test_continuations(self):
        self.assertEqual(self.rows["P20200955"]["corps"], "MVN-2008-03027-WBB")
        self.assertEqual(self.rows["P20240165"]["applicant"],
                         "SABINE PASS LIQUEFACTION, LLC AND SABINE CROSSING PIPELINE, LLC")
        r = self.rows["P20260123"]
        self.assertEqual((r["parish"], r["corps"]), ("ST. JOHN THE BAPTIST", "MVN-2004-02318-WLS"))
        self.assertEqual(self.rows["P20240958"]["corps"], "MVN-2024-00997-WBB")

    def test_dash_junk_and_missing_applicant(self):
        self.assertIn("P20250456", self.rows)
        self.assertEqual(self.rows["P20260145"]["applicant"], "")
        self.assertEqual(self.rows["P20260145"]["corps"], "MVN-2026-00264-WLS")
        self.assertTrue(any("applicant not read for P20260145" in g for g in self.out["gaps"]))

    def test_withdrawn_date_and_inland_parish(self):
        self.assertEqual(self.rows["P20260097"]["date"], "2026-11-20")
        self.assertEqual(self.rows["P20250442"]["parish"], "CADDO")

    def test_no_unparsed_cup_lines(self):
        self.assertEqual([g for g in self.out["gaps"] if "did not parse" in g], [])
        self.assertEqual(len(self.out["rows"]), 12)

    def test_unparsable_cup_line_is_a_gap(self):
        out = S.parse_text("PERMITS ISSUED WITH CONDITIONS TO MINIMIZE\nSOMEONE NOWHERE P20261234\n")
        self.assertEqual(out["rows"], [])
        self.assertTrue(out["gaps"] and "did not parse" in out["gaps"][0])


class ParseLayout(unittest.TestCase):
    def test_wraps_under_columns(self):
        out = S.parse_text(LAYOUT)
        rows = {r["cup"]: r for r in out["rows"]}
        self.assertEqual((out["start"], out["end"]), ("2025-10-16", "2025-10-31"))
        self.assertEqual(rows["P20250630"]["applicant"], "ST. CHARLES PARISH DEPARTMENT OF PUBLIC WORKS")
        self.assertEqual(rows["P20250630"]["corps"], "MVN-2015-00286-EDM")
        self.assertEqual(rows["P20250753"]["parish"], "ST. JOHN THE BAPTIST")


class Index(unittest.TestCase):
    def test_dedupe_labels_and_typos(self):
        idx = S.parse_index(INDEX)
        by = {(e["folder"], e["file"]): e for e in idx}
        self.assertEqual(len(idx), 4)  # www and bare host link the same file once
        self.assertEqual(by[(2026, "SR_10_16_2026.pdf")]["start"], "2026-10-01")
        self.assertIsNone(by[(2026, "SR_06_16_2026.pdf")]["start"])
        self.assertEqual(by[(2021, "SR_11_18_21.pdf")]["end"], "2021-11-15")  # "1021" in the label
        self.assertEqual(by[(2026, "SR_04_16_2026.pdf")]["end"], "2026-04-15")


class SearchAndCoverage(unittest.TestCase):
    def setUp(self):
        p = S.parse_text(OCR)
        self.reports = [{"file": "SR_10_16_2026.pdf", "url": "u", "start": p["start"], "end": p["end"],
                         "report_date": p["report_date"], "method": "ocr", "rows": p["rows"], "gaps": [], "verify": None,
                         "pages": 4}]

    def test_filters(self):
        self.assertEqual([r["cup"] for r in S.search(self.reports, applicants=["sabine pass"])], ["P20240165"])
        self.assertEqual([r["cup"] for r in S.search(self.reports, parishes=["Vermillion Parish"])], ["P20240958"])
        self.assertEqual([r["cup"] for r in S.search(self.reports, cups=["P2026081 1"])], ["P20260811"])
        hits = S.search(self.reports, parishes=["Cameron"], sections=["withdrawn"])
        self.assertEqual([r["cup"] for r in hits], ["P20260097"])
        self.assertEqual(hits[0]["status"], "application withdrawn")

    def test_missing_cup_note_names_pending_applications(self):
        a = types.SimpleNamespace(applicant=None, cup=["P20260831"], parish=None, section=None)
        out = S.result(self.reports, [], "2026-10-01", "2026-10-15", [], a)
        self.assertIn("pending", out["notes"][0])
        self.assertIn("under review", out["scope"])

    def test_coverage_finds_missing_half_months(self):
        cov = S.coverage(self.reports, "2026-09-01", "2026-10-31")
        self.assertIn("2026-09-01 to 2026-09-15", cov["missing_periods"])
        self.assertIn("2026-10-16 to 2026-10-31", cov["missing_periods"])
        self.assertNotIn("2026-10-01 to 2026-10-15", cov["missing_periods"])

    def test_half_months(self):
        self.assertEqual(S.half_months(dt.date(2024, 2, 10), dt.date(2024, 2, 20)),
                         [(dt.date(2024, 2, 1), dt.date(2024, 2, 15)), (dt.date(2024, 2, 16), dt.date(2024, 2, 29))])


if __name__ == "__main__":
    unittest.main()
