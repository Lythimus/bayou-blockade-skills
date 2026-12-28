"""Tests for azure-to-results.py, and for how the rest of the evidence chain treats a document whose
lines came from Azure: one reader, which must never be counted as agreeing with itself.

Run: python3 -B -m unittest discover -s skills/document-ocr/tests
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest

SKILL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILLS = os.path.dirname(SKILL)
CONVERT = os.path.join(SKILL, "azure-to-results.py")


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, os.path.join(SKILL, filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


mc = load("merge_canonical", "merge-canonical.py")


def rect(x0, y0, x1, y1):
    return [x0, y0, x1, y0, x1, y1, x0, y1]


def azure_page(number, lines, width=8.5, height=11, unit="inch", offset=0, marks=()):
    """An analyzeResult page. lines: [(rect, [(word, confidence), ...])]. Offsets index into the
    whole document's text, as Azure's do, so a later page starts at a non-zero offset."""
    out_lines, words = [], []
    for box, ws in lines:
        start = offset
        for text, conf in ws:
            words.append({"content": text, "polygon": rect(*box), "confidence": conf,
                          "span": {"offset": offset, "length": len(text)}})
            offset += len(text) + 1
        out_lines.append({"content": " ".join(w[0] for w in ws), "polygon": rect(*box),
                          "spans": [{"offset": start, "length": offset - 1 - start}]})
    return {"pageNumber": number, "width": width, "height": height, "unit": unit, "angle": 0,
            "lines": out_lines, "words": words, "selectionMarks": list(marks)}


def layout(*pages, tables=()):
    return {"status": "succeeded",
            "analyzeResult": {"apiVersion": "2024-11-30", "pages": list(pages), "tables": list(tables)}}


HEADER = ((1.0, 1.0, 4.0, 1.25), [("Benzene", 0.99), ("12.5", 0.41), ("tpy", 1.0)])


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = tmp.name
        for d in ("azure", "canonical", os.path.join("results", "doc")):
            os.makedirs(os.path.join(self.work, d))
        self.azure = os.path.join(self.work, "azure", "doc.layout.json")
        self.results = os.path.join(self.work, "results", "doc", "results.json")
        self.canonical = os.path.join(self.work, "canonical", "doc.json")

    def run_script(self, *args):
        return subprocess.run([sys.executable, "-B", *args], capture_output=True, text=True)

    def convert(self, data, *extra):
        with open(self.azure, "w", encoding="utf-8") as f:
            json.dump(data, f)
        return self.run_script(CONVERT, self.azure, "--stem", "doc", "--out", self.results, *extra)

    def blocks(self, data):
        p = self.convert(data)
        self.assertEqual(p.returncode, 0, p.stderr)
        with open(self.results, encoding="utf-8") as f:
            return json.load(f)["doc"]


class ConverterTests(Case):
    def test_line_takes_the_shared_page_frame(self):
        block = self.blocks(layout(azure_page(1, [HEADER])))[0]
        self.assertEqual(block["image_bbox"], [0.0, 0.0, 816.0, 1056.0])
        self.assertEqual(block["engine"], "azure")
        line = block["text_lines"][0]
        self.assertEqual(line["text"], "Benzene 12.5 tpy")
        self.assertEqual(line["bbox"], [96.0, 96.0, 384.0, 120.0])

    def test_image_input_keeps_its_pixels(self):
        page = azure_page(1, [((100, 50, 300, 80), [("Unit", 0.9)])], 1700, 2200, "pixel")
        block = self.blocks(layout(page))[0]
        self.assertEqual(block["image_bbox"], [0.0, 0.0, 1700.0, 2200.0])
        self.assertEqual(block["text_lines"][0]["bbox"], [100.0, 50.0, 300.0, 80.0])

    def test_unknown_unit_is_refused(self):
        p = self.convert(layout(azure_page(1, [HEADER], unit="furlong")))
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("furlong", p.stderr)
        self.assertFalse(os.path.exists(self.results))

    def test_confidence_is_the_mean_of_the_lines_own_words(self):
        first = azure_page(1, [HEADER, ((1.0, 2.0, 2.0, 2.2), [("Total", 0.5)])])
        second = azure_page(2, [((1.0, 1.0, 2.0, 1.2), [("Flare", 0.7)])], offset=500)
        one, two = self.blocks(layout(first, second))
        self.assertEqual([l["confidence"] for l in one["text_lines"]], [0.8, 0.5])
        self.assertEqual(two["text_lines"][0]["confidence"], 0.7)

    def test_line_without_word_confidence_is_null_not_zero(self):
        page = azure_page(1, [HEADER])
        page["words"] = []
        self.assertIsNone(self.blocks(layout(page))[0]["text_lines"][0]["confidence"])

    def test_source_page_numbers_and_blank_pages_survive(self):
        blocks = self.blocks(layout(azure_page(7, [HEADER]), azure_page(9, [])))
        self.assertEqual([b["page"] for b in blocks], [7, 9])
        self.assertEqual(blocks[1]["text_lines"], [])

    def test_pages_azure_never_read_are_reported(self):
        p = self.convert(layout(azure_page(2, [HEADER]), azure_page(4, [])), "--page-count", "5")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("1,3,5", p.stderr)

    def test_long_runs_of_unread_pages_are_reported_as_ranges(self):
        p = self.convert(layout(azure_page(26, [HEADER])), "--page-count", "300")
        self.assertIn("pages 1-25,27-300;", p.stderr)

    def test_result_with_no_pages_is_refused(self):
        p = self.convert({"status": "running"})
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("no pages", p.stderr)

    def test_output_passes_the_results_shape_gate(self):
        self.blocks(layout(azure_page(1, [HEADER]), azure_page(2, [])))
        p = self.run_script(os.path.join(SKILL, "validate-surya-json.py"), self.results)
        self.assertEqual(p.returncode, 0, p.stderr)


class EvidenceChainTests(Case):
    TABLE = {"rowCount": 1, "columnCount": 1,
             "boundingRegions": [{"pageNumber": 1, "polygon": rect(0.9, 0.9, 4.1, 1.3)}],
             "cells": [{"rowIndex": 0, "columnIndex": 0, "content": "Benzene 12.5 tpy",
                        "boundingRegions": [{"pageNumber": 1, "polygon": rect(0.9, 0.9, 4.1, 1.3)}]}]}

    def merged(self):
        self.blocks(layout(azure_page(1, [HEADER]), tables=[self.TABLE]))
        p = self.run_script(os.path.join(SKILL, "merge-canonical.py"), self.results, self.canonical,
                            "--stem", "doc", "--backend", "azure", "--azure", self.azure)
        self.assertEqual(p.returncode, 0, p.stderr)
        with open(self.canonical, encoding="utf-8") as f:
            return json.load(f)

    def test_azure_does_not_agree_with_itself(self):
        canonical = self.merged()
        agreement = canonical["pages"][0]["lines"][0]["agreement"]
        self.assertEqual((agreement["m"], agreement["n"], agreement["agreed"]), (0, 0, []))
        self.assertEqual(canonical["match_method"], "none")

    def test_azure_still_votes_on_another_engines_line(self):
        self.blocks(layout(azure_page(1, [HEADER])))
        with open(self.results, encoding="utf-8") as f:
            results = json.load(f)
        results["doc"][0]["engine"] = "tesseract"
        with open(self.results, "w", encoding="utf-8") as f:
            json.dump(results, f)
        line = mc.build_canonical(self.results, "surya-only", {}, self.azure)["pages"][0]["lines"][0]
        self.assertEqual((line["agreement"]["m"], line["agreement"]["agreed"]), (1, ["azure"]))
        self.assertEqual((line["backend"], line["confidence_source"]), ("tesseract", "tesseract"))

    def test_line_names_azure_as_its_source(self):
        canonical = self.merged()
        line = canonical["pages"][0]["lines"][0]
        self.assertEqual((canonical["backend"], line["backend"], line["confidence_source"]),
                         ("azure", "azure", "azure"))

    def test_cells_still_attach(self):
        canonical = self.merged()
        self.assertEqual(canonical["pages"][0]["lines"][0]["cell"], {"table_id": "t0", "row": 0, "col": 0})

    def test_ocr_verify_reports_a_single_reader(self):
        self.merged()
        txt = os.path.join(self.work, "doc.txt")
        p = self.run_script(os.path.join(SKILL, "render-txt.py"), self.results, txt, self.canonical)
        self.assertEqual(p.returncode, 0, p.stderr)
        p = self.run_script(os.path.join(SKILLS, "ocr-verify", "pull-opinions.py"),
                            self.work, "doc", txt, "2")
        self.assertEqual(p.returncode, 0, p.stderr)
        line = json.loads(p.stdout)["lines"][0]
        self.assertEqual(line["text"], "Benzene 12.5 tpy")
        self.assertTrue(line["single_reader"])
        self.assertEqual(line["azure_words"]["confidences"], [0.99, 0.41, 1.0])

    def test_ocr_validate_reads_the_tables_and_numbers(self):
        self.merged()
        p = self.run_script(os.path.join(SKILLS, "ocr-validate", "extract-numerics.py"),
                            self.work, "--doc", "doc")
        self.assertEqual(p.returncode, 0, p.stderr)
        found = json.loads(p.stdout)["doc"]
        self.assertEqual(len(found["tables"]), 1)
        self.assertTrue(any(f.get("txt_cite") == "doc.txt:2" for f in found["facts"]))


if __name__ == "__main__":
    unittest.main()
