#!/usr/bin/env python3
"""Rebuild the frozen archive in ../references from the published files. Maintenance only:
baseline.py reads the CSVs this writes and never fetches these sources.

  python3 -I build_archive.py --src DIR [--download]

DIR holds (or, with --download, receives):
  ltr-appendix.pdf  Louisiana Tumor Registry, Cancer Incidence in Louisiana by Census Tract,
                    Vol. 9 (2013-2022), Appendix A1-A17 (about 2.2 MB)
  ltr-main.pdf      the same volume's report, for Appendix B, the military-area list (about 6.7 MB)
  rel-st22.txt      Census 2020-to-2010 tract relationship file for Louisiana (about 0.3 MB)
  iarc-sites.pdf    IARC, List of classifications by cancer sites (about 0.13 MB)

Needs pdftotext (poppler) on PATH. Stops on any row it cannot parse, and asserts the row counts
read by hand from the 2026 files, so a re-issued volume fails loudly instead of parsing short.
"""
import argparse
import csv
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
REF = os.path.join(HERE, "..", "references")
SOURCES = {
    "ltr-appendix.pdf": "https://publichealth.lsuhsc.edu/louisiana-tumor-registry/docs/04_Vol%209_Appendix%20A1-A17.pdf",
    "ltr-main.pdf": "https://publichealth.lsuhsc.edu/louisiana-tumor-registry/docs/01_Cancer-Incidence-in-LA-by-Census-Tract_Vol-9_2013-2022.pdf",
    "rel-st22.txt": "https://www2.census.gov/geo/docs/maps-data/data/rel2020/tract/tab20_tract20_tract10_st22.txt",
    "iarc-sites.pdf": "https://monographs.iarc.who.int/wp-content/uploads/2019/07/Classifications_by_cancer_site.pdf",
}
# Appendix table number -> site key used by baseline.py --sites.
LTR_TABLES = {
    "A1": ("all", "all types combined"), "A2": ("prostate", "prostate"),
    "A3": ("breast", "female breast"), "A4": ("lung", "lung and bronchus"),
    "A5": ("colorectal", "colon and rectum"), "A6": ("kidney", "kidney and renal pelvis"),
    "A7": ("nhl", "Non-Hodgkin lymphoma"), "A8": ("bladder", "urinary bladder"),
    "A9": ("melanoma", "melanoma of the skin"), "A10": ("pancreas", "pancreas"),
    "A11": ("leukemia", "leukemia"), "A12": ("oral", "oral cavity and pharynx"),
    "A13": ("thyroid", "thyroid"), "A14": ("uterus", "corpus uterus"),
    "A15": ("liver", "liver and intrahepatic bile duct"), "A16": ("myeloma", "myeloma"),
    "A17": ("stomach", "stomach"),
}
# Tract rows per table in Vol. 9 as published March 2026 (pdftotext -layout, poppler 26.07).
LTR_EXPECTED = {"A1": 931, "A2": 469, "A3": 507, "A4": 848, "A5": 698, "A6": 261, "A7": 147,
                "A8": 160, "A9": 166, "A10": 57, "A11": 63, "A12": 57, "A13": 52, "A14": 15,
                "A15": 14, "A16": 2, "A17": 1}
LTR_TOTAL, LTR_INLINE_FLAGGED, MILITARY_TRACTS = 4448, 79, 33
NUM = r"([\d.]+)"
TRACT_ROW = re.compile(r"^\s*(22\d{9})(#?)\s+" + r"\s+".join([NUM] * 8) + r"\s+([\d,]+)\s*$")
STATE_ROW = re.compile(r"^\s*" + r"\s+".join([NUM] * 4) + r"\s+([\d,]{7,})\s*$")
TABLE_HEAD = re.compile(r"^Appendix (A\d+)\. Age-adjusted cancer incidence rates by Louisiana census "
                        r"tract, (.+), 2013-2022\.")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download(src):
    meta = {}
    for name, url in SOURCES.items():
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (bayou archive build)"})
        with urllib.request.urlopen(req, timeout=120) as r, open(os.path.join(src, name), "wb") as f:
            f.write(r.read())
            meta[name] = r.headers.get("Last-Modified", "")
    return meta


def pdftext(pdf):
    return subprocess.run(["pdftotext", "-layout", pdf, "-"], check=True, capture_output=True,
                          text=True).stdout


def military(main_text):
    """Appendix B of the report: every 2010 tract containing a military area. Appendix A marks these
    with '#', but the mark sometimes lands on its own line, so this list is what decides the flag."""
    lines = main_text.splitlines()
    start = next(i for i, l in enumerate(lines) if l.startswith("Appendix B. Parishes and census tracts"))
    end = next(i for i, l in enumerate(lines) if i > start and l.startswith("Appendix C"))
    out = {}
    for l in lines[start:end]:
        m = re.match(r"^\s*(22\d{9})\s+(.+?)\s*$", l)
        if m:
            out.setdefault(m.group(1), []).append(m.group(2))
    if len(out) != MILITARY_TRACTS:
        raise SystemExit(f"Appendix B: {len(out)} tracts, expected {MILITARY_TRACTS}")
    return {k: "; ".join(v) for k, v in out.items()}


