"""EPA e-Manifest shipments for one generator or receiving facility, keyless.

EPA publishes every releasable e-Manifest (90 days after receipt) as a weekly bulk CSV export.
The manifest table is ~780 MB zipped and the waste-line table ~1.2 GB, sorted by tracking number,
not by date or site, so a site's rows can only be found by streaming a whole table. This script
streams the zip from EPA's S3 bucket with HTTP range requests and keeps only matching rows; nothing
large touches the disk.

Commands:
  files                      list the current export run's e-Manifest files
  shipments OUT.csv --generator ID [--generator ID ...] [--city CITY --state ST]
            [--receiver ID ...]
                             stream EM_MANIFEST and keep rows for those sites
  lines MANIFESTS.csv OUT.csv
                             stream EM_WASTE_LINE and keep the lines of those manifests
  summary MANIFESTS.csv [--lines LINES.csv] [--year YYYY]
                             tons and counts by year and destination; with --lines, by
                             management method and waste description too
  site ID                    HWIP yearly manifest totals for a site; needs HWIP_API_KEY
                             (register at rcrapublic.epa.gov/rcra-hwip/data-access/public-apis)

Standard library only; runs on macOS's python3 (3.9).
"""
import argparse
import collections
import csv
import io
import json
import os
import sys
import urllib.request
import zipfile

# Stored keys come from scripts/bayou_creds.py: environment, then the OS keyring, then the file.
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "scripts"))
try:
    import bayou_creds
except ImportError:  # a claude.ai package carries only the skill folder, and no stored keys
    bayou_creds = None

HWIP = "https://rcrapublic.epa.gov/rcra-hwip/api"
UA = {"User-Agent": "BayouResearch/1.0"}


def get_json(url, headers=None):
    h = dict(UA)
    h.update(headers or {})
    with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=60) as r:
        return json.load(r)


class HttpFile(io.RawIOBase):
    """Seekable read-only view of a remote file, so zipfile can read the central directory
    and one member without downloading the rest."""

    def __init__(self, url):
        self.url, self.pos = url, 0
        req = urllib.request.Request(url, method="HEAD", headers=UA)
        with urllib.request.urlopen(req, timeout=60) as r:
            self.size = int(r.headers["Content-Length"])

    def seekable(self):
        return True

    def readable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, off, whence=0):
        self.pos = off if whence == 0 else (self.pos + off if whence == 1 else self.size + off)
        return self.pos

    def readinto(self, b):
        n = min(len(b), self.size - self.pos)
        if n <= 0:
            return 0
        h = dict(UA)
        h["Range"] = "bytes=%d-%d" % (self.pos, self.pos + n - 1)
        with urllib.request.urlopen(urllib.request.Request(self.url, headers=h), timeout=600) as r:
            data = r.read()
        b[: len(data)] = data
        self.pos += len(data)
        return len(data)


def open_remote_zip(url):
    return zipfile.ZipFile(io.BufferedReader(HttpFile(url), buffer_size=8 * 1024 * 1024))


def em_urls():
    """URLs of the per-table e-Manifest zips in the current export run. The bucket refuses
    listing, so the run id comes from HWIP's keyless export endpoints."""
    run = get_json(HWIP + "/export/info")["runId"]
    base = "https://s3.amazonaws.com/rcrainfo-ftp/Production/%s/EM" % run
    return run, {t: "%s/%s/%s.zip" % (base, t, t) for t in ("EM_MANIFEST", "EM_WASTE_LINE", "EM_TRANSPORTER")}


def stream_rows(url, keep, out_path, label):
    z = open_remote_zip(url)
    n, w = 0, None
    with open(out_path, "w", newline="") as fo:
        for info in z.infolist():
            if not info.filename.lower().endswith(".csv"):
                continue
            with z.open(info) as f:
                r = csv.DictReader(io.TextIOWrapper(f, encoding="utf-8", errors="replace"))
                for row in r:
                    if keep(row):
                        if w is None:
                            w = csv.DictWriter(fo, fieldnames=r.fieldnames)
                            w.writeheader()
                        w.writerow(row)
                        n += 1
            print("%s: %s done, %d kept" % (label, info.filename, n), file=sys.stderr, flush=True)
    return n


def cmd_files(a):
    run, urls = em_urls()
    print("run", run)
    for t, u in urls.items():
        print(t, u)


def cmd_shipments(a):
    run, urls = em_urls()
    gens = {g.upper() for g in a.generator}
    recs = {g.upper() for g in a.receiver}
    city = (a.city or "").upper()
    state = (a.state or "").upper()

    def keep(row):
        if row.get("GENERATOR ID", "").upper() in gens or row.get("DES FACILITY ID", "").upper() in recs:
            return True
        # Generators that ship under a site ID other than the one you know (a VSQG placeholder,
        # a contractor's ID, a co-located operator) are caught by location.
        return bool(city) and row.get("GENERATOR LOCATION STATE", "").upper() == state and \
            row.get("GENERATOR LOCATION CITY", "").upper().strip() == city
    n = stream_rows(urls["EM_MANIFEST"], keep, a.out, "EM_MANIFEST")
    print("run %s: %d manifests written to %s" % (run, n, a.out))


