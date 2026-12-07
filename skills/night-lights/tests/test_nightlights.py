"""Offline tests for nightlights.py (no network).

Fixtures are synthetic on purpose: EOG states no license for its annual files, so none of their rows are copied
here. Each synthetic workbook reproduces one header layout seen in the real releases (checked 2026-12-05).
"""
import contextlib
import csv
import io
import os
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, ".."))
import nightlights as n  # noqa: E402


def make_xlsx(path, sheets):
    """Minimal OOXML workbook with inline strings. sheets: {name: [rows]}."""
    def cell_ref(ci, ri):
        s = ""
        ci += 1
        while ci:
            ci, r = divmod(ci - 1, 26)
            s = chr(65 + r) + s
        return "%s%d" % (s, ri)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        sheets_xml, rels = [], []
        for k, (name, rows) in enumerate(sheets.items(), 1):
            sheets_xml.append('<sheet name="%s" sheetId="%d" r:id="rId%d"/>' % (name, k, k))
            rels.append('<Relationship Id="rId%d" Target="worksheets/sheet%d.xml" Type="ws"/>' % (k, k))
            body = []
            for ri, row in enumerate(rows, 1):
                cells = []
                for ci, v in enumerate(row):
                    if v == "":
                        continue
                    ref = cell_ref(ci, ri)
                    if isinstance(v, (int, float)):
                        cells.append('<c r="%s"><v>%s</v></c>' % (ref, v))
                    else:
                        cells.append('<c r="%s" t="inlineStr"><is><t>%s</t></is></c>' % (ref, v))
                body.append('<row r="%d">%s</row>' % (ri, "".join(cells)))
            z.writestr("xl/worksheets/sheet%d.xml" % k,
                       '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                       "<sheetData>%s</sheetData></worksheet>" % "".join(body))
        z.writestr("xl/workbook.xml",
                   '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                   "<sheets>%s</sheets></workbook>" % "".join(sheets_xml))
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">%s'
                   "</Relationships>" % "".join(rels))


# 2022-2024 layout: fractions, one year per file, separate oil and gas downstream sheets.
H22 = ["Country", "ISO Code", "ID 2022", "Latitude", "Longitude", "BCM 2022", "Avg. temp., K", "Ellipticity",
       "Detection frequency 2022", "Clear Obs.", "Type"]
# 2019 layout: percent, one downstream sheet holding upstream-gas rows, and a duplicate 'all flares' sheet.
H19 = ["Country", "ISO Code", "Catalog ID", "id #", "Latitude", "Longitude", "BCM 2019", "Avg. temp", "Ellipticity",
       "Detection freq.", "Clear obs.", "Type"]
# 2012-2016 layout: one wide table, per-year BCM, clear-obs and detection columns (percent).
H12 = (["id_key", "Latitude", "Longitude", "ISO_Code", "Country", "Type", "Avg_Temp_K", "Ellipticity"]
       + ["BCM_%d" % y for y in range(2012, 2017)] + ["Clear_obs_%d" % y for y in range(2012, 2017)]
       + ["Detection_frequency_%d" % y for y in range(2012, 2017)])


class Workbooks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def path(self, name):
        return os.path.join(self.tmp.name, name)

    def test_single_year_fraction_layout(self):
        p = self.path("y22.xlsx")
        make_xlsx(p, {
            "flare upstream": [H22, ["United States", "USA", 1, 30.0, -91.0, 0.002, 1800, 1.5, 0.4, 250, "upstream oil"]],
            "flare gas downstream": [H22, ["United States", "USA", 2, 29.77, -93.33, 0.0167, 1700, 1.6, 0.39, 218, "lng"]],
            "countries upstream": [["Country", "ISO Code", "BCM 2022", "Flare count 2022"], ["United States", "USA", 5.0, 9]],
        })
        recs = n.flare_records(n.read_xlsx(p), "y22")
        self.assertEqual(len(recs), 2)  # the country sheet is skipped
        lng = [r for r in recs if r["type"] == "lng"][0]
        self.assertEqual((lng["year"], lng["class"], lng["det"], lng["clear"], lng["slope"]),
                         (2022, "downstream gas", 0.39, 218.0, "0.029353"))

    def test_percent_layout_scaled_and_class_from_type(self):
        p = self.path("y19.xlsx")
        row_gas = ["United States", "USA", "c1", 7, 31.0, -92.0, 0.001, 1700, 1.2, 45.0, 200, "gas"]
        row_ref = ["United States", "USA", "c2", 8, 30.0, -90.4, 0.03, 1700, 1.2, 86.0, 205, "refinery"]
        make_xlsx(p, {"all flares": [H19, row_gas, row_ref], "flare downstream": [H19, row_gas, row_ref],
                      "flare type definitions": [["Flare type", "Definition"], ["gas", "gas field upstream"]]})
        recs = n.flare_records(n.read_xlsx(p), "y19")
        self.assertEqual(len(recs), 2)  # 'all flares' duplicates the per-class sheets
        by = {r["type"]: r for r in recs}
        self.assertEqual(by["upstream gas"]["class"], "upstream")  # on the downstream sheet, but upstream by type
        self.assertAlmostEqual(by["refinery"]["det"], 0.86)

    def test_wide_2012_2016_explodes_per_year(self):
        p = self.path("y12.xlsx")
        row = [1, 29.98, -90.45, "USA", "United States", "refinery", 1700, 1.0,
               0.02, 0.04, 0.03, 0.036, 0.03, 187, 236, 254, 260, 265, 35.8, 74.6, 82.7, 86.2, 69.1]
        make_xlsx(p, {"flares_downstream_oil": [H12, row]})
        recs = sorted(n.flare_records(n.read_xlsx(p), "y12"), key=lambda r: r["year"])
        self.assertEqual([r["year"] for r in recs], [2012, 2013, 2014, 2015, 2016])
        self.assertEqual([r["clear"] for r in recs], [187, 236, 254, 260, 265])
        self.assertAlmostEqual(recs[0]["det"], 0.358)
        self.assertAlmostEqual(recs[4]["det"], 0.691)
        self.assertTrue(all(r["slope"] == "0.0298" for r in recs))

    def test_2017_names(self):
        p = self.path("y17.xlsx")
        h = ["id_key_2017", "Latitude", "Longitude", "Avg_Temp_K", "Detection_frequency_2017", "Clear_obs_2017",
             "Type", "ISO_Code", "Country", "BCM_2017"]
        make_xlsx(p, {"flares_upstream": [h, [5, 31.0, -92.0, 1800, 0.66, 230, "flare", "USA", "United States", 0.03]]})
        r = n.flare_records(n.read_xlsx(p), "y17")[0]
        self.assertEqual((r["type"], r["class"], r["id"], r["det"], r["clear"]), ("upstream oil", "upstream", "5", 0.66, 230))

    def test_dtd_refused(self):
        p = self.path("bad.xlsx")
        make_xlsx(p, {"flare upstream": [H22]})
        with zipfile.ZipFile(p, "a") as z:
            z.writestr("xl/sharedStrings.xml", '<!DOCTYPE x [<!ENTITY a "b">]><sst/>')
        with self.assertRaises(ValueError):
            n.read_xlsx(p)

    def test_missing_columns_is_bad_input(self):
        p = self.path("odd.xlsx")
        make_xlsx(p, {"flare upstream": [["Country", "Value"], ["X", 1]]})
        with self.assertRaises(ValueError):
            n.flare_records(n.read_xlsx(p), "odd")


def rec(year, lat, lon, bcm, det=0.5, clear=200, t="refinery"):
    return {"year": year, "lat": lat, "lon": lon, "bcm": bcm, "type": t, "class": "downstream oil", "det": det,
            "clear": clear, "temp_k": 1700, "id": str(year), "source": "f%d" % year,
            "slope": "0.0298" if year <= 2016 else "0.029353"}


class Sites(unittest.TestCase):
    def test_haversine(self):
        self.assertAlmostEqual(n.haversine_km(30, -90, 31, -90), 111.19, delta=0.05)

    def test_rows_follow_by_distance_not_id(self):
        rows = [rec(2022, 29.7712, -93.3346, 0.0167), rec(2023, 29.7719, -93.3340, 0.0038),
                rec(2022, 29.80, -93.33, 0.001)]  # 3.2 km away: a different site
        sites = n.site_table(rows, 29.7712, -93.3346, 1.0, [2021, 2022, 2023])
        self.assertEqual(len(sites), 2)
        s = sites[0]
        self.assertIsNone(s["years"][2021])  # absent, not zero
        self.assertAlmostEqual(n.year_cell(s["years"][2022])["bcm"], 0.0167)
        self.assertAlmostEqual(n.year_cell(s["years"][2023])["bcm"], 0.0038)

    def test_two_flares_in_one_year_sum(self):
        rows = [rec(2021, 29.9987, -90.4028, 0.070), rec(2021, 29.9965, -90.3933, 0.027)]
        s = n.site_table(rows, 29.9994, -90.4002, 1.0, [2021])[0]
        c = n.year_cell(s["years"][2021])
        self.assertEqual(c["rows"], 2)
        self.assertAlmostEqual(c["bcm"], 0.097)

    def test_chain_merges(self):
        rows = [rec(2020, 30.0, -90.0, 0.01), rec(2021, 30.008, -90.0, 0.01), rec(2022, 30.016, -90.0, 0.01)]
        self.assertEqual(len(n.cluster(rows, 1.0)), 1)  # 0.9 km steps link up

    def test_flares_output_wording(self):
        rows = [rec(2014, 29.925, -90.355, 0.0, det=0.0, clear=0), rec(2022, 29.925, -90.355, 0.0027)]
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as d, mock.patch.object(n, "load_flares", return_value=rows), \
                mock.patch.object(n, "eog_path", return_value=os.path.join(d, "x")), \
                mock.patch.object(n.os.path, "exists", return_value=True), contextlib.redirect_stdout(out):
            csv_path = os.path.join(d, "f.csv")
            n.main(["flares", "--near", "29.928,-90.400", "--radius-km", "10", "--out", csv_path])
            with open(csv_path) as fh:
                got = {r["year"]: r for r in csv.DictReader(fh)}
        text = out.getvalue()
        self.assertIn("2021   not in catalog", text)
        self.assertIn("listed, no clear-sky observation", text)
        self.assertIn("Colorado School of Mines", text)
        self.assertEqual(got["2021"]["status"], "not in catalog")
        self.assertEqual(got["2014"]["status"], "listed, no clear obs")
        self.assertEqual(got["2022"]["status"], "detected")
        self.assertAlmostEqual(float(got["2022"]["mmscf"]), 0.0027 * n.MMSCF_PER_BCM, delta=0.01)

    def test_parse_latlon_rejects_swapped(self):
        with self.assertRaises(ValueError):
            n.parse_latlon("-93.33,229.77")


def colormap_xml(steps=60):
    entries = ['<ColorMapEntry rgb="0,0,160" transparent="true" value="[-999.9,-999.9]" nodata="true" ref="0"/>']
    for k in range(steps):
        g = 7 + 3 * k
        entries.append('<ColorMapEntry rgb="%d,%d,%d" transparent="false" value="[%.1f,%.1f)" ref="%d"/>'
                       % (g, g, g, k * 0.5, (k + 1) * 0.5, k + 1))
    entries.append('<ColorMapEntry rgb="255,255,255" transparent="false" value="[38.2,999999.0)" ref="%d"/>' % (steps + 1))
    return "<ColorMaps><ColorMap><Entries>%s</Entries></ColorMap></ColorMaps>" % "".join(entries)


CMAP = n.parse_colormap(colormap_xml())


class Raster(unittest.TestCase):
    def test_colormap(self):
        self.assertEqual(CMAP[(7, 7, 7)], (0.0, 0.5, False))
        self.assertTrue(CMAP[(255, 255, 255)][2])
        self.assertNotIn((0, 0, 160), CMAP)
        with self.assertRaises(n.SourceError):
            n.parse_colormap(colormap_xml(10))

    def test_png_roundtrip_rgba(self):
        rows = [[(7, 7, 7, 255), (255, 255, 255, 255)], [(0, 0, 0, 0), (13, 13, 13, 255)]]
        self.assertEqual(n.png_decode(n.png_encode(2, 2, rows)), (2, 2, rows))

    def test_png_paletted(self):
        import struct
        import zlib

        def chunk(t, b):
            return struct.pack(">I", len(b)) + t + b + struct.pack(">I", zlib.crc32(t + b) & 0xffffffff)
        raw = b"\x00\x00\x01" + b"\x02\x01\x00"  # filter 1 (sub) on row 2: indices 1, 1
        data = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 2, 8, 3, 0, 0, 0))
                + chunk(b"PLTE", bytes([0, 0, 0, 13, 13, 13])) + chunk(b"tRNS", b"\x00")
                + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))
        w, h, rows = n.png_decode(data)
        self.assertEqual(rows[0], [(0, 0, 0, 0), (13, 13, 13, 255)])
        self.assertEqual(rows[1], [(13, 13, 13, 255), (13, 13, 13, 255)])

    def test_not_png(self):
        with self.assertRaises(n.SourceError):
            n.png_decode(b"<html>error</html>")

    def test_snap_bbox_on_grid(self):
        box, w, h = n.snap_bbox([-93.34, 29.76, -93.33, 29.78], pad_px=1)
        for v in box:
            self.assertAlmostEqual(v * 240, round(v * 240), places=6)
        self.assertEqual((w, h), (round((box[2] - box[0]) * 240), round((box[3] - box[1]) * 240)))
        with self.assertRaises(ValueError):
            n.snap_bbox([-100, 25, -88, 35])

    def test_wms_bbox_is_lat_first(self):
        url = n.wms_url("L", "2022-01-01", [-93.4, 29.7, -93.3, 29.8], 24, 24)
        self.assertIn("BBOX=29.700000%2C-93.400000%2C29.800000%2C-93.300000", url)
        self.assertIn("CRS=EPSG%3A4326", url)
        self.assertIn("TIME=2022-01-01", url)

    def test_zone_pixels_and_ring(self):
        lat, lon = 29.77, -93.33
        ring = {"type": "Polygon", "coordinates": [n.circle(lat, lon, 3)["coordinates"][0], n.circle(lat, lon, 1.5)["coordinates"][0]]}
        zones = [{"name": "site", "geometry": n.circle(lat, lon, 1)}, {"name": "ring", "geometry": ring},
                 {"name": "tiny", "geometry": n.circle(lat + 0.02, lon, 0.05)}]
        box, w, h = n.snap_bbox([lon - 0.05, lat - 0.05, lon + 0.05, lat + 0.05])
        px = n.zone_pixels(zones, box, w, h)
        self.assertTrue(10 <= len(px["site"]) <= 25)  # ~3.1 km2 / ~0.2 km2 per pixel
        self.assertFalse(set(px["site"]) & set(px["ring"]))
        self.assertEqual(len(px["tiny"]), 1)

    def test_zone_stats(self):
        rows = [[(7, 7, 7, 255), (255, 255, 255, 255), (0, 0, 0, 0), (8, 9, 10, 255)]]
        st = n.zone_stats(rows, [(0, 0), (0, 1), (0, 2), (0, 3)], CMAP)
        self.assertEqual((st["pixels"], st["valid"], st["nodata"], st["unmapped"], st["saturated"]), (4, 2, 1, 1, 1))
        self.assertAlmostEqual(st["mean_mid"], (0.25 + 38.2) / 2)

    def test_radiance_end_to_end(self):
        lat, lon = 29.77, -93.33
        zones_def = [{"name": "site", "role": "target", "geometry": n.circle(lat, lon, 1)}]
        box, w, h = n.snap_bbox(n.geom_bbox(zones_def[0]["geometry"]))
        img = n.png_encode(w, h, [[(13, 13, 13, 255)] * w for _ in range(h)])
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "s.csv")
            with mock.patch.object(n, "colormap", return_value=CMAP), \
                    mock.patch.object(n, "cached", side_effect=lambda kind, key, fetch, *a, **k: img), \
                    contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                rc = n.main(["radiance", "--near", "%s,%s" % (lat, lon), "--from", "2022-01-01", "--to", "2022-01-17",
                             "--out", out])
            with open(out) as fh:
                rows = list(csv.DictReader(fh))
        self.assertEqual(rc, 0)
        self.assertEqual([r["date"] for r in rows], ["2022-01-01", "2022-01-09", "2022-01-17"])
        self.assertEqual(rows[0]["mean_mid"], "1.250")  # grey 13 is the [1.0, 1.5) bin


