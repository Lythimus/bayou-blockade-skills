"""Offline tests for tourism.py (no network)."""
import contextlib
import csv
import io
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, ".."))
import tourism as t  # noqa: E402

FIX = os.path.join(HERE, "fixtures")
SQUARE = {"rings": [[[-90.01, 30.01], [-89.99, 30.01], [-89.99, 29.99], [-90.01, 29.99], [-90.01, 30.01]]]}
DOM = {"Mang_Name": {"SFW": "State Fish and Wildlife", "CITY": "City Land"},
       "Mang_Type": {"STAT": "State", "LOC": "Local Government"},
       "Des_Tp": {"SCA": "State Conservation Area", "LP": "Local Park"},
       "Pub_Access": {"OA": "Open Access", "RA": "Restricted Access"}}


def read(name):
    with open(os.path.join(FIX, name)) as fh:
        return fh.read()


def feat(name, mang, des, access, acres, geom, loc_ds="3301", feat_class="Fee"):
    return {"attributes": {"Unit_Nm": name, "Mang_Name": mang, "Mang_Type": "STAT", "Des_Tp": des,
                           "Loc_Ds": loc_ds, "Pub_Access": access, "GIS_Acres": acres, "FeatClass": feat_class},
            "geometry": geom}


class Geometry(unittest.TestCase):
    def test_inside_and_edge(self):
        self.assertEqual(t.distance_mi(30.0, -90.0, SQUARE), 0.0)
        self.assertAlmostEqual(t.distance_mi(30.02, -90.0, SQUARE), 0.69, places=2)

    def test_polyline_not_closed(self):
        line = {"paths": [[[-90.0, 30.0], [-90.0, 30.1], [-89.9, 30.1]]]}
        self.assertGreater(t.distance_mi(30.0, -89.9, line), 3)

    def test_no_geometry(self):
        self.assertIsNone(t.distance_mi(30.0, -90.0, None))


class Parishes(unittest.TestCase):
    def test_table_has_64(self):
        self.assertEqual(len(t.parishes()), 64)

    def test_resolve_forms(self):
        self.assertEqual(t.resolve_parish("St. John"), ("St. John the Baptist Parish", "22095"))
        self.assertEqual(t.resolve_parish("saint charles parish"), ("St. Charles Parish", "22089"))
        self.assertEqual(t.resolve_parish("22089")[0], "St. Charles Parish")

    def test_ambiguous_or_unknown(self):
        with self.assertRaises(SystemExit):
            t.resolve_parish("St.")
        with self.assertRaises(SystemExit):
            t.resolve_parish("Harris")


class Spending(unittest.TestCase):
    def setUp(self):
        self.p = t.parse_lot(read("lot_tables_excerpt.txt"))

    def test_year_and_counts(self):
        self.assertEqual(self.p["year"], 2025)
        self.assertEqual(len(self.p["impacts"]), 6)
        self.assertEqual(len(self.p["spending"]), 5)

    def test_impacts_row(self):
        r = self.p["impacts"]["St. John the Baptist Parish"]
        self.assertEqual((r["employment_direct"], r["employment_total"]), (288, 448))
        self.assertEqual(r["state_local_taxes_direct_musd"], 5.4)
        self.assertEqual(r["spending_total_musd"], 78.2)

    def test_spending_row_and_negative_growth(self):
        r = self.p["spending"]["St. Charles Parish"]
        self.assertEqual(r["total_musd"], 88.6)
        self.assertEqual(r["growth_pct"], -5.9)
        self.assertEqual(r["lodging_musd"], 8.2)

    def test_state_total_thousands(self):
        self.assertEqual(self.p["impacts"]["Louisiana Total"]["employment_direct"], 119293)
        self.assertEqual(self.p["spending"]["Louisiana Total"]["total_musd"], 17185.9)

    def test_reconcile_flags_partial_read(self):
        w = t.reconcile(self.p)  # an excerpt: too few parishes, sums short of the total
        self.assertTrue(any("expected 64" in x for x in w))
        self.assertTrue(any("sum to" in x for x in w))

    def test_spelling_match(self):
        # BLS spells it "De Soto"; the Office of Tourism "DeSoto".
        self.assertEqual(t.lot_for(self.p, "De Soto Parish"), "DeSoto Parish")

    def test_no_rows_is_an_error(self):
        with mock.patch.object(t, "pdf_text", return_value="nothing here"):
            with self.assertRaises(t.SourceError):
                t.spending("x.pdf", "St. Charles")


class Jobs(unittest.TestCase):
    def test_private_rows_and_suppression(self):
        rows = t.parse_qcew(read("qcew_excerpt.csv"))
        self.assertEqual(rows["1026"]["employment"], 1321)
        self.assertFalse(rows["1026"]["suppressed"])
        self.assertTrue(rows["712"]["suppressed"])
        self.assertIsNone(rows["712"]["employment"])
        self.assertEqual(rows["712"]["establishments"], 1)
        self.assertEqual(rows["10"]["employment"], 22765)  # private, not all ownerships (26,212)

    def test_jobs_falls_back_a_year(self):
        text = read("qcew_excerpt.csv")
        calls = []

        def fake(url, params=None):
            calls.append(url)
            if len(calls) == 1:
                raise t.SourceError("HTTP 404")
            return text.encode()
        with mock.patch.object(t, "fetch", side_effect=fake):
            r = t.jobs("St. Charles")
        self.assertEqual(len(calls), 2)
        self.assertEqual(r["leisure_share_of_private"], round(1321 / 22765, 4))


