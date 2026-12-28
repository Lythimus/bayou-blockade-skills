"""Tests for the line order render-txt.py falls back to when no reader supplied one.

Run: python3 -B -m unittest discover -s skills/document-ocr/tests
"""
import importlib.util
import os
import unittest

SKILL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location("render_txt", os.path.join(SKILL, "render-txt.py"))
rt = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rt)

# Boxes from an LDEQ permit page: number, citation and text columns whose tops differ by a few pixels.
ROWS = [
    ("1", [43, 172, 56, 181]), ("2", [43, 233, 56, 241]),
    ("[LAC a]", [70, 171, 180, 183]), ("[LAC b]", [69, 234, 188, 243]),
    ("Perform emissions testing for all point sources", [241, 170, 988, 189]),
    ("alternative plans as specified in the rule text", [241, 186, 977, 203]),
    ("Furnaces demonstrate continuous compliance with", [241, 232, 1022, 250]),
    ("parameters: oxygen content, fuel flow, and more", [241, 249, 985, 265]),
    ("November 10, 2004. Ambient air moisture content", [240, 264, 1018, 279]),
]
WANT = ["1", "[LAC a]", ROWS[4][0], ROWS[5][0], "2", "[LAC b]", ROWS[6][0], ROWS[7][0], ROWS[8][0]]


def order(rows, size=(1056, 814)):
    results = {"x": [{"page": 1, "image_bbox": [0, 0, *size],
                      "text_lines": [{"text": t, "bbox": b} for t, b in rows]}]}
    return [l["text"] for l in rt.sorted_page_lines(rt.surya_to_canonical(results)["pages"][0])]


class FallbackOrder(unittest.TestCase):
    def test_columns_of_one_printed_row_stay_together(self):
        self.assertEqual(order(ROWS), WANT)

    def test_page_scanned_sideways(self):
        up = [(t, [y0, 1056 - x1, y1, 1056 - x0]) for t, (x0, y0, x1, y1) in ROWS]
        down = [(t, [814 - y1, x0, 814 - y0, x1]) for t, (x0, y0, x1, y1) in ROWS]
        self.assertEqual(order(up, (814, 1056)), WANT)
        self.assertEqual(order(down, (814, 1056)), WANT)

    def test_a_tall_margin_mark_does_not_merge_rows(self):
        rows = [("stamp", [5, 90, 30, 400]), ("first line of text", [100, 100, 500, 112]),
                ("second line of text", [100, 115, 500, 127])]
        self.assertEqual([t for t in order(rows) if t != "stamp"], ["first line of text", "second line of text"])

    def test_reader_order_wins(self):
        lines = [{"text": "b", "bbox": [0, 0, 9, 9], "reading_order": 2}, {"text": "a", "bbox": [0, 50, 9, 59], "reading_order": 1}]
        self.assertEqual([l["text"] for l in rt.sorted_page_lines({"lines": lines})], ["a", "b"])


if __name__ == "__main__":
    unittest.main()
