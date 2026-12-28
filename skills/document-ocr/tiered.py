#!/usr/bin/env python3
"""Stage 1 of the tiered backend, and the page bookkeeping for stage 2.

The tiered backend reads every page as cheaply as it can be read well, and sends only the rest to
Surya and MinerU. lib/backend-tiered.sh drives it; this file does the parts that need no model.

  scan <IN> --work WORK [--jobs N]
      Stage 1 for every PDF under IN (a file or a folder). Per page: the PDF's own text layer if
      page-quality.py accepts it, otherwise tesseract on a 300 dpi render, then the quality gate,
      then the table and figure detectors. Writes
        $WORK/tiered/results/<stem>/results.json   stage-1 page blocks (Surya's format + "engine")
        $WORK/triage/<stem>.json                   per-page verdicts, detector hits, the stage-2 plan
        $WORK/triage/<stem>.sample.txt             the first pages' text, for judging importance
      and prints one line per document:
        [triage] <stem>: N pp -- T textlayer, K tesseract ok, B below gate[, R redacted, Z blank]
                 -- tables <spec>, figures <spec> -> surya S pp, mineru M pp
      Per-page results are cached under $WORK/tiered/pages/<stem>/, so a stopped scan resumes.
  plan <WORK> <STEM>          KEY=VALUE lines: the pages Surya and MinerU read in stage 2.
  extract <PDF> <SPEC> <DIR> <STEM>
                              Copy pages SPEC of PDF into DIR/<STEM>@<hash>.pdf (prints its path)
                              with DIR/<STEM>@<hash>.pages.json listing the original page numbers.
  splice <WORK> <STEM> [--surya RESULTS [--pages PAGES_JSON]]
                              Stage-1 blocks with Surya's blocks put in place for the pages it read
                              (all of them when there is no page map), written to
                              $WORK/results/<STEM>/results.json.
  remap-mineru <MIDDLE_JSON> <PAGES_JSON> <OUT>
                              Renumber an extract's MinerU output to the original page numbers.
  counts <RESULTS>            "textlayer T, tesseract K, surya S" for a results.json.
  is-surya <RESULTS>          Exit 0 if Surya read every page of a results.json, 1 if not.

Stage 1 never writes $WORK/results/, which holds only what the other backends and stage 2 write.

Tool flags used here, checked against the installed tools on 2026-11-25 (tesseract 5.5.2,
poppler 26.07, qpdf 12.3): `tesseract <img> <base> --psm 3 tsv`, `--psm 0` (orientation),
`--psm 1` (layout with orientation); `pdftoppm -r N -gray -f P -l P -singlefile`;
`pdftotext -bbox-layout`; `pdfimages -list`; `pdfinfo -f 1 -l N`;
`qpdf --empty --pages <pdf> <spec> -- <out>` (pdfseparate + pdfunite when qpdf is missing).
"""
import argparse
import concurrent.futures as cf
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _load(name, filename):
    spec = importlib.util.spec_from_file_location(name, HERE / filename)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


t2r = _load("tesseract_to_results", "tesseract-to-results.py")
tlr = _load("textlayer_to_results", "textlayer-to-results.py")
pq = _load("page_quality", "page-quality.py")
dtables = _load("detect_table_pages", "detect-table-pages.py")
dmaps = _load("detect_map_pages", "detect-map-pages.py")

OCR_DPI = 300
CHECK_DPI = 75  # enough to tell whether a born-digital page's ink lies under its text layer
# For table detection only: tesseract reads a table row as one line, which hides the columns the
# detector looks for. Splitting lines at gaps wider than this many word heights restored them
# (detector recall on tesseract pages 0.33 -> 0.82 against Surya's table pages, precision 0.87).
SPLIT_GAP = 1.2
# An embedded image covering this much of a born-digital page is a figure worth MinerU's look.
LARGE_IMAGE_AREA = 0.15
# An image at least this share of the page's width or height runs edge to edge.
SPANS_PAGE = 0.9
# psm 0 reports orientation with a confidence; below this it is guessing.
MIN_OSD_CONF = 1.5
SAMPLE_PAGES = 3
SAMPLE_CHARS = 4000
CACHE_VERSION = 1
TOOL_TIMEOUT = 300

ROTATE_RE = re.compile(r"Rotate:\s*(\d+)")
OSD_CONF_RE = re.compile(r"Orientation confidence:\s*([\d.]+)")


# --- small helpers ------------------------------------------------------------------------------

