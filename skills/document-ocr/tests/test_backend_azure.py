"""Tests for OCR_BACKEND=azure: what it sends to Azure, what it refuses to send, and what it writes.

ocr-pipeline.sh, azure-layout.py, the merge and the renderer are the real ones. Azure is a local
HTTP server that speaks the two calls azure-layout.py makes, so nothing is billed.

Run: python3 -B -m unittest discover -s skills/document-ocr/tests
"""
import http.server
import importlib.util
import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.parse

SKILL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PIPELINE = os.path.join(SKILL, "ocr-pipeline.sh")
BASH = os.environ.get("TEST_BASH", shutil.which("bash"))
HAVE_POPPLER = all(shutil.which(t) for t in ("pdfinfo", "pdftotext", "pdftoppm", "pdfimages"))

PROSE = ["The permit application describes the proposed facility and the nearby river.",
         "Public comments must be received before the hearing closes in the evening.",
         "The applicant will report emissions from each stack to the department."]
TABLE = [["Pollutant", "Hourly", "Annual"], ["Benzene", "0.12", "0.53"], ["Toluene", "0.34", "1.49"],
         ["Xylene", "0.56", "2.45"], ["Styrene", "0.78", "3.42"], ["Hexane", "0.91", "3.99"]]
SCAN = None  # a page with no text layer


def text_ops(page):
    ops = []
    if page and isinstance(page[0], list):
        for r, row in enumerate(page):
            for c, cell in enumerate(row):
                ops.append(f"BT /F1 11 Tf {72 + 170 * c} {700 - 22 * r} Td ({cell}) Tj ET")
    else:
        for r, line in enumerate(page or []):
            ops.append(f"BT /F1 11 Tf 72 {700 - 22 * r} Td ({line}) Tj ET")
    return "\n".join(ops).encode()


def pdf_bytes(objs):
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    return bytes(out)


def stream(data, extra=b""):
    return b"<< /Length %d %s>>\nstream\n" % (len(data), extra) + data + b"\nendstream"


def make_pdf(path, pages):
    """pages: a list of text lines (prose), a list of rows (table), or SCAN."""
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(len(pages))).encode()
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [%s] /Count %d >>" % (kids, len(pages)),
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    for i, page in enumerate(pages):
        objs.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents %d 0 R "
                    b"/Resources << /Font << /F1 3 0 R >> >> >>" % (5 + 2 * i))
        objs.append(stream(text_ops(page)))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(pdf_bytes(objs))


def rect(x0, y0, x1, y1):
    return [x0, y0, x1, y0, x1, y1, x0, y1]


def expand(spec):
    out = []
    for part in spec.split(","):
        a, _, b = part.partition("-")
        out += range(int(a), int(b or a) + 1)
    return out


class FakeAzure(http.server.ThreadingHTTPServer):
    """Reads "azure page N" on every page it is asked for, and one table cell over the top half."""

    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.submissions, self.results, self.read_only_first, self.busy = [], [], None, False
        self.url = f"http://127.0.0.1:{self.server_address[1]}"
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def analyze(self, pages):
        if self.read_only_first:
            pages = pages[:self.read_only_first]
        out = []
        for n in pages:
            text = f"azure page {n}"
            out.append({"pageNumber": n, "width": 8.5, "height": 11, "unit": "inch", "angle": 0,
                        "lines": [{"content": text, "polygon": rect(1, 1, 3, 1.2),
                                   "spans": [{"offset": 100 * n, "length": len(text)}]}],
                        "words": [{"content": text, "polygon": rect(1, 1, 3, 1.2), "confidence": 0.9,
                                   "span": {"offset": 100 * n, "length": len(text)}}]})
        tables = [{"rowCount": 1, "columnCount": 1, "cells": [
            {"rowIndex": 0, "columnIndex": 0, "content": "cell",
             "boundingRegions": [{"pageNumber": n, "polygon": rect(0, 0, 8.5, 5.5)}]}]} for n in pages]
        return {"status": "succeeded", "analyzeResult": {"pages": out, "tables": tables, "paragraphs": []}}


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        spec = query.get("pages", [None])[0]
        total = len(re.findall(rb"/Type /Page(?![a-zA-Z])", body))
        self.server.submissions.append(spec)
        self.server.results.append(self.server.analyze(expand(spec) if spec else list(range(1, total + 1))))
        self.send_response(202)
        self.send_header("Operation-Location", f"{self.server.url}/op/{len(self.server.results) - 1}")
        self.end_headers()

    def do_GET(self):
        result = self.server.results[int(self.path.rsplit("/", 1)[1])]
        body = json.dumps({"status": "running"} if self.server.busy else result).encode()
        self.send_response(200)
        self.end_headers()
        self.wfile.write(body)


