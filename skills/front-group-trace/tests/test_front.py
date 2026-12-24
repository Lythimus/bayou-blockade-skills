"""Tests for front.py. Fixtures are synthetic; none of their values are real."""
import contextlib
import io
import sys
import unittest
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.dont_write_bytecode = True
import front as tr  # noqa: E402

FX = HERE / "fixtures"


def run(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = tr.main([str(a) for a in argv])
    return code, out.getvalue()


class Dates(unittest.TestCase):
    def test_forms(self):
        self.assertEqual(tr.parse_day("2025-01-20T15:02:11Z"), date(2025, 1, 20))
        self.assertEqual(tr.parse_day("202212"), date(2022, 12, 1))
        self.assertIsNone(tr.parse_day(""))


class Npe(unittest.TestCase):
    def test_summary_and_jump(self):
        import json
        s = tr.org_summary(json.loads((FX / "org.json").read_text()))
        self.assertEqual(s["subsection"], "501(c)(4) social welfare")
        self.assertEqual(s["ruling"], date(2025, 2, 1))
        self.assertTrue(any("revenue jumped" in f for f in s["flags"]))

    def test_table(self):
        code, out = run("npe", FX / "org.json")
        self.assertEqual(code, 0)
        self.assertIn("| 2024 | 990 | $850,000 |", out)
        self.assertIn("| 2023 | 990-EZ |", out)
        self.assertIn("990-N", out)
        self.assertIn("Schedule B", out)
        # returns with and without extracted figures come in one table, oldest first
        self.assertLess(out.index("| 2022 | 990-N"), out.index("| 2023 | 990-EZ"))
        self.assertLess(out.index("| 2023 |"), out.index("| 2024 |"))

    def test_no_filings(self):
        code, out = run("npe", FX / "empty_org.json")
        self.assertIn("no returns on file", out)

    def test_search(self):
        code, out = run("search", FX / "search.json")
        self.assertIn("501(c)(7) social club", out)
        self.assertIn("page 1 of 1", out)


class Rdap(unittest.TestCase):
    def test_registration(self):
        code, out = run("rdap", FX / "rdap.json", "--anchor", "2025-01-15")
        self.assertEqual(code, 0)
        self.assertIn("sampleparishjobs.org | 2025-01-20 | 5 after", out)
        self.assertIn("Example Registrar, Inc.", out)
        self.assertIn("redacted or not given", out)


class Copies(unittest.TestCase):
    def test_shared_passage(self):
        texts = {p.name: p.read_text() for p in FX.glob("letter_*.txt")}
        found = tr.shared_passages(texts, 8, 2)
        self.assertEqual(len(found), 1)
        docs, passage = found[0]
        self.assertEqual(docs, ["letter_a.txt", "letter_b.txt"])
        self.assertTrue(passage.startswith("this project will bring hundreds"))
        self.assertTrue(passage.endswith("moving away"))

    def test_none(self):
        code, out = run("copies", FX / "letter_a.txt", FX / "letter_c.txt")
        self.assertIn("None found", out)


class Signals(unittest.TestCase):
    def test_verdicts(self):
        code, out = run("signals", FX / "signals.csv")
        self.assertEqual(code, 0)
        parts = out.split("# ")
        progress = next(p for p in parts if p.startswith("Citizens"))
        jobs = next(p for p in parts if p.startswith("Sample Jobs"))
        club = next(p for p in parts if p.startswith("Sample Rod"))
        self.assertIn("**documented", progress)
        self.assertIn("**indicated", jobs)
        self.assertIn("**unclear", club)

    def test_unknown_signal(self):
        import tempfile, os
        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False) as f:
            f.write("group,signal,evidence,source\nX,smells_fishy,,\n")
        try:
            code, _ = run("signals", f.name)
            self.assertEqual(code, 2)
        finally:
            os.unlink(f.name)


if __name__ == "__main__":
    unittest.main()
