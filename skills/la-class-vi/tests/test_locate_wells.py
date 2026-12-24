"""Offline tests for locate_wells.py. Every page, operator and coordinate here is invented.

Run: python3 -B -m unittest discover -s skills/la-class-vi/tests -p 'test_locate*'
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import locate_wells as L  # noqa: E402

PAGE = """<html><p>Class V Stratigraphic Test Wells Associated with Potential Class VI Projects</p>
<p>Last updated 1/2/2030</p>
<ul><li>8001 - Heron Bend</li><li>8002 - Cypress Hollow</li></ul>
<h4>Class V</h4><table data-table="9"><thead><tr><th>Serial No.</th><th>Well Name</th><th>Well No.</th>
<th>Operator</th><th>Parish</th><th>Permit Status</th><th>Permit Documents</th></tr></thead><tbody>
<tr><td>990001</td><td>Egret Strat</td><td>1</td><td>Marshlight Carbon, LLC</td><td>St. Tammany</td><td>Issued</td><td>--</td></tr>
<tr><td>--</td><td>Pelican Acres 7</td><td>1</td><td>Tidewater CO2, LLC</td><td>St. Tammany</td><td>Pending</td><td>--</td></tr>
<tr><td>--</td><td>Far Away 1</td><td>1</td><td>Tidewater CO2, LLC</td><td>Vermillion</td><td>Pending</td><td>--</td></tr>
<tr><td>990002</td><td>Ghost Strat</td><td>1</td><td>Marshlight Carbon, LLC</td><td>St. Tammany</td><td>Issued</td><td>--</td></tr>
<tr><td>990003</td><td>Elsewhere Strat</td><td>1</td><td>Marshlight Carbon, LLC</td><td>Caddo</td><td>Issued</td><td>--</td></tr>
</tbody></table></html>"""

SQUARE = [[-90.00, 30.00], [-90.00, 30.01], [-89.99, 30.01], [-89.99, 30.00], [-90.00, 30.00]]  # clockwise


def well(serial, name, parish, lat, lon):
    return {"attributes": {"WELL_SERIAL_NUM": serial, "WELL_NAME": name, "WELL_NUM": "1",
                           "ORG_OPER_NAME": "MARSHLIGHT CARBON LLC", "PARISH_NAME": parish, "CLASSIFICATION": "V",
                           "WELL_CLASS_TYPE_CODE": "30", "LEGEND_DESC": "PERMITTED",
                           "SURFACE_LAT_DEC_DEG": lat, "SURFACE_LONG_DEC_DEG": lon}}


class FakeServer:
    """Answers ArcGIS queries by layer and where clause, the way the SONRIS GIS server would."""

    def __init__(self, html_first=0):
        self.calls, self.html_left = [], html_first

    def __call__(self, url, params):
        self.calls.append((url, params))
        if self.html_left:
            self.html_left -= 1
            return "<html><body>Error: service busy</body></html>"
        where = params.get("where", "")
        if url.endswith("OC/MapServer/0/query"):
            if params.get("returnDistinctValues"):
                return json.dumps({"features": [{"attributes": {"PARISH_NAME": "ST TAMMANY"}}]})
            if "WELL_SERIAL_NUM IN" in where:
                return json.dumps({"features": [well(990001, "EGRET STRAT", "ST TAMMANY", 30.02, -90.0),
                                                well(990003, "ELSEWHERE STRAT", "CADDO", 32.5, -93.8)]})
            if "LIKE" in where:
                return json.dumps({"features": []})
            return json.dumps({"features": [well(990001, "EGRET STRAT", "ST TAMMANY", 30.02, -90.0),
                                            well(990009, "UNLISTED STRAT", "ST TAMMANY", 30.03, -90.01)]})
        if url.endswith("/32/query"):
            if "LIKE" in where:
                return json.dumps({"features": [{"attributes": {"NAME": "Tidewater", "PARISH": "St Tammany",
                                                                "DATE_": 1893456000000},
                                                 "geometry": {"rings": [SQUARE]}}]})
            return json.dumps({"features": [{"attributes": {"NAME": "Tidewater", "PARISH": "St Tammany"}}]})
        if url.endswith("/6/query"):
            return json.dumps({"features": []})
        if url.endswith(("/0/query", "/16/query")):
            return json.dumps({"features": [{"attributes": {"CUPNO": "P20300001"}}]})
        raise AssertionError(url)


class Base(unittest.TestCase):
    def setUp(self):
        self.saved = L.FETCH, L.SLEEP
        L.SLEEP = 0

    def tearDown(self):
        L.FETCH, L.SLEEP = self.saved

    def run_main(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = L.main(list(argv))
        return code, out.getvalue()


class ParseTests(Base):
    def test_table_sites_and_stamp(self):
        t = L.parse_dce(PAGE)
        self.assertEqual(len(t["rows"]), 5)
        self.assertEqual(t["rows"][1]["Well Name"], "Pelican Acres 7")
        self.assertIsNone(L.serial(t["rows"][1]))
        self.assertEqual(t["sites"], {"8001": "Heron Bend", "8002": "Cypress Hollow"})
        self.assertEqual(t["last_updated"], "1/2/2030")

    def test_missing_table_is_an_error(self):
        with self.assertRaises(L.SourceError):
            L.parse_dce("<html>maintenance</html>")

    def test_parish_names_match_across_sources(self):
        self.assertEqual(L.norm_parish("St. John The Baptist"), L.norm_parish("ST JOHN BAPTIST"))
        self.assertEqual(L.norm_parish("Vermillion"), "VERMILION")
        self.assertEqual(L.norm_parish("St. Charles Parish"), "ST CHARLES")

    def test_operator_stem(self):
        self.assertEqual(L.stem("Tidewater CO2, LLC"), "TIDEWATER")
        self.assertEqual(L.stem("Marshlight Energy (LA Development), LP"), "MARSHLIGHT")
        self.assertIsNone(L.stem("Carbon Storage, LLC"))


class FetchTests(Base):
    def test_html_error_page_is_retried_once(self):
        L.FETCH = FakeServer(html_first=1)
        d = L.arcgis(L.OC_WELLS, where="1=1")
        self.assertIn("features", d)

    def test_html_twice_is_not_checked(self):
        L.FETCH = FakeServer(html_first=2)
        with self.assertRaisesRegex(L.SourceError, "HTML"):
            L.arcgis(L.OC_WELLS, where="1=1")

    def test_arcgis_error_json(self):
        L.FETCH = lambda url, params: json.dumps({"error": {"code": 400, "message": "", "details": ["bad field"]}})
        with self.assertRaisesRegex(L.SourceError, "bad field"):
            L.arcgis(L.OC_WELLS, where="1=1")


class GeometryTests(unittest.TestCase):
    def test_point_inside_polygon_is_zero(self):
        poly = L.Geom("p", "t", rings=[[tuple(p) for p in SQUARE]])
        self.assertEqual(L.distance_m(L.Geom("a", "t", point=(-89.995, 30.005)), poly), 0.0)

    def test_point_outside_polygon(self):
        poly = L.Geom("p", "t", rings=[[tuple(p) for p in SQUARE]])
        d = L.distance_m(L.Geom("a", "t", point=(-89.995, 30.02)), poly)
        self.assertAlmostEqual(d, 0.01 * 110574, delta=5)

    def test_overlapping_polygons_are_zero(self):
        a = L.Geom("a", "t", rings=[[tuple(p) for p in SQUARE]])
        b = L.Geom("b", "t", rings=[[(x + 0.005, y + 0.005) for x, y in SQUARE]])
        self.assertEqual(L.distance_m(a, b), 0.0)

    def test_geojson_outer_ring_is_wound_clockwise(self):
        ccw = list(reversed(SQUARE))
        r = L.rings_of({"type": "Polygon", "coordinates": [ccw]})[0]
        area2 = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(r, r[1:] + r[:1]))
        self.assertLess(area2, 0)


class AreaTests(Base):
    def test_rows(self):
        L.FETCH = FakeServer()
        with tempfile.TemporaryDirectory() as d:
            page = os.path.join(d, "dce.html")
            with open(page, "w") as f:
                f.write(PAGE)
            code, out = self.run_main("area", "--near", "30.0", "-90.0", "--radius-mi", "5", "--html", page,
                                      "--out", os.path.join(d, "a.json"))
            rows = {r["well"]: r["where"] for r in L.read_json(os.path.join(d, "a.json"))["rows"]}
        self.assertEqual(code, 0)
        self.assertEqual(rows["Egret Strat"], "located")
        self.assertEqual(rows["Pelican Acres 7"], "UNLOCATED (no serial)")
        self.assertEqual(rows["Ghost Strat"], "serial not in GIS layer")
        self.assertEqual(rows["UNLISTED STRAT"], "in SONRIS, not on DCE Class V table")
        self.assertNotIn("Far Away 1", rows)          # unlocated, but in a parish outside the area
        self.assertNotIn("Elsewhere Strat", rows)     # located, and outside the area
        self.assertIn("run `locate`", out)

    def test_failed_source_exits_3(self):
        L.FETCH = FakeServer(html_first=99)
        with tempfile.TemporaryDirectory() as d:
            page = os.path.join(d, "dce.html")
            with open(page, "w") as f:
                f.write(PAGE)
            code, out = self.run_main("area", "--near", "30.0", "-90.0", "--html", page, "--parish", "St. Tammany")
        self.assertEqual(code, 3)
        self.assertIn("NOT CHECKED", out)
        self.assertIn("serial not checked", out)
        self.assertIn("UNLOCATED", out)               # --parish still places the no-serial row


class LocateTests(Base):
    def test_stem_must_be_a_whole_word(self):
        self.assertTrue(L.whole_word("Tidewater", "TIDEWATER"))
        self.assertTrue(L.whole_word("AIR", "Air Products Site"))
        self.assertFalse(L.whole_word("AIR", "Fairview"))

    def test_substring_fastland_is_dropped(self):
        server = FakeServer()
        fairview = json.dumps({"features": [{"attributes": {"NAME": "Fairview", "PARISH": "St Tammany"},
                                             "geometry": {"rings": [SQUARE]}}]})
        L.FETCH = lambda url, params: fairview if url.endswith("/32/query") else server(url, params)
        code, out = self.run_main("locate", "--stem", "AIR")
        self.assertNotIn("fastland Fairview", out)
        self.assertIn("no NAME contains the word 'AIR'", out)

    def test_state_only_route_finds_fastland_by_operator(self):
        L.FETCH = FakeServer()
        code, out = self.run_main("locate", "--name", "Pelican Acres", "--operator", "Tidewater CO2, LLC")
        self.assertEqual(code, 0)
        self.assertIn("fastland Tidewater", out)
        self.assertIn("P20300001", out)
        self.assertIn("pending well with no serial", out)

    def test_supplied_point_needs_source_and_is_labelled(self):
        L.FETCH = FakeServer()
        with self.assertRaises(SystemExit):
            L.main(["locate", "--point", "30.005", "-89.995"])
        with tempfile.TemporaryDirectory() as d:
            pts = os.path.join(d, "mine.csv")
            with open(pts, "w") as f:
                f.write("label,lat,lon\nmy pad,30.02,-89.995\n")
            code, out = self.run_main("locate", "--point", "30.005", "-89.995", "--point-source", "a tracker",
                                      "--points", pts, "--out", os.path.join(d, "ev"))
            ev = L.read_json(os.path.join(d, "ev", "evidence.json"))
        self.assertIn("third-party, unverified: a tracker", out)
        self.assertIn("outside my pad: 1.03 mi", out)
        self.assertEqual(ev["candidates"][0]["fastland"][0]["NAME"], "Tidewater")


if __name__ == "__main__":
    unittest.main()