def stem_of(pdf):
    name = os.path.basename(pdf)
    return re.sub(r"\.[Pp][Dd][Ff]$", "", name)


def list_pdfs(path):
    if os.path.isfile(path):
        return [path]
    out = []
    for root, _dirs, files in os.walk(path):
        for f in files:
            if f.lower().endswith(".pdf"):
                out.append(os.path.join(root, f))
    return sorted(out)


def parse_spec(spec):
    pages = set()
    for part in (spec or "").split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            pages.update(range(int(a), int(b) + 1))
        else:
            pages.add(int(part))
    return sorted(pages)


to_spec = dtables.to_spec


def run(cmd, **kw):
    kw.setdefault("capture_output", True)
    kw.setdefault("timeout", TOOL_TIMEOUT)
    try:
        return subprocess.run(cmd, **kw)
    except (subprocess.TimeoutExpired, OSError) as e:
        return subprocess.CompletedProcess(cmd, 124, b"", str(e).encode())


def write_json(path, data, indent=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=indent), encoding="utf-8")
    os.replace(tmp, path)


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


# --- PDF facts ----------------------------------------------------------------------------------

def pdf_pages(pdf):
    r = run(["pdfinfo", pdf], text=True)
    m = re.search(r"^Pages:\s+(\d+)", r.stdout or "", re.M)
    return int(m.group(1)) if m else 0


def image_coverage(pdf, n, strips=False):
    """{page: largest share of the page covered by one embedded image}. With strips, images that
    span the page's width or height count together, since some scans are stored as a stack of them.
    Photos beside each other on a text page don't span it and stay separate."""
    info = run(["pdfinfo", "-f", "1", "-l", str(max(n, 1)), pdf], text=True).stdout or ""
    sizes = {int(m.group(1)): (float(m.group(2)), float(m.group(3)))
             for m in re.finditer(r"Page\s+(\d+) size:\s+([\d.]+) x ([\d.]+)", info)}
    listing = (run(["pdfimages", "-list", pdf], text=True).stdout or "").splitlines()[2:]
    best, stacked = defaultdict(float), defaultdict(float)
    for line in listing:
        c = line.split()
        try:
            pg, w, h, xp, yp = int(c[0]), int(c[3]), int(c[4]), float(c[12]), float(c[13])
        except (ValueError, IndexError):
            continue
        if pg not in sizes or xp <= 0 or yp <= 0:
            continue
        # A soft mask covers the same area as the image it belongs to.
        if strips and c[2] == "smask":
            continue
        pw, ph = sizes[pg]
        iw, ih = w / xp * 72, h / yp * 72
        area = iw * ih / (pw * ph)
        best[pg] = max(best[pg], area)
        if strips and (iw >= SPANS_PAGE * pw or ih >= SPANS_PAGE * ph):
            stacked[pg] += area
            best[pg] = max(best[pg], stacked[pg])
    return best


def text_layer(pdf):
    """[(block, words, word_boxes_pt, (w_pt, h_pt))] per page, or [] when pdftotext fails."""
    r = run(["pdftotext", "-bbox-layout", pdf, "-"], text=True, errors="replace")
    if r.returncode != 0:
        return []
    out = []
    for i, (w, h, lines) in enumerate(tlr.parse(r.stdout or ""), 1):
        words = [wd for line in lines for wd in line]
        out.append((tlr.page_block(w, h, lines, i), [wd[4] for wd in words],
                    [wd[:4] for wd in words], (w, h)))
    return out


def render(pdf, page, dpi, base):
    run(["pdftoppm", "-r", str(dpi), "-gray", "-f", str(page), "-l", str(page), "-singlefile",
         pdf, base])
    pgm = base + ".pgm"
    return pgm if os.path.exists(pgm) else None


def _tess_env():
    # One thread per tesseract; the scan runs pages in parallel instead, which is faster.
    return dict(os.environ, OMP_THREAD_LIMIT="1")


def tesseract_tsv(pgm, base, psm):
    run(["tesseract", pgm, base, "--psm", str(psm), "tsv"], env=_tess_env())
    tsv = base + ".tsv"
    if not os.path.exists(tsv):
        return None
    with open(tsv, encoding="utf-8", errors="replace") as f:
        return f.read()


def orientation(pgm):
    r = run(["tesseract", pgm, "stdout", "--psm", "0"], env=_tess_env(), text=True)
    out = (r.stdout or "") + (r.stderr or "")
    rot, conf = ROTATE_RE.search(out), OSD_CONF_RE.search(out)
    if not rot or not conf:
        return 0, 0.0
    return int(rot.group(1)), float(conf.group(1))