def cmd_lines(a):
    run, urls = em_urls()
    with open(a.manifests, newline="") as f:
        ids = {r["MANIFEST TRACKING NUMBER"] for r in csv.DictReader(f)}
    n = stream_rows(urls["EM_WASTE_LINE"], lambda r: r.get("MANIFEST TRACKING NUMBER") in ids,
                    a.out, "EM_WASTE_LINE")
    print("run %s: %d waste lines for %d manifests written to %s" % (run, n, len(ids), a.out))


def tons(x):
    try:
        return float(x or 0)
    except ValueError:
        return 0.0


def cmd_summary(a):
    with open(a.manifests, newline="") as f:
        man = [r for r in csv.DictReader(f) if not a.year or r["SHIPPED DATE"][:4] == a.year]
    by = collections.defaultdict(lambda: [0, 0.0, 0.0, 0.0])
    for r in man:
        k = (r["SHIPPED DATE"][:4], r["GENERATOR ID"], r["DES FACILITY ID"], r["DES FACILITY NAME"],
             r["DES FAC LOCATION CITY"], r["DES FAC LOCATION STATE"])
        v = by[k]
        v[0] += 1
        v[1] += tons(r["TOTAL QUANTITY TONS"])
        v[2] += tons(r["TOTAL QUANTITY HAZ TONS"])
        v[3] += tons(r["TOTAL QUANTITY NON HAZ TONS"])
    print("year|generator|receiver id|receiver|city|state|manifests|tons|haz tons|non-haz tons")
    for k in sorted(by, key=lambda k: (k[0], -by[k][1])):
        v = by[k]
        print("|".join(k) + "|%d|%.2f|%.2f|%.2f" % (v[0], v[1], v[2], v[3]))
    if not a.lines:
        return
    dest = {r["MANIFEST TRACKING NUMBER"]: (r["SHIPPED DATE"][:4], r["DES FACILITY NAME"]) for r in man}
    agg = collections.defaultdict(lambda: [0, 0.0])
    with open(a.lines, newline="") as f:
        for r in csv.DictReader(f):
            if r["MANIFEST TRACKING NUMBER"] not in dest:
                continue
            y, d = dest[r["MANIFEST TRACKING NUMBER"]]
            desc = r["NON HAZ WASTE DESCRIPTION"] or r["DOT PRINTED INFORMATION"] or r["DOT ID NUMBER DESCRIPTION"]
            k = (y, d, r["MANAGEMENT METHOD CODE"], r["MANAGEMENT METHOD DESCRIPTION"],
                 r["FEDERAL WASTE CODES"], desc[:120])
            agg[k][0] += 1
            agg[k][1] += tons(r["QUANTITY TONS"])
    print()
    print("year|receiver|mgmt code|mgmt method|federal codes|description|lines|tons")
    for k in sorted(agg, key=lambda k: (k[0], -agg[k][1])):
        print("|".join(k) + "|%d|%.2f" % tuple(agg[k]))


def hwip_key():
    key = os.environ.get("HWIP_API_KEY")
    if key or bayou_creds is None:
        return key or None
    return bayou_creds.get("HWIP_API_KEY")


def cmd_site(a):
    key = hwip_key()
    if not key:
        sys.exit("HWIP_API_KEY is not set. Register for a key at "
                 "https://rcrapublic.epa.gov/rcra-hwip/data-access/public-apis, or read the "
                 "Manifest section of https://rcrapublic.epa.gov/rcra-hwip/search/results/site/" + a.id)
    for kind in ("generation", "receipts"):
        rows = get_json("%s/site/manifest/%s/%s" % (HWIP, kind, a.id), {"x-api-key": key})
        print("==", kind)
        for r in rows:
            print(r)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="cmd", required=True)
    s.add_parser("files").set_defaults(f=cmd_files)
    q = s.add_parser("shipments")
    q.add_argument("out")
    q.add_argument("--generator", action="append", default=[])
    q.add_argument("--receiver", action="append", default=[])
    q.add_argument("--city")
    q.add_argument("--state")
    q.set_defaults(f=cmd_shipments)
    q = s.add_parser("lines")
    q.add_argument("manifests")
    q.add_argument("out")
    q.set_defaults(f=cmd_lines)
    q = s.add_parser("summary")
    q.add_argument("manifests")
    q.add_argument("--lines")
    q.add_argument("--year")
    q.set_defaults(f=cmd_summary)
    q = s.add_parser("site")
    q.add_argument("id")
    q.set_defaults(f=cmd_site)
    a = p.parse_args()
    if a.cmd == "shipments" and not (a.generator or a.receiver or (a.city and a.state)):
        p.error("give --generator, --receiver, or --city with --state")
    a.f(a)


if __name__ == "__main__":
    main()