def ltr_rows(text, mil):
    rows, counts, inline, table, page, parish = [], {}, 0, None, 1, ""
    for line in text.splitlines():
        page += line.count("\f")
        line = line.replace("\f", "")
        m = TABLE_HEAD.match(line)
        if m:
            table = m.group(1)
            if LTR_TABLES[table][1] != m.group(2):
                raise SystemExit(f"{table}: title says {m.group(2)!r}, expected {LTR_TABLES[table][1]!r}")
            parish = ""
            continue
        if table is None:
            continue
        # A parish heading stands alone at the left margin. Everything else that looks like one is
        # either indented far right (the running head naming the table's site, e.g. "All Cancers
        # Combined", at column 94 or beyond) or ends in a full stop (the military-area footnote).
        name = line.strip()
        if re.fullmatch(r"[A-Z][A-Za-z. ]+", name) and "  " not in name \
                and len(line) - len(line.lstrip()) <= 4 and not name.endswith(".") \
                and name not in ("Parish", "Count", "Louisiana") \
                and not name.startswith(("Append", "Average", "Annual", "Interval", "Rate")):
            parish = name
            continue
        if "22" in line and re.search(r"22\d{9}", line):
            t = TRACT_ROW.match(line)
            if not t:
                raise SystemExit(f"unparsed tract row on pdf page {page}: {line!r}")
            g = t.groups()
            inline += g[1] == "#"
            if g[1] == "#" and g[0] not in mil:
                raise SystemExit(f"{g[0]} carries '#' but is not in Appendix B")
            counts[table] = counts.get(table, 0) + 1
            rows.append(dict(table=table, site=LTR_TABLES[table][0], geoid10=g[0], parish=parish,
                             cases_per_yr=g[2], rate=g[3], rate_lo=g[4], rate_hi=g[5], rr=g[6],
                             rr_lo=g[7], rr_hi=g[8], p=g[9], pop_per_yr=g[10].replace(",", ""),
                             military=mil.get(g[0], ""), pdf_page=page))
            continue
        s = STATE_ROW.match(line)
        if s:
            g = s.groups()
            if any(r["table"] == table and r["geoid10"] == "22" for r in rows):
                raise SystemExit(f"{table}: second statewide row on pdf page {page}")
            rows.append(dict(table=table, site=LTR_TABLES[table][0], geoid10="22", parish="Louisiana",
                             cases_per_yr=g[0], rate=g[1], rate_lo=g[2], rate_hi=g[3], rr="", rr_lo="",
                             rr_hi="", p="", pop_per_yr=g[4].replace(",", ""), military="", pdf_page=page))
    if counts != LTR_EXPECTED or sum(counts.values()) != LTR_TOTAL or inline != LTR_INLINE_FLAGGED:
        raise SystemExit(f"LTR counts changed: {counts}, total {sum(counts.values())}, '#' {inline}")
    states = {r["table"] for r in rows if r["geoid10"] == "22"}
    if states != set(LTR_TABLES):
        raise SystemExit(f"statewide row missing for {sorted(set(LTR_TABLES) - states)}")
    return assign_parishes(rows)


def assign_parishes(rows):
    """Set every tract row's parish from its own tract FIPS, in place.

    A parish heading is printed once above its tracts and the list runs across page breaks, so the
    heading carried down the page belongs to whatever came last, not to the row. It only supplies
    the registry's spelling of the name; the FIPS decides which parish. Reading the carried heading
    directly put a repeated column header on 1,601 of the 4,448 tract rows.
    """
    names, tracts = {}, {r["geoid10"][:5] for r in rows if r["geoid10"] != "22"}
    for r in rows:
        if r["geoid10"] == "22" or not r["parish"]:
            continue
        fips = r["geoid10"][:5]
        if names.setdefault(fips, r["parish"]) != r["parish"]:
            raise SystemExit(f"{fips}: parish heading {r['parish']!r} clashes with {names[fips]!r}")
    if tracts - set(names):
        raise SystemExit(f"no parish heading above any tract of {sorted(tracts - set(names))}")
    if len(set(names.values())) != len(names):
        raise SystemExit(f"one parish heading over two FIPS: {sorted(names.items())}")
    for r in rows:
        if r["geoid10"] != "22":
            r["parish"] = names[r["geoid10"][:5]]
    return rows