@unittest.skipUnless(HAVE_POPPLER, "poppler tools not installed")
class AzureCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="dococr-azure-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.inp, self.out, self.work = (os.path.join(self.tmp, d) for d in ("in", "out", "work"))
        self.azure = FakeAzure()
        self.addCleanup(self.azure.server_close)
        self.addCleanup(self.azure.shutdown)

    def pdf(self, name, pages):
        make_pdf(os.path.join(self.inp, name), pages)

    def command(self):
        return [BASH, PIPELINE, self.inp, self.out, self.work, "--backend", "azure"]

    def env(self, approved=None, key="test-key"):
        env = {k: v for k, v in os.environ.items()
               if not k.startswith(("AZURE_DOCINTEL", "OCR_"))}
        if key:
            env.update(AZURE_DOCINTEL_ENDPOINT=self.azure.url, AZURE_DOCINTEL_KEY=key)
        if approved is not None:
            env["OCR_AZURE_MAX_PAGES"] = str(approved)
        return env

    def run_azure(self, approved=None, key="test-key"):
        return subprocess.run(self.command(), capture_output=True, text=True, timeout=60,
                              env=self.env(approved, key))

    def path(self, *parts):
        return os.path.join(self.work, *parts)

    def read(self, *parts):
        with open(self.path(*parts), encoding="utf-8") as f:
            return json.load(f)

    def text(self, stem="doc"):
        with open(os.path.join(self.out, stem + ".txt"), encoding="utf-8") as f:
            return f.read()


class ApprovalTests(AzureCase):
    def test_nothing_is_submitted_without_an_approved_page_count(self):
        self.pdf("doc.pdf", [PROSE, SCAN, SCAN])
        r = self.run_azure()
        self.assertEqual(r.returncode, 4, r.stdout + r.stderr)
        self.assertEqual(self.azure.submissions, [])
        self.assertIn("2 pages", r.stdout)
        self.assertIn("$0.02", r.stdout)
        self.assertIn("OCR_AZURE_MAX_PAGES=2", r.stdout)

    def test_batch_over_the_approved_count_submits_nothing_at_all(self):
        self.pdf("a.pdf", [SCAN])
        self.pdf("b.pdf", [SCAN, SCAN])
        r = self.run_azure(approved=2)
        self.assertEqual(r.returncode, 4, r.stdout + r.stderr)
        self.assertEqual(self.azure.submissions, [])

    def test_a_bad_approval_value_is_refused(self):
        self.pdf("doc.pdf", [SCAN])
        r = self.run_azure(approved="lots")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("must be a page count", r.stderr)
        self.assertEqual(self.azure.submissions, [])

    def test_missing_key_stops_before_any_submission(self):
        self.pdf("doc.pdf", [SCAN])
        r = self.run_azure(approved=1, key=None)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("AZURE_DOCINTEL", r.stderr)

    def test_document_with_a_good_text_layer_needs_no_key_or_approval(self):
        self.pdf("doc.pdf", [PROSE, PROSE])
        r = self.run_azure(key=None)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("[OCR] done doc", r.stdout)
        self.assertEqual(self.azure.submissions, [])
        self.assertIn("nearby river", self.text())