class Summary(unittest.TestCase):
    def test_control_ratio_and_event(self):
        cols = ["date", "layer", "zone", "role", "pixels", "valid", "nodata", "unmapped", "saturated",
                "median_lo", "median_hi", "mean_mid"]
        data = []
        for year, site in ((2020, 4.0), (2021, 4.0), (2022, 20.0), (2023, 22.0)):
            for m in ("01", "06"):
                data.append([f"{year}-{m}-01", "snpp", "site", "target", 17, 17, 0, 0, 0, site, site, site])
                data.append([f"{year}-{m}-01", "snpp", "control", "control", 16, 16, 0, 0, 0, 0.2, 0.2, 0.2])
        data.append(["2023-09-01", "snpp", "site", "target", 17, 3, 14, 0, 0, 99, 99, 99])  # mostly empty: dropped
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.csv")
            with open(p, "w", newline="") as fh:
                wr = csv.writer(fh)
                wr.writerow(cols)
                wr.writerows(data)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                n.main(["summary", "--series", p, "--event", "2022-01-19:first LNG"])
        text = out.getvalue()
        self.assertIn("20.00", text)
        self.assertIn("100.00", text)  # 20 / 0.2 in 2022
        self.assertIn("first LNG site: before 4.00 (2 years), after 22.00 (1), x5.50", text)
        self.assertNotIn("99", text.split("first LNG site")[0].split("2023")[1])


if __name__ == "__main__":
    unittest.main()