class Places(unittest.TestCase):
    def test_padus_groups_and_never_sums_acres(self):
        feats = [feat("Maurepas Swamp WMA", "SFW", "SCA", "RA", 30531, SQUARE),
                 feat("Maurepas Swamp WMA", "SFW", "SCA", "RA", 36972, SQUARE),
                 feat("Town Park", "CITY", "LP", "OA", 5, {"x": -90.0, "y": 30.05}, loc_ds="LP")]
        rows = t.summarize_padus(30.0, -90.0, feats, DOM)
        self.assertEqual(rows[0]["unit"], "Maurepas Swamp WMA")
        self.assertEqual(rows[0]["largest_record_acres"], 36972)
        self.assertEqual(rows[0]["records"], 2)
        self.assertEqual(rows[0]["miles"], 0.0)
        self.assertEqual(rows[0]["manager"], "State Fish and Wildlife")
        self.assertEqual(rows[0]["public_access"], "Restricted Access")
        self.assertIsNone(rows[1]["local_designation"])  # Loc_Ds that repeats Des_Tp is dropped

    def test_source_failure_is_exit_2(self):
        def boom(*a, **k):
            raise t.SourceError("down")
        with mock.patch.object(t, "get_json", side_effect=boom), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            code = t.main(["places", "--lat", "30.0", "--lon", "-90.6"])
        self.assertEqual(code, 2)
        self.assertIn("NOT CHECKED", out.getvalue())

    def test_outside_louisiana(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(t.main(["places", "--lat", "40.0", "--lon", "-90.0"]), 4)


class Visits(unittest.TestCase):
    def test_parse(self):
        recs = [{"UnitCode": "JELA", "Year": 2025, "Month": m, "RecreationVisitors": 100} for m in range(1, 13)]
        recs.append({"UnitCode": "CARI", "Year": 2025, "Month": 1, "RecreationVisitors": 7})
        tot = t.parse_irma(recs)
        self.assertEqual(tot[("JELA", 2025)], [1200, 12])
        self.assertEqual(tot[("CARI", 2025)], [7, 1])


class Ledger(unittest.TestCase):
    def rows(self):
        p = t.parse_lot(read("lot_tables_excerpt.txt"))
        lot = {"year": p["year"], "impacts": p["impacts"]["St. Charles Parish"],
               "spending": p["spending"]["St. Charles Parish"]}
        qc = {"year": 2025, "source": "https://data.bls.gov/x.csv",
              "rows": [{"industry_code": "1026", "employment": 1264, "total_wages": 24221483}]}
        return t.ledger_rows("St. Charles Parish", lot, qc, "lot.pdf")

    def test_rows_are_values_at_risk(self):
        rows = self.rows()
        self.assertEqual(len(rows), 4)
        for r in rows:
            self.assertTrue(r["item"].startswith("Value at risk"))
            self.assertEqual((r["side"], r["category"]), ("cost", "tourism-recreation"))
            self.assertEqual(r["party"], "regional-public:St. Charles")
            self.assertEqual(r["low"], r["high"])

    def test_basis_by_source(self):
        b = {r["item"].split(":")[1].split(" in ")[0].strip(): r["basis"] for r in self.rows()}
        self.assertEqual(b["visitor spending"], "agency-estimate")
        self.assertEqual(b["leisure and hospitality employment"], "reported-actual")

    def test_no_tax_row(self):
        # Taxes come out of visitor spending; a tax row would be added to it on render.
        self.assertFalse(any("tax" in r["item"] for r in self.rows()))

    def test_spending_in_dollars(self):
        r = next(r for r in self.rows() if "visitor spending" in r["item"])
        self.assertEqual((r["low"], r["unit"], r["dollar_year"]), (88600000, "USD/yr", 2025))

    def test_header_and_refuse_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "rows.csv")
            t.write_rows(self.rows(), path)
            with open(path) as fh:
                self.assertEqual(next(csv.reader(fh)), t.LEDGER_COLS)
            with self.assertRaises(SystemExit):
                t.write_rows(self.rows(), path)

    def test_header_matches_helper(self):
        helper = os.path.join(HERE, "..", "..", "health-damages")
        sys.path.insert(0, helper)
        try:
            import it_ledger
        except ImportError:
            self.skipTest("health-damages helper not importable")
        cols = getattr(it_ledger, "COLUMNS", None) or getattr(it_ledger, "HEADER", None)
        if cols is None:
            self.skipTest("helper exposes no column list")
        self.assertEqual(list(cols), t.LEDGER_COLS)


if __name__ == "__main__":
    unittest.main()
