"""Flag the pages of an OCRed document that look like maps, drawings, graphs or photo sheets.

None of the readers in this stack extracts a map's content. Surya reads the labels as scattered
short fragments with no relation to each other, MinerU only crops a figure to an image file, and
Azure `prebuilt-layout` returns the page's text but ignores what a hatched polygon or a blue line
means. The numbers on such a page (acres per polygon, feet per segment, fill volumes in a title
block) therefore come out garbled: one "±2.9 Ac" label was read as "42.9". These pages need to be
rendered and read visually (see "Maps and figures" in SKILL.md), so this script finds them from
Surya's own geometry and text. No model call, so it is free, deterministic and runs on every tier.

Signals per page, from Surya's lines:
  * cue patterns in the page text: a legend, a scale ("1\" = 500'", "0 250 500 Feet"), a map
    credit ("Source: Esri", "Maxar", "(c) 2013 National Geographic"), "NOT a boundary survey",
    "Figure 7", "Map 10 of 47", "vicinity map", "aerial", "plan view", "cross section",
    "drawing no. 1 of 4", "sheet 3 of 7" and so on;
  * text coverage: the share of the page area under text lines. Prose pages are well above 0.25,
    maps and drawings are mostly below 0.15;
  * long lines: lines of 40+ characters. Prose has dozens, a map has a title and perhaps a note;
  * short-label fraction: lines of 14 characters or fewer, the typical map label.

A page is flagged when it has a strong cue plus a second cue or sparse text, or only weak cues
("Feet", "North", a map credit) but very sparse text, or no cue but very sparse text made only of
short labels. Pages with more than a handful of long lines are forms or prose and are never flagged. The kind is a guess to help triage:
  map      legend / scale / map credit / aerial / vicinity / topo / LiDAR cues
  drawing  engineering sheet: plan view, cross section, drawing or sheet number, title block
  graph    chart or graph cues, or a sparse page of mostly numeric labels that is not a table
  photo    photo-sheet cues ("Photo 3", "Site Photographs") with little text
  sparse   no cue, but nothing on the page except short labels

It is tuned to be recall-first: a flagged page costs a glance, a missed map costs a wrong number.
First pass, checked by eye on the six USACE FOIA 27-0042 files (535 pages of scanned permit
records): it finds the figure, plan-sheet, aerial and photo pages, but a soil map whose legend is
full of text (more than a handful of long lines) is missed, and a form that is mostly a map (a PJD
form with a scale and a credit) can still be flagged. Expect to tune the thresholds on other
document types. Pages that `detect-table-pages.py` marked strong only qualify here through a
strong cue plus a second cue.

Usage:
  detect-map-pages.py <WORK_DIR> [--stem STEM ...]

Writes $WORK/maps/<stem>.json and prints one line per stem:
  [maps] <stem>: <k>/<n> pages look like maps/drawings/graphs (<spec>) -> review: pages|none
"""

import argparse
import importlib.util
import json
import re
import sys
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "detect_table_pages", Path(__file__).with_name("detect-table-pages.py")
)
_tables = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_tables)
to_spec, find_results = _tables.to_spec, _tables.find_results

LONG_LINE = 40  # characters
SHORT_LINE = 14  # characters
SPARSE_COVER = 0.15  # share of page area under text
VERY_SPARSE_COVER = 0.08
MAX_LONG_FOR_CUE = 6  # a cued page with more long lines than this is a form or prose that mentions a map
# Cues that also turn up on forms and tables ("Square Feet", "North:" on a data sheet, "USGS map(s)"
# on a PJD form). They never flag a page unless the text is very sparse or a strong cue is present.
WEAK_CUES = {"distance_bar", "north", "map_credit", "map_word"}

# (name, kind, pattern). A cue counts once per page however often it matches.
CUES = [
    ("legend", "map", r"\blegend\b"),
    ("scale", "map", r"\bscale\b|\b1\s*[\"”']{1,2}\s*=\s*\d|\b\d+\s*[\"”']\s*=\s*\d"),
    ("distance_bar", "map", r"\b(feet|ft|miles?|meters?|kilometers?)\b"),
    ("map_credit", "map", r"\b(esri|maxar|earthstar|digital\s*globe|google|usgs|national geographic|i-cubed)\b|©"),
    ("not_survey", "map", r"not a boundary survey|not to scale|\bnts\b"),
    ("figure", "map", r"\bfigure\s*\d+|\bmap\s*\d+\s*of\s*\d+|\bexhibit\s*[a-z0-9]+\b"),
    ("map_word", "map", r"\b(vicinity|aerial|topographic|topo|lidar|infrared|soil map|aquatic resources|site outline|review area)\b"),
    ("north", "map", r"\bnorth\b|\bn\.?\s*arrow\b"),
    ("title_block", "drawing", r"drawing\s*no|sheet\s*(no|number|\d+\s*of)|plot\s*scale|drawn\s*by|designed\s*by|checked\s*by|approved\s*by"),
    ("plan_word", "drawing", r"\bplan\s*view\b|cross[\s-]*section|\bsite\s*plan\b|\bsection\s+[a-z]-[a-z]\b|\binset\b|\bprofile\b"),
    ("graph_word", "graph", r"\b(chart|graph|histogram|hydrograph|time series|y-axis|x-axis)\b"),
    ("photo_word", "photo", r"\bphoto(graph)?s?\s*\d+|\bsite photographs\b|\bfacing\s+(n|s|e|w|north|south|east|west)\b"),
]
CUE_RES = [(name, kind, re.compile(pat, re.I)) for name, kind, pat in CUES]
NUMERIC_LABEL = re.compile(r"^[\s$(<>~+±-]*\d[\d.,/:%-]*\s*[a-zA-Z%\"']{0,4}$")