def rel_rows(path):
    """Keep the five columns baseline.py uses. Land area, not population: the Census relationship
    file has no population split, so the share is a geographic overlap and is labeled as one."""
    with open(path, encoding="utf-8-sig", newline="") as f:
        out = [dict(geoid20=r["GEOID_TRACT_20"], geoid10=r["GEOID_TRACT_10"], land20=r["AREALAND_TRACT_20"],
                    land10=r["AREALAND_TRACT_10"], land_part=r["AREALAND_PART"])
               for r in csv.DictReader(f, delimiter="|")]
    # The 2010 side may be in Arkansas or Mississippi: boundary slivers along the state line.
    if not out or any(not r["geoid20"].startswith("22") for r in out):
        raise SystemExit("relationship file: expected Louisiana 2020 tracts only")
    return out


def iarc_rows(text):
    """IARC's two-column list (sufficient | limited evidence in humans) as one row per site, evidence
    level and agent. Agent names wrap with a deeper indent; site names wrap with a leading indent or a
    lowercase start; the site carries across page breaks."""
    # Rows hold an index into names, not the name, because a site name can keep wrapping after its
    # first agent has already been recorded.
    out, names, c2, c3, cur = [], [], None, None, {"sufficient": None, "limited": None}

    def flush(k):
        if cur[k] and names and names[-1] is not None:
            out.append((len(names) - 1, k, re.sub(r"\s+", " ", cur[k]).strip()))
        cur[k] = None

    for raw in text.splitlines():
        line = raw.replace("\f", "")
        if line.startswith("Abbreviations"):
            break
        if line.startswith("Cancer site"):
            c2, c3 = line.index("Carcinogenic agents"), line.index("Agents with limited")
            continue
        s = line.strip()
        if (c2 is None or not s or line.startswith(("List of classif", "IARC Monographs Volumes"))
                or "Tony Garnier" in s or s.startswith("©") or re.fullmatch(r"\d+", s)
                or "evidence in humans" in s):
            continue
        # A group heading ("Lymphoid, haematopoietic, and related tissues c") is one run of text that
        # spills into the agent column; a site row always has a wide gap before its first agent.
        if line[:1] != " " and len(line.rstrip()) > c2 and not re.search(r"\S {3,}\S", line):
            flush("sufficient")
            flush("limited")
            names.append(None)
            continue
        left, mid, right = line[:c2 - 1], line[c2 - 1:c3 - 1], line[c3 - 1:]
        if left.strip():
            name = re.sub(r"\s+[a-i](, [a-i])*$", "", left.strip())
            prev = names[-1] if names else None
            if prev and (left[:1] == " " or name[:1].islower() or prev.endswith(":")):
                names[-1] = f"{prev} {name}"
            else:
                flush("sufficient")
                flush("limited")
                names.append(name)
        for k, seg in (("sufficient", mid), ("limited", right)):
            if not seg.strip():
                continue
            if len(seg) - len(seg.lstrip()) >= 3 and cur[k]:
                cur[k] += " " + seg.strip()
            else:
                flush(k)
                cur[k] = seg.strip()
    flush("sufficient")
    flush("limited")
    return [dict(site=names[i], evidence=k, agent=a) for i, k, a in out]


def write_csv(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", required=True)
    ap.add_argument("--download", action="store_true")
    a = ap.parse_args()
    os.makedirs(a.src, exist_ok=True)
    modified = download(a.src) if a.download else {}
    p = {k: os.path.join(a.src, k) for k in SOURCES}
    mil = military(pdftext(p["ltr-main.pdf"]))
    ltr = ltr_rows(pdftext(p["ltr-appendix.pdf"]), mil)
    rel = rel_rows(p["rel-st22.txt"])
    iarc = iarc_rows(pdftext(p["iarc-sites.pdf"]))
    write_csv(os.path.join(REF, "ltr-vol9-tracts.csv"), ltr)
    write_csv(os.path.join(REF, "ltr-vol9-military.csv"),
              [dict(geoid10=k, military_area=v) for k, v in sorted(mil.items())])
    write_csv(os.path.join(REF, "tract-rel-2020-2010-la.csv"), rel)
    write_csv(os.path.join(REF, "iarc-sites.csv"), iarc)
    old = {}
    jp = os.path.join(REF, "sources.json")
    if os.path.exists(jp):
        with open(jp, encoding="utf-8") as f:
            old = {s["file"]: s for s in json.load(f)["files"]}
    files = [dict(file=k, url=u, sha256=sha256(p[k]), bytes=os.path.getsize(p[k]),
                  last_modified=modified.get(k) or old.get(k, {}).get("last_modified", ""),
                  fetched=time.strftime("%Y-%m-%d") if a.download else old.get(k, {}).get("fetched", ""))
             for k, u in SOURCES.items()]
    with open(jp, "w", encoding="utf-8") as f:
        json.dump({"built": time.strftime("%Y-%m-%d"), "files": files}, f, indent=1)
        f.write("\n")
    print(f"ltr {len(ltr)} rows, military {len(mil)}, rel {len(rel)}, iarc {len(iarc)}", file=sys.stderr)


if __name__ == "__main__":
    main()
