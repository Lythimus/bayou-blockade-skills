"""Offline tests for ethics_search.py personal financial disclosure parsing. No network.

Run: python3 -B -m unittest discover -s skills/la-power-map/tests

Fixtures: the Ethics PFD results and Details pages for one filer, saved 2026-11-21 with
ViewState removed.
"""
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import ethics_search as E  # noqa: E402


def page(name):
    return (HERE / "fixtures" / name).read_text(encoding="utf-8")


class Results(unittest.TestCase):
    def test_filer_row(self):
        rows = E.parse_pfd_results(page("pfd-results-skiba.html"))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["name"], "Heather Skiba")
        self.assertEqual(rows[0]["office"], "Councilman / District 2 / St. Charles")
        self.assertTrue(rows[0]["target"].endswith("LinkButton2"))


class Details(unittest.TestCase):
    def setUp(self):
        self.reports = E.parse_pfd_details(page("pfd-details-skiba.html"))

    def test_reports(self):
        self.assertEqual([r["report_id"] for r in self.reports],
                         ["PFD26001970", "PFD25003442", "PFD24001652", "PFD23009879"])
        self.assertTrue(self.reports[0]["url"].endswith("PFD26001970/EthicsDisclosureDownload.pdf"))

    def test_latest_annual(self):
        annual = [r for r in self.reports if r["type"].lower().startswith("annual")]
        self.assertEqual(sorted(annual, key=E.report_sort_key)[-1]["report_id"], "PFD26001970")


class OfficeMatch(unittest.TestCase):
    # Filers type their own office text; one parish council seat appears in all of these forms.
    def test_variants_match(self):
        for office in ["Councilman / District 2 / St. Charles",
                       "St. Charles Parish Council / District 6 / St. Charles",
                       "St. Charles Parish Council Member, at Large / Division B, At-Large / St. Charles",
                       "Councilman at Large / Division A / St. Charles"]:
            self.assertTrue(E.office_matches("St. Charles Parish Council", office), office)
            self.assertTrue(E.office_matches("council", office), office)

    def test_other_bodies_do_not(self):
        for office in ["School Board / District 3 / St. Charles",
                       "Jefferson Parish Council / District 1 / Jefferson",
                       "Councilman (Tier 2)"]:
            self.assertFalse(E.office_matches("St. Charles Parish Council", office), office)


if __name__ == "__main__":
    unittest.main()
