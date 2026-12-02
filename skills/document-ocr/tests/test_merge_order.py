"""Tests for how merge-canonical.py matches Surya lines to a reader's units.

The window-narrowing they cover only exists on the rapidfuzz path (partial_ratio); the difflib
fallback scores whole windows, so these skip when rapidfuzz isn't importable.

Run: python3 -B -m unittest discover -s skills/document-ocr/tests
"""
import importlib.util
import os
import unittest

SKILL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location("merge_canonical", os.path.join(SKILL, "merge-canonical.py"))
mc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mc)

# A reader's units in its own reading order: a title, short lines, then one long line. The long
# line is matched first (longest first), while every unit is still unconsumed, so any 12-unit
# window starting at the title already contains it.
UNITS = [
    "CONFIDENTIALITY AGREEMENT",
    "January 30th",
    "by and between:",
    "St. Charles Parish Government",
    "Agreement.",
    "WITNESSETH:",
    "confidential information to the Receiving Parties solely for the purpose of evaluating a potential",
    "preliminary discussions regarding a possible Cooperative Endeavor Agreement",
]


@unittest.skipUnless(mc.MATCH_METHOD.startswith("rapidfuzz"), "rapidfuzz not installed")
class ReaderWindowTests(unittest.TestCase):
    def test_long_line_takes_its_own_position(self):
        res = mc.match_reader_to_page(list(UNITS), list(UNITS))
        self.assertEqual(res[6][0], "agree")
        self.assertEqual(res[6][2], 6)
        self.assertEqual(res[6][1], UNITS[6])

    def test_neighbours_keep_their_units(self):
        res = mc.match_reader_to_page(list(UNITS), list(UNITS))
        for i in range(len(UNITS)):
            self.assertEqual(res[i][0], "agree", UNITS[i])
            self.assertEqual(res[i][2], i, UNITS[i])

    def test_reading_order_follows_the_reader(self):
        # Surya's line order differs from the reader's; the reader's order must win.
        surya = [UNITS[6], UNITS[5], UNITS[4], UNITS[0], UNITS[7]]
        res = mc.match_reader_to_page(surya, list(UNITS))
        lines = [{"text": t} for t in surya]
        mc.assign_reading_order(lines, {i: pos for i, (_v, _t, pos) in res.items() if pos is not None})
        ordered = [l["text"] for l in sorted(lines, key=lambda l: l["reading_order"])]
        self.assertEqual(ordered, [UNITS[0], UNITS[4], UNITS[5], UNITS[6], UNITS[7]])

    def test_line_split_across_units_spans_them(self):
        units = ["Project Name:", "the Esperanza Site", "and more text", "unrelated words here"]
        res = mc.match_reader_to_page(["Project Name: the Esperanza Site"], list(units))
        self.assertEqual(res[0][0], "agree")
        self.assertEqual(res[0][2], 0)
        self.assertEqual(res[0][1], "Project Name: the Esperanza Site")


class ReadingOrderCoverageTests(unittest.TestCase):
    def test_sparse_matches_leave_order_to_geometry(self):
        lines = [{"text": str(i)} for i in range(10)]
        mc.assign_reading_order(lines, {0: 7, 9: 0})
        self.assertFalse(any("reading_order" in l for l in lines))

    def test_enough_matches_set_order_on_every_line(self):
        lines = [{"text": str(i)} for i in range(4)]
        mc.assign_reading_order(lines, {0: 3, 2: 1})
        self.assertTrue(all("reading_order" in l for l in lines))
        self.assertLess(lines[2]["reading_order"], lines[0]["reading_order"])


class AlignmentSpanTests(unittest.TestCase):
    def test_whole_window_without_alignment(self):
        original = mc.aligned_span
        try:
            mc.aligned_span = lambda target, joined: None
            self.assertEqual(mc.units_in_alignment("x", ["a", "b", "c"]), (0, 3))
        finally:
            mc.aligned_span = original

    def test_span_maps_to_overlapping_units(self):
        original = mc.aligned_span
        try:
            # "aa bb cc": "bb" sits at characters 3-5.
            mc.aligned_span = lambda target, joined: (3, 5)
            self.assertEqual(mc.units_in_alignment("bb", ["aa", "bb", "cc"]), (1, 2))
            mc.aligned_span = lambda target, joined: (1, 4)
            self.assertEqual(mc.units_in_alignment("a b", ["aa", "bb", "cc"]), (0, 2))
        finally:
            mc.aligned_span = original


if __name__ == "__main__":
    unittest.main()
