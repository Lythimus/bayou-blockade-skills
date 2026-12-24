"""Offline tests for frame_check.py (no network)."""
import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import frame_check as fc  # noqa: E402

HEADER = ",".join(fc.COLUMNS) + "\n"


def run(argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = fc.main(argv)
    return code, out.getvalue()


def write(tmp, name, text):
    p = Path(tmp) / name
    p.write_text(text, encoding="utf-8")
    return p


class ShippedTable(unittest.TestCase):
    def test_shipped_table_lints_clean(self):
        header, rows = fc.read_table(fc.SHIPPED)
        errs, _ = fc.problems(header, rows, shipped=True, known_ids=fc.evidence_ids())
        self.assertEqual(errs, [])
        self.assertTrue(rows)

    def test_shipped_rows_are_never_private(self):
        _, rows = fc.read_table(fc.SHIPPED)
        self.assertFalse([r for r in rows if r["tier"] == "private"])


class Lint(unittest.TestCase):
    def test_private_row_in_shipped_table_is_an_error(self):
        rows = [dict.fromkeys(fc.COLUMNS, "x") | {"id": "P1", "tier": "private", "avoid": "a"}]
        errs, _ = fc.problems(fc.COLUMNS, rows, shipped=True, known_ids=set())
        self.assertTrue(any("private" in e for e in errs))

    def test_unknown_evidence_id(self):
        rows = [dict.fromkeys(fc.COLUMNS, "x") | {"id": "S1", "tier": "lead", "avoid": "a", "evidence": "E-99"}]
        errs, _ = fc.problems(fc.COLUMNS, rows, known_ids={"E-01"})
        self.assertTrue(any("E-99" in e for e in errs))

    def test_missing_evidence_and_bad_tier(self):
        rows = [dict.fromkeys(fc.COLUMNS, "x") | {"id": "S1", "tier": "rumor", "evidence": ""}]
        errs, _ = fc.problems(fc.COLUMNS, rows)
        self.assertTrue(any("tier" in e for e in errs))
        self.assertTrue(any("no evidence" in e for e in errs))

    def test_duplicate_ids(self):
        r = dict.fromkeys(fc.COLUMNS, "x") | {"id": "S1", "tier": "field"}
        errs, _ = fc.problems(fc.COLUMNS, [r, dict(r)])
        self.assertTrue(any("duplicate" in e for e in errs))


class Check(unittest.TestCase):
    def test_matches_whole_words_case_insensitively(self):
        with tempfile.TemporaryDirectory() as tmp:
            table = write(tmp, "s.csv", HEADER + "T1,Facebook,Mark Zuckerberg's Meta,all,,field,our test,,\n")
            draft = write(tmp, "d.md", "facebook wants power.\nFacebooking is not a word.\n")
            code, out = run(["check", str(draft), "--swaps", str(table), "--no-private"])
        self.assertEqual(code, 0)
        self.assertIn("line 1", out)
        self.assertNotIn("line 2", out)

    def test_skips_fenced_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            table = write(tmp, "s.csv", HEADER + "T1,Facebook,X,all,,field,our test,,\n")
            draft = write(tmp, "d.md", "```\nFacebook\n```\n")
            _, out = run(["check", str(draft), "--swaps", str(table), "--no-private"])
        self.assertNotIn("line 2", out)

    def test_audience_filter(self):
        with tempfile.TemporaryDirectory() as tmp:
            table = write(tmp, "s.csv", HEADER + "T1,widget,gadget,Hunter,,field,t,,\n")
            draft = write(tmp, "d.md", "a widget\n")
            _, hunter = run(["check", str(draft), "--swaps", str(table), "--no-private", "--audience", "hunter"])
            _, parent = run(["check", str(draft), "--swaps", str(table), "--no-private", "--audience", "Parent"])
        self.assertIn("gadget", hunter)
        self.assertNotIn("gadget", parent)

    def test_private_file_read_and_flagged(self):
        with tempfile.TemporaryDirectory() as tmp:
            priv = write(tmp, "p.csv", HEADER + "P1,power plant,monopoly utility,all,,private,survey,,\n")
            draft = write(tmp, "d.md", "A new power plant.\n")
            _, out = run(["check", str(draft), "--private-file", str(priv)])
            _, off = run(["check", str(draft), "--private-file", str(priv), "--no-private"])
        self.assertIn("monopoly utility", out)
        self.assertIn("never name or cite", out)
        self.assertNotIn("monopoly utility", off)

    def test_shipped_rate_hike_swap(self):
        with tempfile.TemporaryDirectory() as tmp:
            draft = write(tmp, "d.md", "Entergy wants a rate hike.\n")
            _, out = run(["check", str(draft), "--no-private"])
        self.assertIn("S001", out)


class ABTest(unittest.TestCase):
    def test_real_difference(self):
        r = fc.compare((50, 1000), (100, 1000))
        self.assertEqual(r["verdict"], "real difference")
        self.assertAlmostEqual(r["diff"], 0.05)
        self.assertLess(r["p"], 0.001)

    def test_cant_tell(self):
        self.assertEqual(fc.compare((50, 500), (55, 500))["verdict"], "can't tell")

    def test_too_small(self):
        self.assertEqual(fc.compare((2, 40), (9, 40))["verdict"], "too small to read")
        self.assertEqual(fc.compare((5, 500), (30, 500))["verdict"], "too small to read")

    def test_bad_input(self):
        code, _ = run(["abtest", "--a", "60/50", "--b", "1/2"])
        self.assertEqual(code, 2)

    def test_readout(self):
        code, out = run(["abtest", "--a", "34/500", "--b", "61/500", "--label-a", "rate hike", "--label-b", "bill"])
        self.assertEqual(code, 0)
        self.assertIn("Verdict: real difference", out)
        self.assertIn("bill did better", out)


if __name__ == "__main__":
    unittest.main()
