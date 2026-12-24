"""Tests for allies.py. Fixtures are synthetic; none of their values are real."""
import contextlib
import io
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.dont_write_bytecode = True
import allies  # noqa: E402

FX = HERE / "fixtures"


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = allies.main([str(a) for a in argv])
    return code, out.getvalue()


class Classify(unittest.TestCase):
    def test_words_then_codes(self):
        self.assertEqual(allies.classify("SAMPLE ROD AND GUN CLUB", "", 7), "outdoors")
        # Seen in the live Louisiana file (2026-12-14): N6x is amateur sports, mostly youth leagues,
        # and D2x is animal protection; neither is hunting or fishing.
        self.assertEqual(allies.classify("SAMPLE TRAVEL BASEBALL", "N63", 3), "schools")
        self.assertEqual(allies.classify("SAMPLE UMPIRES", "N60", 3), "schools")
        self.assertIsNone(allies.classify("SAMPLE HUMANE SOCIETY", "D20", 3))
        self.assertEqual(allies.classify("SAMPLE MARSH DUCK CLUB", "N99", 7), "outdoors")
        self.assertEqual(allies.classify("SAMPLE WILDLIFE TRUST", "D30", 3), "outdoors")
        self.assertEqual(allies.classify("SAMPLE PARISH FARM BUREAU", "", 5), "farm")
        self.assertEqual(allies.classify("ANYTHING", "W30", None), "veterans")
        self.assertEqual(allies.classify("ANYTHING", "", 6), "business")
        self.assertIsNone(allies.classify("SAMPLE ARTS LEAGUE", "A20", 3))
        # "parish" in a Louisiana name is a place, not a congregation
        self.assertNotEqual(allies.classify("SAMPLE PARISH COUNCIL ON AGING", "", 3), "church")


class Find(unittest.TestCase):
    def test_groups(self):
        g = allies.find(FX / "eo_sample.csv", {"70000", "70001"}, FX / "extra.csv")
        self.assertEqual(len(g["outdoors"]), 1)
        self.assertEqual(len(g["farm"]), 1)  # the food pantry (NTEE K31) is not a farm group
        self.assertEqual(len(g["business"]), 2)
        self.assertEqual(len(g["church"]), 2)  # duplicate church from the extra list dropped
        self.assertNotIn("heritage", g)  # the garden club is outside the ZIPs

    def test_cli_no_street(self):
        code, out = run("find", FX / "eo_sample.csv", "--zips", "70000", "--types", "outdoors,veterans")
        self.assertEqual(code, 0)
        self.assertIn("Sample Bayou Rod And Gun Club".upper(), out)
        self.assertIn("Hunter, Fisherman", out)
        self.assertNotIn("SAMPLE RD", out)
        self.assertNotIn("FARM BUREAU", out)

    def test_bad_file(self):
        code, _ = run("find", FX / "extra.csv", "--zips", "70000")
        self.assertEqual(code, 2)

    def test_types(self):
        code, out = run("types")
        self.assertIn("| church |", out)


if __name__ == "__main__":
    unittest.main()