def _support(words):
    """Confidence mass of the words a reading got right enough to trust."""
    return sum(w["conf"] for w in words if w["conf"] >= pq.LOW_WORD_CONF)


def check_text_layer(pdf, page, tl, base):
    """(usable, why, text metrics, ink metrics) for the text layer of a page with no full-page image.
    tl is the page's text_layer() entry; base is a path prefix for the temporary render."""
    _block, words, boxes, _size = tl
    metrics = pq.text_metrics(words)
    if not words:
        return (*pq.textlayer_usable(metrics, False), metrics, None)
    pgm = render(pdf, page, CHECK_DPI, base + ".check")
    ink = None
    if pgm:
        s = CHECK_DPI / tlr.PT_PER_INCH
        ink = pq.ink_metrics(pgm, [(b[0] * s, b[1] * s, b[2] * s, b[3] * s) for b in boxes], subsample=1)
        os.remove(pgm)
    return (*pq.textlayer_usable(metrics, False, ink=ink), metrics, ink)


# --- one page -----------------------------------------------------------------------------------

def scan_page(pdf, page, tl, image_area, cache_dir):
    """Stage-1 record for one page: its block, engine, gate verdict and the metrics behind it."""
    base = os.path.join(cache_dir, "p%05d" % page)
    rec_path = base + ".json"
    if os.path.exists(rec_path):
        try:
            rec = read_json(rec_path)
            if rec.get("v") == CACHE_VERSION:
                return rec
        except (OSError, ValueError):
            pass

    full_page_image = image_area >= pq.FULL_PAGE_IMAGE_AREA
    rec = {"v": CACHE_VERSION, "page": page, "image_area": round(image_area, 3),
           "full_page_image": full_page_image}
    tl_block, tl_words, _boxes, tl_size = tl if tl else (None, [], [], None)
    tl_m = pq.text_metrics(tl_words) if tl else None

    # Born-digital page: the text layer is the text, as long as it accounts for the page's ink.
    if tl and not full_page_image and tl_words:
        ok, why, tl_m, ink = check_text_layer(pdf, page, tl, base)
        rec["textlayer"] = {"metrics": tl_m, "ink": ink, "usable": ok, "why": why}
        if ok:
            rec.update(engine="textlayer", status="ok", reasons=[], metrics=tl_m, ink=ink,
                       block=dict(tl_block, gate={"status": "ok", "reasons": []}))
            write_json(rec_path, rec)
            return rec

    pgm = render(pdf, page, OCR_DPI, base)
    if not pgm:
        block = {"text_lines": [], "languages": ["en"],
                 "image_bbox": [0.0, 0.0, 816.0, 1056.0], "page": page, "engine": "tesseract"}
        if tl_size:
            block["image_bbox"] = tl_block["image_bbox"]
        reasons = ["page did not render"]
        block["gate"] = {"status": "below", "reasons": reasons}
        rec.update(engine="tesseract", status="below", reasons=reasons, metrics=None, ink=None,
                   block=block)
        write_json(rec_path, rec)
        return rec

    try:
        tsv = tesseract_tsv(pgm, base, 3) or ""
        block, words = t2r.page_block(tsv, page, OCR_DPI)
        boxes = [(w["left"], w["top"], w["left"] + w["width"], w["top"] + w["height"]) for w in words]
        ink = pq.ink_metrics(pgm, boxes)
        m = pq.text_metrics([w["text"] for w in words], [w["conf"] for w in words])
        status, reasons = pq.verdict(m, ink)

        # A sideways or upside-down sheet reads as noise at psm 3; psm 1 detects the orientation
        # and keeps word boxes in the page's own frame.
        if status == "below":
            rot, conf = orientation(pgm)
            rec["osd"] = {"rotate": rot, "conf": conf}
            if rot in (90, 180, 270) and conf >= MIN_OSD_CONF:
                tsv1 = tesseract_tsv(pgm, base + ".psm1", 1) or ""
                block1, words1 = t2r.page_block(tsv1, page, OCR_DPI)
                if _support(words1) > _support(words):
                    boxes1 = [(w["left"], w["top"], w["left"] + w["width"], w["top"] + w["height"])
                              for w in words1]
                    ink = pq.ink_metrics(pgm, boxes1)
                    m = pq.text_metrics([w["text"] for w in words1], [w["conf"] for w in words1])
                    status, reasons = pq.verdict(m, ink)
                    block, words, tsv = block1, words1, tsv1
                    rec["osd"]["used_psm1"] = True
                    shutil.move(base + ".psm1.tsv", base + ".tsv")
                for leftover in (base + ".psm1.tsv",):
                    if os.path.exists(leftover):
                        os.remove(leftover)
    finally:
        if os.path.exists(pgm):
            os.remove(pgm)

    rec.update(engine="tesseract", status=status, reasons=reasons, metrics=m, ink=ink)

    # A scanner's own OCR layer over a full-page image: kept only where tesseract found the page
    # readable and the layer reads as much, as well.
    if tl and full_page_image and tl_words and status == "ok":
        ok, why = pq.textlayer_usable(tl_m, True, tess=m)
        rec["textlayer"] = {"metrics": tl_m, "usable": ok, "why": why}
        if ok:
            rec["engine"] = "textlayer"
            block = tl_block
    elif tl and tl_words and "textlayer" not in rec:
        rec["textlayer"] = {"metrics": tl_m, "usable": False,
                            "why": "scanned page; tesseract read it below the gate"}

    block = dict(block, gate={"status": status, "reasons": reasons})
    rec["block"] = block
    write_json(rec_path, rec)
    return rec


