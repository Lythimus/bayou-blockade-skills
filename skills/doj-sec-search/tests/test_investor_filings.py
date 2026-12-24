"""Offline tests for investor_filings.py. No network and no edgartools.

The fixture is BKV Corp's submissions-API document saved 2026-12-22, trimmed to its 8-K, 10-K,
10-K/A, CORRESP and UPLOAD rows.

Run: python3 -B -m unittest discover -s skills/doj-sec-search/tests
"""
import contextlib
import importlib.util
import io
import json
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve()
spec = importlib.util.spec_from_file_location("investor_filings", HERE.parents[1] / "investor_filings.py")
inv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inv)
SUB = json.loads((HERE.parent / "fixtures" / "submissions_bkv.json").read_text())


class FindHits(unittest.TestCase):
    TEXT = ("Intro. " * 50 + "We have filed applications to seek Class VI permits, one of which is in "
            "the State of Louisiana. " + "Filler. " * 200 + "A second louisiana mention. " + "End. " * 50)

    def test_nearby_terms_fold_into_one_excerpt(self):
        hits = inv.find_hits(self.TEXT, ["Class VI", "Louisiana"], width=100)
        self.assertEqual(len(hits), 2)
        self.assertEqual(hits[0][0], "Class VI")
        self.assertIn("State of Louisiana", hits[0][1])

    def test_case_insensitive_and_term_reported_as_found(self):
        hits = inv.find_hits(self.TEXT, ["LOUISIANA"], width=40)
        self.assertEqual([t for t, _ in hits], ["Louisiana", "louisiana"])

    def test_max_hits_and_ellipses(self):
        hits = inv.find_hits(self.TEXT, ["Louisiana"], width=40, max_hits=1)
        self.assertEqual(len(hits), 1)
        self.assertTrue(hits[0][1].startswith("… ") and hits[0][1].endswith(" …"))

    def test_terms_are_literal_not_regex(self):
        self.assertEqual(inv.find_hits("costs rose 45Q.", ["45Q."]), [("45Q.", "costs rose 45Q.")])
        self.assertEqual(inv.find_hits("anything", ["a.y"]), [])

    def test_empty_inputs(self):
        self.assertEqual(inv.find_hits("", ["x"]), [])
        self.assertEqual(inv.find_hits("x", []), [])


class SubmissionsRows(unittest.TestCase):
    def test_eightk_item_filter_and_url(self):
        rows = inv.submissions_rows(SUB, {"8-K"}, "2026-12-01", ["2.03"])
        self.assertEqual([r["filed"] for r in rows], ["2026-12-21"])
        self.assertEqual(rows[0]["items"], ["1.01", "1.02", "2.03", "9.01"])
        self.assertEqual(rows[0]["url"], "https://www.sec.gov/Archives/edgar/data/1838406/"
                                         "000110465926139349/tm2632270d1_8k.htm")

    def test_letters_include_staff_uploads(self):
        forms = {r["form"] for r in inv.submissions_rows(SUB, {"UPLOAD", "CORRESP"})}
        self.assertEqual(forms, {"UPLOAD", "CORRESP"})

    def test_since_is_inclusive(self):
        rows = inv.submissions_rows(SUB, {"8-K"}, "2026-12-21")
        self.assertEqual([r["filed"] for r in rows], ["2026-12-21"])

    def test_pad_cik(self):
        self.assertEqual(inv.pad_cik("1838406"), "0001838406")
        self.assertEqual(inv.pad_cik("CIK0001838406"), "0001838406")


class Cli(unittest.TestCase):
    def test_eightk_prints_labels(self):
        inv.http_json = lambda url: SUB
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            inv.main(["eightk", "1838406", "--items", "2.03", "--since", "2026-09-01"])
        text = out.getvalue()
        self.assertIn("2.03 new debt obligation", text)
        self.assertIn("3.02 unregistered equity sale", text)


if __name__ == "__main__":
    unittest.main()
