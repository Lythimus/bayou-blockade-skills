#!/usr/bin/env python3
"""OCR_BACKEND=azure: a document's own text layer where it is good, Azure Document Intelligence for
the rest. lib/backend-azure.sh holds the WORK lock and runs this. Needs no OCR model on the machine.

Every page is planned before anything is sent, which costs nothing. A page goes to Azure when
  - it has no text layer that page-quality.py accepts as born-digital. A text layer over a scanned
    page is some scanner's OCR of unknown quality, so those pages go too; or
  - its text layer is good but the page looks like a table. The text layer keeps the lines there and
    Azure adds the cells, plus a second reading. They are sent now because merge-canonical.py takes
    one Azure result per document, so they could not be added afterwards.

Azure bills on submission, so nothing is submitted until OCR_AZURE_MAX_PAGES, the page count the
user approved, covers the whole batch. Pages already paid for are never sent or counted again.

Files, all under $WORK/azure/: <stem>.plan.json (which page goes where, and the PDF's hash),
<stem>.textlayer.json, <stem>.layout.json (Azure's raw result).

Usage: azure-backend.py <IN_DIR_OR_PDF> <OUT_TXT> <WORK>
Exit: 0 batch ran (per-file failures print FAIL), 1 setup problem, 4 approval needed.
"""
import concurrent.futures as cf
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _load(name, filename):
    spec = importlib.util.spec_from_file_location(name, HERE / filename)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


tiered = _load("tiered", "tiered.py")
a2r = _load("azure_to_results", "azure-to-results.py")

PLAN_VERSION = 1
DOLLARS_PER_PAGE = 0.01
# Azure's limits on one prebuilt-layout request.
MAX_REQUEST_PAGES = 2000
MAX_REQUEST_BYTES = 500 * 1024 * 1024
POPPLER = ("pdfinfo", "pdftotext", "pdftoppm", "pdfimages")
OWN_ENGINES = {"azure", "textlayer"}


class DocError(Exception):
    """A problem with one document; the batch goes on."""


def say(line):
    print(line, flush=True)


def pages_text(n):
    return f"{n} page" if n == 1 else f"{n} pages"


