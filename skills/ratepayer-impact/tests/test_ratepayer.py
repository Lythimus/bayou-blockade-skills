"""Offline tests for ratepayer.py. Fixtures are synthetic; none of their values are real."""
import contextlib
import io
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
FX = HERE / "fixtures"
sys.path.insert(0, str(HERE.parent))
import ratepayer as rp  # noqa: E402


def run(argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = rp.main(argv)
    return code, out.getvalue()


class Parsing(unittest.TestCase):
    def test_amounts(self):
        self.assertEqual(rp.dollars("3.2B"), 3.2e9)
        self.assertEqual(rp.dollars("$550M"), 550e6)
        self.assertEqual(rp.dollars("1,234"), 1234)

    def test_shares(self):
        self.assertAlmostEqual(rp.fraction("35%"), 0.35)
        self.assertAlmostEqual(rp.fraction("0.35"), 0.35)
        self.assertAlmostEqual(rp.fraction("35"), 0.35)


class Eia861(unittest.TestCase):
    def test_columns_from_class_and_unit_rows(self):
        rows = rp.read_rows(FX / "sales_sample.csv")
        hi, cols = rp.sales_columns(rows)
        self.assertEqual(hi, 2)
        self.assertEqual(cols["residential customers"], 8)
        self.assertEqual(cols["industrial sales"], 13)

    def test_state_filter_and_bill(self):
        code, out = run(["eia861", str(FX / "sales_sample.csv"), "--state", "LA"])
        self.assertEqual(code, 0)
        self.assertIn("| Sample Electric A | Investor Owned | A | 800,000 | 938 | $125.00 | 13.33 | 30.0% |", out)
        self.assertNotIn("Sample Muni C", out)
        # EIA's imputed state row is labeled, and the state total counts it (as EIA's own average does)
        self.assertIn("Adjustment 2025 (EIA estimate for non-reporting utilities, not a utility)", out)
        self.assertIn("| **All rows above** | | | 865,000 |", out)

    def test_missing_class_is_not_zero(self):
        _, out = run(["eia861", str(FX / "sales_sample.csv"), "--utility", "Coop"])
        self.assertIn("90.9%", out)  # '.' industrial cells are skipped, not read as zero sales


class RevenueRequirement(unittest.TestCase):
    def test_schedule_totals(self):
        rows = rp.schedule(30.0, 30, 0.10)
        self.assertAlmostEqual(rows[0]["rr"], 1 + 3.0)
        self.assertAlmostEqual(sum(r["rr"] for r in rows), 30 + 0.10 * 30 * 15.5)

    def test_crf(self):
        self.assertAlmostEqual(rp.crf(0.0, 10), 0.0)
        self.assertAlmostEqual(rp.crf(0.08, 30), 0.0888274, places=6)

    def test_stranded_share(self):
        s = rp.stranded(1.0, 30, 0.08, 15)
        self.assertAlmostEqual(s["undepreciated"], 0.5)
        self.assertAlmostEqual(s["rr_after"] / s["rr_total"], (0.5 + 4 * 0.08) / (1 + 15.5 * 0.08))

    def test_contract_must_end_before_life(self):
        code = rp.main(["stranded", "--capital", "1M", "--life", "10", "--rate", "5%", "--contract-years", "10"])
        self.assertEqual(code, 2)

    def test_stranded_per_customer(self):
        code, out = run(["stranded", "--capital", "300M", "--life", "30", "--rate", "0", "--contract-years", "15",
                         "--exit-fee", "50M", "--res-share", "40%", "--customers", "500000"])
        self.assertEqual(code, 0)
        # 150M left, less 50M exit fee = 100M; 40% over 500,000 customers over 180 months
        self.assertIn("$0.44 a month for 15 years ($80 each in all)", out)


class Bill(unittest.TestCase):
    def test_range(self):
        code, out = run(["bill", "--annual", "120M", "--res-share-range", "30%,45%", "--customers", "1000000",
                         "--kwh", "1000", "--years", "15"])
        self.assertEqual(code, 0)
        self.assertIn("| 30.0% | $3.00 | $36.00 | 0.300 | $540 |", out)
        self.assertIn("| 45.0% | $4.50 |", out)


class Terms(unittest.TestCase):
    def test_terms_found_with_pages(self):
        found = rp.scan_terms([FX / "filing_sample.txt"])
        self.assertTrue(found["Contract term and extensions"])
        self.assertEqual(found["Minimum bill or minimum charge"][0][2], 7)
        self.assertTrue(found["Contribution in aid of construction (customer pays up front)"])
        self.assertTrue(found["Who bears stranded cost"])
        self.assertTrue(found["Redacted or confidential"])
        self.assertFalse(found["Ramp schedule"])

    def test_cli_marks_not_found(self):
        _, out = run(["terms", str(FX / "filing_sample.txt")])
        self.assertIn("| Ramp schedule | not found |", out)



class TermsReal(unittest.TestCase):
    """Shapes seen in the public testimony in LPSC Docket U-37425 (2026-12-14)."""

    def test_termination_wording(self):
        found = rp.scan_terms([FX / "filing_sample.txt"])
        texts = [t for _, _, _, t in found["Exit or termination payment"]]
        self.assertTrue(any("terminates the ESA" in t for t in texts))

    def test_garbled_warning(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rp.main(["terms", str(FX / "filing_sample.txt")])
        self.assertIn("broken font encoding", out.getvalue())


if __name__ == "__main__":
    unittest.main()
