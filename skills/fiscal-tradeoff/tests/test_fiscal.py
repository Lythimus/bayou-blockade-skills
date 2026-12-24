"""Tests for fiscal.py. Fixtures are synthetic; none of their values are real."""
import contextlib
import io
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.dont_write_bytecode = True
import fiscal  # noqa: E402

FX = HERE / "fixtures"


def run(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = fiscal.main([str(a) for a in argv])
    return code, out.getvalue()


class Parse(unittest.TestCase):
    def test_amounts(self):
        self.assertEqual(fiscal.dollars("3.2B"), 3.2e9)
        self.assertEqual(fiscal.dollars("$1,500"), 1500)
        self.assertEqual(fiscal.fraction("80%"), 0.8)
        self.assertEqual(fiscal.fraction("0.15"), 0.15)
        self.assertEqual(fiscal.fraction("15"), 0.15)
        with self.assertRaises(ValueError):
            fiscal.fraction("150%")


class Exempt(unittest.TestCase):
    def test_market_value(self):
        # $1B x 15% = $150M assessed; 100 mills -> $15M a year; 80% -> $12M; 10 years flat -> $120M
        r = fiscal.forgone(fiscal.millages(FX / "millage.csv"), 0.8, 10, assessed=150e6)
        self.assertAlmostEqual(r["taxes"], 15e6)
        self.assertAlmostEqual(r["years"][0][2], 12e6)
        self.assertAlmostEqual(r["term"], 120e6)
        school = r["bodies"][0]
        self.assertAlmostEqual(school[2], 0.5)
        self.assertAlmostEqual(school[3], 6e6)

    def test_decline(self):
        r = fiscal.forgone(fiscal.millages(FX / "millage.csv"), 0.8, 2, taxes=1e6, decline=0.1)
        self.assertAlmostEqual(r["years"][1][1], 0.9e6)
        self.assertAlmostEqual(r["term"], 0.8e6 + 0.72e6)

    def test_cli(self):
        code, out = run("exempt", "--millage", FX / "millage.csv", "--market", "1B", "--start-year", "2027")
        self.assertEqual(code, 0)
        self.assertIn("| Sample Parish School Board | 50.00 | 50.0% | $6,000,000 | $60,000,000 |", out)
        self.assertIn("| 2036 |", out)
        self.assertIn("payment in lieu of taxes", out)

    def test_needs_basis(self):
        code, _ = run("exempt", "--millage", FX / "millage.csv")
        self.assertEqual(code, 2)


class Others(unittest.TestCase):
    def test_equivalents(self):
        code, out = run("equivalents", "--amount", "6M", "--costs", FX / "costs.csv")
        self.assertIn("| Sample teacher salary and benefits | $75,000 | 80.0 |", out)
        self.assertIn("| Sample patrol deputy | $60,000 | 100.0 |", out)

    def test_per_job(self):
        code, out = run("per-job", "--forgone", "12M", "--jobs", "300", "--reported", "0")
        self.assertIn("$40,000", out)
        self.assertIn("no jobs reported", out)
        code, out = run("per-job", "--forgone", "12M")
        self.assertIn("promises no jobs", out)

    def test_fastlane_rate(self):
        # FastLane 20240196-ITE: $144,908,744 investment, millage_rate 0.1024, est. benefit $17,806,386.
        code, out = run("exempt", "--fastlane-rate", "0.1024", "--market", "144908744")
        self.assertEqual(code, 0)
        self.assertIn("102.40", out)
        self.assertIn("$17,806,386", out)
        code, out = run("exempt", "--fastlane-rate", "102.4", "--market", "1M")
        self.assertEqual(code, 2)

    def test_check(self):
        code, out = run("check", "--taxes", "15M", "--stated", "120M")
        self.assertIn("+0.0%", out)
        self.assertNotIn("doesn't follow", out)
        code, out = run("check", "--taxes", "15M", "--stated", "150M")
        self.assertIn("doesn't follow", out)


if __name__ == "__main__":
    unittest.main()