def file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class Doc:
    def __init__(self, pdf, out_txt, work):
        self.pdf, self.work = pdf, Path(work)
        self.stem = tiered.stem_of(pdf)
        self.out = Path(out_txt)
        self.txt = self.out / f"{self.stem}.txt"
        self.results = self.work / "results" / self.stem / "results.json"
        self.canonical = self.work / "canonical" / f"{self.stem}.json"
        azure = self.work / "azure"
        self.plan_path = azure / f"{self.stem}.plan.json"
        self.textlayer = azure / f"{self.stem}.textlayer.json"
        self.layout = azure / f"{self.stem}.layout.json"
        self.operation = azure / f"{self.stem}.layout.json.operation"

    def finished(self):
        try:
            return self.txt.stat().st_size > 0 and bool(tiered.read_json(self.canonical).get("backend"))
        except (OSError, ValueError):
            return False

    def paid(self):
        return self.layout.exists() or self.operation.exists()

    def refuse_other_engines_results(self):
        nested = self.work / "results" / "surya" / self.stem / "results.json"
        for path in (nested, self.results):
            if not path.exists():
                continue
            try:
                engines = set(tiered.engine_counts(path))
            except (OSError, ValueError, AttributeError):
                engines = {"unknown"}
            if not engines <= OWN_ENGINES:
                raise DocError("another engine already read it. Add Azure as a second reader instead "
                               "(SKILL.md, --azure), or use a different WORK_DIR")

    # --- plan -------------------------------------------------------------------------------------

    def make_plan(self):
        """{azure: [page], scan: [page], tables: [page], n_pages, sha256}; also writes the text
        layer's page blocks."""
        sha = file_sha256(self.pdf)
        try:
            old = tiered.read_json(self.plan_path)
        except (OSError, ValueError):
            old = None
        if old and old.get("sha256") != sha and self.paid():
            raise DocError("the PDF changed after Azure read it. Use a different WORK_DIR to read the new one")
        if old and old.get("sha256") == sha and old.get("v") == PLAN_VERSION and self.textlayer.exists():
            return old

        n = tiered.pdf_pages(self.pdf)
        if n <= 0:
            raise DocError("pdfinfo could not read the page count")
        layer = tiered.text_layer(self.pdf)
        if len(layer) != n:
            layer = []
        areas = tiered.image_coverage(self.pdf, n, strips=True)

        def usable(page):
            if not layer or areas.get(page, 0.0) >= tiered.pq.FULL_PAGE_IMAGE_AREA:
                return False
            return tiered.check_text_layer(self.pdf, page, layer[page - 1], os.path.join(tmp, str(page)))[0]

        with tempfile.TemporaryDirectory() as tmp:
            with cf.ThreadPoolExecutor(max_workers=min(8, os.cpu_count() or 2)) as ex:
                good = [p for p, ok in zip(range(1, n + 1), ex.map(usable, range(1, n + 1))) if ok]

        tiered.write_json(self.textlayer, {self.stem: [layer[p - 1][0] for p in good]})
        tables = tiered.dtables.detect(self.textlayer, self.stem, False, 0.5)["tabular_pages"]
        scan = sorted(set(range(1, n + 1)) - set(good))
        plan = {"v": PLAN_VERSION, "pdf": os.path.abspath(self.pdf), "sha256": sha, "n_pages": n,
                "scan": scan, "tables": tables, "azure": sorted(scan + tables)}
        tiered.write_json(self.plan_path, plan)
        return plan

    def prepare(self):
        self.refuse_other_engines_results()
        self.plan = self.make_plan()
        send = self.plan["azure"]
        if send and not self.paid():
            if len(send) > MAX_REQUEST_PAGES or os.path.getsize(self.pdf) > MAX_REQUEST_BYTES:
                raise DocError(f"{pages_text(len(send))} to read, over Azure's limit of {MAX_REQUEST_PAGES} "
                               "pages or 500 MB a request. Split the PDF")
        say(f"[OCR] azure plan {self.stem}: {pages_text(self.plan['n_pages'])}, {len(send)} for Azure "
            f"({len(self.plan['scan'])} without a usable text layer, {len(self.plan['tables'])} with tables)"
            + (" -- already submitted" if send and self.paid() else ""))

    def unpaid_pages(self):
        return 0 if self.paid() else len(self.plan["azure"])

    # --- read -------------------------------------------------------------------------------------

    def step(self, name, script, *args):
        log = self.work / "logs" / f"{self.stem}.{name}.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        with open(log, "w", encoding="utf-8") as f:
            rc = subprocess.run([sys.executable, str(HERE / script), *map(str, args)],
                                stdout=f, stderr=subprocess.STDOUT).returncode
        if rc:
            raise DocError(f"{name} failed, see {log}")

    def azure_pages(self):
        send = self.plan["azure"]
        if not send:
            return {}
        if not self.layout.exists():
            spec = [] if len(send) == self.plan["n_pages"] else ["--pages", tiered.to_spec(send)]
            self.step("azure-layout", "azure-layout.py", self.pdf, self.layout, *spec)
        try:
            read = {b["page"]: b for b in a2r.blocks(tiered.read_json(self.layout))}
        except (KeyError, ValueError) as e:
            raise DocError(f"unexpected Azure result in {self.layout}: {e}")
        missing = [p for p in send if p not in read]
        if missing:
            raise DocError(
                f"Azure's result has {len(send) - len(missing)} of {len(send)} pages needed (missing "
                f"{tiered.to_spec(missing)}). A free-tier (F0) resource reads only the first two pages of "
                f"a PDF. Not submitted again; to pay for a new reading, use a different WORK_DIR")
        return read

    def process(self):
        read = self.azure_pages()
        layer = {b["page"]: b for b in tiered.read_json(self.textlayer)[self.stem]}
        blocks = [layer.get(p) or read[p] for p in range(1, self.plan["n_pages"] + 1)]
        tiered.write_json(self.results, {self.stem: blocks})
        azure_args = ["--azure", self.layout] if read else []
        self.step("merge", "merge-canonical.py", self.results, self.canonical, "--stem", self.stem,
                  "--backend", "azure", *azure_args)
        if read:
            self.step("azure-to-text", "azure-to-text.py", self.layout, self.out / f"{self.stem}.azure.txt")
        self.step("render-txt", "render-txt.py", self.results, self.txt, self.canonical)

    def detect(self):
        # The table detector's own line recommends sending pages to Azure, which is already done; its
        # JSON is still needed, because the map detector reads it to tell tables from maps.
        for script, out in (("detect-table-pages.py", subprocess.DEVNULL), ("detect-map-pages.py", None)):
            subprocess.run([sys.executable, str(HERE / script), str(self.work), "--stem", self.stem], stdout=out)