def split_view(block, tsv_text):
    """The block with tesseract's lines cut at wide word gaps -- for the detectors only."""
    _, _, words = t2r.parse_tsv(tsv_text)
    segs, cur, key = [], [], None
    for w in words:
        k = (w["block"], w["par"], w["line"])
        if cur and (k != key or w["left"] - (cur[-1]["left"] + cur[-1]["width"])
                    > SPLIT_GAP * max(cur[-1]["height"], w["height"])):
            segs.append(cur)
            cur = []
        cur.append(w)
        key = k
    if cur:
        segs.append(cur)
    lines = []
    for sg in segs:
        lines += t2r.words_to_lines([dict(w, block=0, par=0, line=0) for w in sg],
                                    t2r.SURYA_DPI / OCR_DPI)
    return dict(block, text_lines=lines)


# --- scan ---------------------------------------------------------------------------------------

def _source_sig(pdf):
    st = os.stat(pdf)
    return {"size": st.st_size, "mtime": int(st.st_mtime)}


def plan_pages(per_page):
    skip = {p["page"] for p in per_page if p["status"] in ("redacted", "blank")}
    surya = {p["page"] for p in per_page if p["status"] == "below" or p.get("tabular")}
    mineru = {p["page"] for p in per_page if p.get("figure") or p.get("large_image")}
    return sorted(surya - skip), sorted(mineru - skip)