class ReadingTests(AzureCase):
    def test_azure_reads_only_the_pages_without_a_text_layer(self):
        self.pdf("doc.pdf", [PROSE, SCAN, PROSE])
        r = self.run_azure(approved=1)
        self.assertIn("[OCR] done doc", r.stdout, r.stderr)
        self.assertEqual(self.azure.submissions, ["2"])
        engines = [(p["page"], p["engine"]) for p in self.read("canonical", "doc.json")["pages"]]
        self.assertEqual(engines, [(1, "textlayer"), (2, "azure"), (3, "textlayer")])
        self.assertRegex(self.text(), r"(?s)=== PAGE 1 ===.*river.*=== PAGE 2 ===\nazure page 2\n=== PAGE 3 ===")

    def test_evidence_names_each_lines_real_source(self):
        self.pdf("doc.pdf", [PROSE, SCAN])
        self.run_azure(approved=1)
        canonical = self.read("canonical", "doc.json")
        one, two = (p["lines"][0] for p in canonical["pages"])
        self.assertEqual(canonical["backend"], "azure")
        self.assertEqual((one["backend"], one["confidence"], one["confidence_source"]), ("textlayer", None, None))
        self.assertEqual((two["backend"], two["confidence"], two["confidence_source"]), ("azure", 0.9, "azure"))
        self.assertEqual(two["agreement"]["m"], 0)

    def test_text_layer_table_page_gets_azure_cells_but_keeps_its_own_text(self):
        self.pdf("doc.pdf", [PROSE, TABLE])
        r = self.run_azure(approved=1)
        self.assertEqual(self.azure.submissions, ["2"], r.stdout + r.stderr)
        page = self.read("canonical", "doc.json")["pages"][1]
        self.assertEqual(page["engine"], "textlayer")
        self.assertIn("Benzene", self.text())
        self.assertNotIn("azure page", self.text())
        line = next(l for l in page["lines"] if "Benzene" in l["text"])
        self.assertEqual(line["agreement"]["m"], 1)
        self.assertIsNotNone(line["cell"])

    def test_readable_tables_are_written_beside_the_text(self):
        self.pdf("doc.pdf", [SCAN])
        self.run_azure(approved=1)
        self.assertTrue(os.path.getsize(os.path.join(self.out, "doc.azure.txt")))