def approved_pages():
    raw = os.environ.get("OCR_AZURE_MAX_PAGES", "").strip()
    if raw and not raw.isdigit():
        raise SystemExit(f"[OCR] FAIL setup: OCR_AZURE_MAX_PAGES must be a page count, got {raw!r}")
    return int(raw or 0)


def main(argv):
    if len(argv) != 3:
        print("Usage: azure-backend.py <IN_DIR_OR_PDF> <OUT_TXT> <WORK>", file=sys.stderr)
        return 1
    source, out_txt, work = argv
    approved = approved_pages()
    absent = [t for t in POPPLER if not shutil.which(t)]
    if absent:
        # Without these every page would look scanned and be billed.
        print(f"[OCR] FAIL setup: {', '.join(absent)} not found. Install poppler", file=sys.stderr)
        return 1
    pdfs = tiered.list_pdfs(source)
    if not pdfs:
        say(f"[OCR] no PDFs found under {source}")
        return 0

    docs, seen = [], set()
    for i, pdf in enumerate(pdfs, 1):
        doc = Doc(pdf, out_txt, work)
        if doc.stem in seen:
            say(f"[OCR] FAIL {doc.stem}: a second PDF has the same name, {pdf}. Rename it")
            continue
        seen.add(doc.stem)
        if doc.finished():
            say(f"[OCR] skip {doc.stem}")
            continue
        try:
            doc.prepare()
        except DocError as e:
            say(f"[OCR] FAIL {doc.stem}: {e}")
            continue
        docs.append((i, doc))

    unpaid = sum(doc.unpaid_pages() for _, doc in docs)
    if unpaid > approved:
        say(f"[OCR] azure needs approval: {pages_text(unpaid)}, about ${unpaid * DOLLARS_PER_PAGE:.2f}. "
            f"Nothing was submitted. Once the user agrees, re-run with OCR_AZURE_MAX_PAGES={unpaid}")
        return 4
    if any(doc.plan["azure"] and not doc.layout.exists() for _, doc in docs) and not (
            os.environ.get("AZURE_DOCINTEL_ENDPOINT") and os.environ.get("AZURE_DOCINTEL_KEY")):
        print("[OCR] FAIL setup: AZURE_DOCINTEL_ENDPOINT and AZURE_DOCINTEL_KEY are not both set. "
              "See bayou-credentials.example.md", file=sys.stderr)
        return 1

    for i, doc in docs:
        try:
            doc.process()
        except DocError as e:
            say(f"[OCR] FAIL {doc.stem}: {e}")
            continue
        scan = len(doc.plan["scan"])
        say(f"[OCR] done {doc.stem} ({i}/{len(pdfs)}) -- {pages_text(scan)} read by Azure alone (single "
            f"reader), {doc.plan['n_pages'] - scan} from the PDF's text layer")
        doc.detect()
    say(f"[OCR] ALL DONE ({len(pdfs)} files) -> {out_txt}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