def page_features(page):
    bbox = page.get("image_bbox") or [0, 0, 1, 1]
    page_w = (bbox[2] - bbox[0]) or 1
    page_h = (bbox[3] - bbox[1]) or 1
    lines = [l for l in (page.get("text_lines") or []) if (l.get("text") or "").strip()]
    texts = [l["text"].strip() for l in lines]
    area = sum(
        max(0, l["bbox"][2] - l["bbox"][0]) * max(0, l["bbox"][3] - l["bbox"][1])
        for l in lines if l.get("bbox")
    )
    n = len(lines)
    blob = "\n".join(texts)
    cues = sorted({name for name, _, rx in CUE_RES if rx.search(blob)})
    kinds = [k for name, k, _ in CUE_RES if name in cues]
    return {
        "n_lines": n,
        "text_cover": round(area / (page_w * page_h), 3),
        "long_lines": sum(1 for t in texts if len(t) >= LONG_LINE),
        "short_frac": round(sum(1 for t in texts if len(t) <= SHORT_LINE) / n, 3) if n else 0.0,
        "numeric_frac": round(sum(1 for t in texts if NUMERIC_LABEL.match(t)) / n, 3) if n else 0.0,
        "cues": cues,
        "cue_kinds": kinds,
    }


def classify(f, strong_table):
    """Return (flagged, kind) for one page's features."""
    n_cues = len(f["cues"])
    strong_cues = [c for c in f["cues"] if c not in WEAK_CUES]
    sparse = f["text_cover"] < SPARSE_COVER
    very_sparse = f["text_cover"] < VERY_SPARSE_COVER
    if f["long_lines"] > MAX_LONG_FOR_CUE:
        return False, None
    flagged = False
    if strong_cues and (n_cues >= 2 or (sparse and f["long_lines"] <= 3)):
        flagged = True
    elif n_cues and very_sparse and f["long_lines"] <= 3 and not strong_table:
        flagged = True
    elif (
        not n_cues and f["n_lines"] >= 6 and very_sparse
        and f["short_frac"] >= 0.7 and f["long_lines"] == 0 and not strong_table
    ):
        flagged = True
    if not flagged:
        return False, None
    kinds = f["cue_kinds"]
    for kind in ("photo", "graph", "drawing", "map"):
        if kind in kinds:
            return True, kind
    if f["numeric_frac"] >= 0.5 and not strong_table:
        return True, "graph"
    return True, "sparse"


def detect(results_path, stem, tables_path):
    data = json.loads(results_path.read_text(encoding="utf-8"))
    pages = data.get(stem) or next(iter(data.values()), [])
    strong = set()
    if tables_path.is_file():
        strong = set(json.loads(tables_path.read_text(encoding="utf-8")).get("strong_pages", []))
    per_page, flagged = [], []
    for i, page in enumerate(pages, start=1):
        num = int(page.get("page") or i)
        f = page_features(page)
        f["page"] = num
        is_flagged, kind = classify(f, num in strong)
        f["flagged"], f["kind"] = is_flagged, kind
        per_page.append(f)
        if is_flagged:
            flagged.append(num)
    by_kind = {}
    for f in per_page:
        if f["flagged"]:
            by_kind.setdefault(f["kind"], []).append(f["page"])
    return {
        "stem": stem,
        "n_pages": len(pages),
        "flagged_pages": flagged,
        "pages_spec": to_spec(flagged),
        "by_kind": {k: to_spec(v) for k, v in sorted(by_kind.items())},
        "recommendation": "pages" if flagged else "none",
        "per_page": per_page,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("work_dir")
    ap.add_argument("--stem", action="append", default=[])
    args = ap.parse_args()

    work = Path(args.work_dir)
    stems = args.stem or sorted(
        {p.parent.name for p in (work / "results").glob("*/results.json")}
        | {p.parent.name for p in (work / "results" / "surya").glob("*/results.json")}
    )
    out_dir = work / "maps"
    out_dir.mkdir(parents=True, exist_ok=True)

    status = 0
    for stem in stems:
        results_path = find_results(work, stem)
        if not results_path:
            print(f"[maps] {stem}: no results.json under {work}/results -- skipped", file=sys.stderr)
            status = 1
            continue
        r = detect(results_path, stem, work / "tables" / f"{stem}.json")
        (out_dir / f"{stem}.json").write_text(json.dumps(r, indent=1), encoding="utf-8")
        spec = f" ({r['pages_spec']})" if r["pages_spec"] else ""
        kinds = ", ".join(f"{k}: {v}" for k, v in r["by_kind"].items())
        print(
            f"[maps] {stem}: {len(r['flagged_pages'])}/{r['n_pages']} pages look like "
            f"maps/drawings/graphs{spec} -> review: {r['recommendation']}"
        )
        if kinds:
            print(f"[maps] {stem}: by kind -- {kinds}")
    sys.exit(status)


if __name__ == "__main__":
    main()
