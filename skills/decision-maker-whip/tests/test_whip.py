"""Tests for whip.py. Fixtures are synthetic; none of their values are real."""
import contextlib
import csv
import io
import json
import sys
import unittest
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.dont_write_bytecode = True
import whip  # noqa: E402

FX = HERE / "fixtures"


def run(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = whip.main([str(a) for a in argv])
    return code, out.getvalue()


class Keys(unittest.TestCase):
    def test_both_orders(self):
        self.assertEqual(whip.key("Geymann, Brett F."), whip.key("Brett F. Geymann"))
        self.assertEqual(whip.key("Cole, Cy Jr."), whip.key("Cy Cole Jr."))
        self.assertNotEqual(whip.key("Landry, Jacob"), whip.key("Landry, Kimberly"))


class Import(unittest.TestCase):
    def setUp(self):
        self.v = json.loads((FX / "vote.json").read_text())

    def test_sides(self):
        rows = whip.import_legis(self.v, "Defer Involuntary", "Nay")
        side = {r["member"]: r["with_us"] for r in rows}
        self.assertEqual(side["Able, Ann"], "y")
        self.assertEqual(side["Baker, Bo"], "n")
        self.assertEqual(side["Eads, Ed"], "")  # absent is neither
        self.assertEqual(rows[0]["date"], "2099-05-01")

    def test_unknown_motion(self):
        with self.assertRaises(ValueError):
            whip.import_legis(self.v, "Table", "Nay")


class Margins(unittest.TestCase):
    def test_margin(self):
        ms = {m["race"]: m for m in whip.margins(whip.read_csv(FX / "results.csv"))}
        self.assertAlmostEqual(ms["District 2"]["margin"], 4.5)
        self.assertTrue(ms["District 3"]["unopposed"])
        code, out = run("margin", FX / "results.csv")
        self.assertIn("unopposed on this sheet", out)


class Grid(unittest.TestCase):
    def setUp(self):
        self.votes = whip.import_legis(json.loads((FX / "vote.json").read_text()), "Defer Involuntary", "Nay")

    def test_leans(self):
        rows, need, count = whip.grid(whip.read_csv(FX / "members.csv"), self.votes,
                                      whip.read_csv(FX / "statements.csv"), whip.read_csv(FX / "reach.csv"),
                                      date(2099, 12, 1))
        by = {r["member"]: r for r in rows}
        self.assertEqual(by["Ann Able"]["lean"], "with us")
        self.assertEqual(by["Cy Cole Jr."]["lean"], "leans with us")
        self.assertEqual(by["Bo Baker"]["lean"], "leans against")
        self.assertEqual(by["Di Dunn"]["lean"], "leans against")
        self.assertEqual(by["Ed Eads"]["lean"], "no record")
        self.assertEqual(need, 3)
        self.assertIn("affected voters exceed last margin", by["Ed Eads"]["exposure"])
        self.assertIn("won by 4.5 points", by["Bo Baker"]["exposure"])
        self.assertNotIn("on the ballot", " ".join(by["Cy Cole Jr."]["exposure"]))

    def test_cli(self):
        import tempfile, os
        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(self.votes[0]))
            w.writeheader()
            w.writerows(self.votes)
        try:
            code, out = run("grid", "--members", FX / "members.csv", "--votes", f.name,
                            "--statements", FX / "statements.csv", "--as-of", "2099-12-01")
        finally:
            os.unlink(f.name)
        self.assertEqual(code, 0)
        self.assertIn("2 with us or leaning, 3 needed of 5", out)
        self.assertIn("never publish it as a fact", out)
        self.assertIn("Short by 1", out)

    def test_bad_stance(self):
        with self.assertRaises(ValueError):
            whip.grid([{"member": "A B"}], [], [{"member": "A B", "stance": "maybe"}], [], date(2099, 1, 1))


if __name__ == "__main__":
    unittest.main()