class RerunTests(AzureCase):
    def test_finished_document_is_skipped(self):
        self.pdf("doc.pdf", [SCAN])
        self.run_azure(approved=1)
        r = self.run_azure()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("[OCR] skip doc", r.stdout)
        self.assertEqual(len(self.azure.submissions), 1)

    def test_paid_result_is_reused_without_new_approval(self):
        self.pdf("doc.pdf", [SCAN])
        self.run_azure(approved=1)
        os.remove(os.path.join(self.out, "doc.txt"))
        r = self.run_azure()
        self.assertIn("[OCR] done doc", r.stdout, r.stderr)
        self.assertEqual(len(self.azure.submissions), 1)

    def test_run_stopped_after_submission_resumes_without_paying_again(self):
        self.pdf("doc.pdf", [SCAN])
        self.azure.busy = True
        p = subprocess.Popen(self.command(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             env=self.env(approved=1))
        operation = self.path("azure", "doc.layout.json.operation")
        end = time.time() + 20
        while time.time() < end and not (os.path.exists(operation) and os.path.getsize(operation)):
            time.sleep(0.1)
        p.send_signal(signal.SIGTERM)
        self.assertEqual(p.wait(timeout=20), 143)
        self.assertFalse(os.path.exists(self.path(".lock")))
        self.assertEqual(subprocess.run(["pgrep", "-f", self.work], capture_output=True).stdout, b"")
        self.azure.busy = False
        r = self.run_azure()
        self.assertIn("[OCR] done doc", r.stdout, r.stderr)
        self.assertEqual(len(self.azure.submissions), 1)

    def test_paid_result_is_not_applied_to_a_changed_pdf(self):
        self.pdf("doc.pdf", [SCAN])
        self.run_azure(approved=1)
        os.remove(os.path.join(self.out, "doc.txt"))
        self.pdf("doc.pdf", [SCAN, SCAN])
        r = self.run_azure(approved=5)
        self.assertIn("[OCR] FAIL doc", r.stdout)
        self.assertEqual(len(self.azure.submissions), 1)
        self.assertFalse(os.path.exists(os.path.join(self.out, "doc.txt")))


class RefusalTests(AzureCase):
    def test_pages_azure_did_not_return_fail_that_file_only(self):
        self.azure.read_only_first = 2
        self.pdf("long.pdf", [SCAN, SCAN, SCAN])
        self.pdf("short.pdf", [SCAN])
        r = self.run_azure(approved=4)
        self.assertRegex(r.stdout, r"\[OCR\] FAIL long: .*2 of 3")
        self.assertIn("[OCR] done short", r.stdout)
        self.assertFalse(os.path.exists(os.path.join(self.out, "long.txt")))
        self.assertFalse(os.path.exists(self.path("results", "long", "results.json")))

    def test_another_engines_results_are_never_replaced(self):
        for where in (("results", "doc"), ("results", "surya", "doc")):
            with self.subTest(where=where):
                shutil.rmtree(self.work, ignore_errors=True)
                self.pdf("doc.pdf", [SCAN])
                os.makedirs(self.path(*where))
                before = {"doc": [{"page": 1, "text_lines": []}]}
                with open(self.path(*where, "results.json"), "w") as f:
                    json.dump(before, f)
                r = self.run_azure(approved=1)
                self.assertIn("[OCR] FAIL doc", r.stdout)
                self.assertEqual(self.azure.submissions, [])
                self.assertEqual(self.read(*where, "results.json"), before)

    def test_second_pdf_with_the_same_name_is_refused(self):
        self.pdf(os.path.join("a", "doc.pdf"), [PROSE])
        self.pdf(os.path.join("b", "doc.pdf"), [SCAN])
        r = self.run_azure(approved=5)
        self.assertIn("[OCR] done doc", r.stdout)
        self.assertIn("[OCR] FAIL doc", r.stdout)
        self.assertEqual(self.azure.submissions, [])


@unittest.skipUnless(HAVE_POPPLER, "poppler tools not installed")
class StripScanTests(unittest.TestCase):
    def coverage(self, ops, **kw):
        spec = importlib.util.spec_from_file_location("tiered", os.path.join(SKILL, "tiered.py"))
        tiered = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tiered)
        objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
                b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
                b"/Resources << /XObject << /I 5 0 R >> >> >>",
                stream(ops),
                stream(b"\xff" * 612 * 300, b"/Type /XObject /Subtype /Image /Width 612 /Height 300 "
                                             b"/ColorSpace /DeviceGray /BitsPerComponent 8 ")]
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "strips.pdf")
            with open(path, "wb") as f:
                f.write(pdf_bytes(objs))
            return tiered.image_coverage(path, 1, **kw)[1]

    def test_full_width_strips_add_up_to_a_scanned_page(self):
        strips = b"q 612 0 0 300 0 0 cm /I Do Q q 612 0 0 300 0 400 cm /I Do Q"
        self.assertLess(self.coverage(strips), 0.5)
        self.assertGreater(self.coverage(strips, strips=True), 0.5)

    def test_photos_side_by_side_do_not_make_a_scanned_page(self):
        photos = b"q 290 0 0 500 10 100 cm /I Do Q q 290 0 0 500 312 100 cm /I Do Q"
        self.assertLess(self.coverage(photos, strips=True), 0.5)


if __name__ == "__main__":
    unittest.main()