def scan_doc(pdf, work, jobs):
    stem = stem_of(pdf)
    work = Path(work)
    cache = work / "tiered" / "pages" / stem
    sig = _source_sig(pdf)
    sig_path = cache / "source.json"
    if cache.exists():
        try:
            if read_json(sig_path) != sig:
                shutil.rmtree(cache)
        except (OSError, ValueError):
            shutil.rmtree(cache)
    cache.mkdir(parents=True, exist_ok=True)
    write_json(sig_path, sig)

    n = pdf_pages(pdf)
    if n <= 0:
        print(f"[triage] {stem}: FAIL -- pdfinfo could not read the page count", flush=True)
        return None
    tl = text_layer(pdf)
    if len(tl) != n:
        tl = []
    areas = image_coverage(pdf, n)

    with cf.ThreadPoolExecutor(max_workers=jobs) as ex:
        futs = [ex.submit(scan_page, pdf, p, tl[p - 1] if tl else None, areas.get(p, 0.0), str(cache))
                for p in range(1, n + 1)]
        recs = [f.result() for f in futs]

    blocks = [r["block"] for r in recs]
    write_json(work / "tiered" / "results" / stem / "results.json", {stem: blocks})

    # Detectors on the split-line view of tesseract pages.
    view = []
    for r in recs:
        tsv_path = cache / ("p%05d.tsv" % r["page"])
        if r["engine"] == "tesseract" and tsv_path.exists():
            view.append(split_view(r["block"], tsv_path.read_text(encoding="utf-8", errors="replace")))
        else:
            view.append(r["block"])
    det = work / "tiered" / "detect"
    view_path = det / "results" / stem / "results.json"
    write_json(view_path, {stem: view})
    tables = dtables.detect(view_path, stem, False, 0.5)
    tables_path = det / "tables" / f"{stem}.json"
    write_json(tables_path, tables, indent=1)
    maps = dmaps.detect(view_path, stem, tables_path)
    write_json(det / "maps" / f"{stem}.json", maps, indent=1)
    tabular = set(tables["tabular_pages"])
    figures = {f["page"]: f["kind"] for f in maps["per_page"] if f["flagged"]}

    per_page = []
    for r in recs:
        p = r["page"]
        per_page.append({
            "page": p,
            "engine": r["engine"],
            "status": r["status"],
            "reasons": r["reasons"],
            "n_words": (r.get("metrics") or {}).get("n_words"),
            "mean_conf": (r.get("metrics") or {}).get("mean_conf"),
            "tabular": p in tabular,
            "figure": figures.get(p),
            "large_image": (not r["full_page_image"]) and r["image_area"] >= LARGE_IMAGE_AREA,
            "rotated": bool((r.get("osd") or {}).get("used_psm1")),
            "textlayer": (r.get("textlayer") or {}).get("why"),
        })
    surya, mineru = plan_pages(per_page)
    counts = defaultdict(int)
    for p in per_page:
        if p["engine"] == "textlayer":
            counts["textlayer"] += 1
        else:
            counts[p["status"]] += 1
    triage = {
        "stem": stem,
        "pdf": os.path.abspath(pdf),
        "n_pages": n,
        "counts": {"textlayer": counts["textlayer"], "tesseract_ok": counts["ok"],
                   "below": counts["below"], "redacted": counts["redacted"], "blank": counts["blank"]},
        "tables_spec": to_spec(tabular),
        "figures_spec": to_spec(figures),
        "surya_pages": to_spec(surya),
        "mineru_pages": to_spec(mineru),
        "pages": per_page,
    }
    write_json(work / "triage" / f"{stem}.json", triage, indent=1)

    sample, size = [f"{stem} ({n} pages)\n"], 0
    for b in blocks[:SAMPLE_PAGES]:
        text = "\n".join(l["text"] for l in b["text_lines"])
        sample.append(f"=== PAGE {b['page']} ({b.get('engine')}) ===\n{text}\n")
        size += len(text)
        if size >= SAMPLE_CHARS:
            break
    (work / "triage" / f"{stem}.sample.txt").write_text("".join(sample)[:SAMPLE_CHARS + 200],
                                                       encoding="utf-8")

    extra = "".join(f", {counts[k]} {k}" for k in ("redacted", "blank") if counts[k])
    print(f"[triage] {stem}: {n} pp -- {counts['textlayer']} textlayer, {counts['ok']} tesseract ok, "
          f"{counts['below']} below gate{extra} -- tables {triage['tables_spec'] or 'none'}, "
          f"figures {triage['figures_spec'] or 'none'} -> surya {len(surya)} pp, mineru {len(mineru)} pp",
          flush=True)
    return triage


def cmd_scan(args):
    pdfs = list_pdfs(args.input)
    if not pdfs:
        print(f"[triage] no PDFs found under {args.input}")
        return 0
    status = 0
    for pdf in pdfs:
        if scan_doc(pdf, args.work, args.jobs) is None:
            status = 1
    return status


# --- stage-2 bookkeeping ------------------------------------------------------------------------

def cmd_plan(args):
    t = read_json(Path(args.work) / "triage" / f"{args.stem}.json")
    surya = parse_spec(t["surya_pages"])
    mineru = parse_spec(t["mineru_pages"])
    print(f"n_pages={t['n_pages']}")
    print(f"surya_spec={t['surya_pages']}")
    print(f"surya_n={len(surya)}")
    print(f"surya_all={1 if len(surya) == t['n_pages'] else 0}")
    print(f"mineru_spec={t['mineru_pages']}")
    print(f"mineru_n={len(mineru)}")
    print(f"mineru_all={1 if len(mineru) == t['n_pages'] else 0}")
    return 0


def cmd_extract(args):
    pages = parse_spec(args.spec)
    if not pages:
        print("extract: empty page spec", file=sys.stderr)
        return 2
    spec = to_spec(pages)
    digest = hashlib.md5(spec.encode()).hexdigest()[:10]
    out_dir = Path(args.dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{args.stem}@{digest}.pdf"
    map_path = out_dir / f"{args.stem}@{digest}.pages.json"
    if out.exists() and map_path.exists() and read_json(map_path) == pages and pdf_pages(str(out)) == len(pages):
        print(out)
        return 0
    tmp = out.with_name(out.name + ".tmp.pdf")
    made = False
    if shutil.which("qpdf"):
        r = run(["qpdf", "--empty", "--pages", args.pdf, spec, "--", str(tmp)])
        # qpdf exits 3 when it succeeded with warnings (common on damaged scans).
        made = r.returncode in (0, 3) and tmp.exists()
    if not made:
        with tempfile.TemporaryDirectory(dir=out_dir) as td:
            parts = []
            for p in pages:
                part = os.path.join(td, "p%05d.pdf" % p)
                run(["pdfseparate", "-f", str(p), "-l", str(p), args.pdf, part])
                if not os.path.exists(part):
                    print(f"extract: pdfseparate failed on page {p}", file=sys.stderr)
                    return 1
                parts.append(part)
            if len(parts) == 1:
                shutil.copy(parts[0], tmp)
            else:
                run(["pdfunite", *parts, str(tmp)])
        made = tmp.exists()
    if not made or pdf_pages(str(tmp)) != len(pages):
        print(f"extract: could not copy pages {spec} of {args.pdf}", file=sys.stderr)
        tmp.unlink(missing_ok=True)
        return 1
    os.replace(tmp, out)
    write_json(map_path, pages)
    print(out)
    return 0


def _pages_of(results):
    data = read_json(results)
    return next(iter(data.values()), []) if isinstance(data, dict) else []


def cmd_splice(args):
    work = Path(args.work)
    stage1 = read_json(work / "tiered" / "results" / args.stem / "results.json")
    blocks = list(next(iter(stage1.values())))
    if args.surya:
        surya = _pages_of(args.surya)
        # Without a page map Surya read the original PDF, every page in order.
        mapping = read_json(args.pages) if args.pages else list(range(1, len(blocks) + 1))
        if len(surya) != len(mapping):
            print(f"splice: Surya returned {len(surya)} pages for {len(mapping)} requested", file=sys.stderr)
            return 1
        for orig, sb in zip(mapping, surya):
            if not 1 <= orig <= len(blocks):
                print(f"splice: page {orig} is outside the document", file=sys.stderr)
                return 1
            gate = blocks[orig - 1].get("gate")
            nb = dict(sb, page=orig, engine="surya")
            if gate:
                nb["gate"] = gate
            blocks[orig - 1] = nb
    write_json(work / "results" / args.stem / "results.json", {args.stem: blocks})
    return 0


def cmd_remap_mineru(args):
    data = read_json(args.middle)
    mapping = read_json(args.pages)
    for entry in data.get("pdf_info", []):
        k = int(entry.get("page_idx", 0))
        if 0 <= k < len(mapping):
            entry["page_idx"] = mapping[k] - 1
    write_json(args.out, data)
    return 0


def engine_counts(results):
    c = defaultdict(int)
    for b in _pages_of(results):
        c[b.get("engine") or "surya"] += 1
    return c


def cmd_counts(args):
    c = engine_counts(args.results)
    print(f"textlayer {c['textlayer']}, tesseract {c['tesseract']}, surya {c['surya']}")
    return 0


def cmd_is_surya(args):
    try:
        c = engine_counts(args.results)
    except (OSError, ValueError):
        return 1
    return 0 if c and set(c) == {"surya"} else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan")
    s.add_argument("input")
    s.add_argument("--work", required=True)
    s.add_argument("--jobs", type=int, default=int(os.environ.get("TIERED_JOBS", "0") or 0)
                   or min(8, os.cpu_count() or 2))
    s.set_defaults(fn=cmd_scan)
    s = sub.add_parser("plan")
    s.add_argument("work")
    s.add_argument("stem")
    s.set_defaults(fn=cmd_plan)
    s = sub.add_parser("extract")
    s.add_argument("pdf")
    s.add_argument("spec")
    s.add_argument("dir")
    s.add_argument("stem")
    s.set_defaults(fn=cmd_extract)
    s = sub.add_parser("splice")
    s.add_argument("work")
    s.add_argument("stem")
    s.add_argument("--surya")
    s.add_argument("--pages")
    s.set_defaults(fn=cmd_splice)
    s = sub.add_parser("remap-mineru")
    s.add_argument("middle")
    s.add_argument("pages")
    s.add_argument("out")
    s.set_defaults(fn=cmd_remap_mineru)
    s = sub.add_parser("counts")
    s.add_argument("results")
    s.set_defaults(fn=cmd_counts)
    s = sub.add_parser("is-surya")
    s.add_argument("results")
    s.set_defaults(fn=cmd_is_surya)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
