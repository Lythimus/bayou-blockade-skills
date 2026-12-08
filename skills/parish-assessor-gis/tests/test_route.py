"""Offline tests for parcels.py route: crossing length, corridor area, near parcels, station order.

Run: python3 -B -m unittest discover -s skills/parish-assessor-gis/tests
"""
import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("parcels", HERE.parent / "parcels.py")
P = importlib.util.module_from_spec(spec)
spec.loader.exec_module(P)

FT = 1 / P.FT_PER_M  # metres per foot


def rect(x0, y0, x1, y1):
    return [[(x0, y0), (x0, y1), (x1, y1), (x1, y0), (x0, y0)]]


class Core(unittest.TestCase):
    """A straight 3,000-ft line along y = 0, a 50-ft corridor."""

    def setUp(self):
        self.line = [[(0, 0), (3000 * FT, 0)]]
        self.pts = P.densify(self.line, 10 * FT)
        self.parcels = {
            "A": [rect(500 * FT, -500 * FT, 1500 * FT, 500 * FT)],    # crossed for 1,000 ft
            "B": [rect(2000 * FT, -300 * FT, 2020 * FT, 300 * FT)],   # a 20-ft lot under one long segment
            "C": [rect(0, 40 * FT, 500 * FT, 500 * FT)],              # 40 ft off the line, outside the corridor
            "D": [rect(0, 200 * FT, 500 * FT, 900 * FT)],             # out of reach
        }
        self.res, covered = P.route_core(self.pts, self.parcels, 25 * FT, 75 * FT)
        self.on_none = sum(p[4] for k, p in enumerate(self.pts) if k not in covered)

    def test_crossing_and_area(self):
        a = self.res["A"]
        self.assertAlmostEqual(a["crossing_m"] * P.FT_PER_M, 1000, delta=10)
        self.assertAlmostEqual(a["corridor_m2"] * P.FT_PER_M ** 2, 1000 * 50, delta=1000 * 50 * 0.03)
        self.assertEqual(a["dist_m"], 0.0)

    def test_narrow_lot_with_no_vertex_nearby_is_crossed(self):
        # Vertex-to-edge distance would put this lot ~1,000 ft away; the densified points find it.
        b = self.res["B"]
        self.assertAlmostEqual(b["crossing_m"] * P.FT_PER_M, 20, delta=10)
        self.assertEqual(b["dist_m"], 0.0)

    def test_near_parcel_listed_without_corridor_area(self):
        c = self.res["C"]
        self.assertEqual(c["crossing_m"], 0)
        self.assertEqual(c["corridor_m2"], 0)
        self.assertAlmostEqual(c["dist_m"] * P.FT_PER_M, 40, delta=1)

    def test_out_of_reach_parcel_dropped(self):
        self.assertNotIn("D", self.res)

    def test_station_order_and_uncovered_length(self):
        self.assertLess(self.res["C"]["along_m"], self.res["A"]["along_m"])
        self.assertLess(self.res["A"]["along_m"], self.res["B"]["along_m"])
        self.assertAlmostEqual(self.res["A"]["along_m"] * P.FT_PER_M, 425, delta=15)  # 500 ft less the 75-ft reach
        self.assertAlmostEqual(self.on_none * P.FT_PER_M, 3000 - 1000 - 20, delta=20)

    def test_bend_keeps_length(self):
        line = [[(0, 0), (1000 * FT, 0), (1000 * FT, 1000 * FT)]]
        pts = P.densify(line, 10 * FT)
        self.assertAlmostEqual(sum(p[4] for p in pts) * P.FT_PER_M, 2000, delta=0.5)
        res, _ = P.route_core(pts, {"L": [rect(900 * FT, -100 * FT, 1100 * FT, 100 * FT)]}, 25 * FT, 75 * FT)
        self.assertAlmostEqual(res["L"]["crossing_m"] * P.FT_PER_M, 200, delta=12)


class Corridor(unittest.TestCase):
    def test_corridor_polygon_covers_line_and_bend(self):
        line = [[(0, 0), (1000 * FT, 0), (1000 * FT, 1000 * FT)]]
        shp = P.Shape(P.corridor_polys(line, 25 * FT))
        self.assertTrue(shp.contains((500 * FT, 20 * FT)))
        self.assertTrue(shp.contains((1015 * FT, -15 * FT)))   # outside corner of the bend, 21 ft from the vertex
        self.assertFalse(shp.contains((1020 * FT, -20 * FT)))  # 28 ft from it
        self.assertFalse(shp.contains((500 * FT, 30 * FT)))
        self.assertAlmostEqual(shp.distance_to((500 * FT, 125 * FT)) * P.FT_PER_M, 100, delta=1)


class ParishLines(unittest.TestCase):
    """A route running 30 ft inside one parish, along a bayou that is the parish line."""

    def test_neighbour_within_reach_is_queried(self):
        west = ("1", "West", P.Shape([rect(-5000 * FT, -5000 * FT, 0, 5000 * FT)]))
        east = ("2", "East", P.Shape([rect(0, -5000 * FT, 5000 * FT, 5000 * FT)]))
        far = ("3", "Far", P.Shape([rect(9000 * FT, -5000 * FT, 12000 * FT, 5000 * FT)]))
        tile = [(-30 * FT, y * FT) for y in range(0, 2000, 10)]
        got = P.parishes_in_reach(tile, [west, east, far], ("1", "West"), 75 * FT)
        self.assertEqual(got, [("2", "East")])
        self.assertEqual(P.parishes_in_reach(tile, [west, east, far], ("1", "West"), 20 * FT), [])


class Owners(unittest.TestCase):
    def test_flags_and_kinds(self):
        self.assertEqual(P.coown_flags("DOE JOHN ET AL"), ["ET ALS"])
        self.assertIn("heirs/succession", P.coown_flags("SUCC OF JANE DOE"))
        self.assertEqual(P.owner_kind("ENTERGY LOUISIANA LLC"), "utility, railroad or pipeline")
        self.assertEqual(P.owner_kind("ST CHARLES PARISH"), "public body")
        self.assertEqual(P.owner_kind("ACME HOLDINGS LLC"), "company or other entity")
        self.assertEqual(P.owner_kind("DOE JOHN ET AL"), "person or family")
        self.assertEqual(P.owner_kind(None), "unknown")


class Command(unittest.TestCase):
    """cmd_route end to end on a parcels file, no network."""

    def run_route(self, route_geom, extra=(), source="test"):
        lon0, lat0 = -90.5, 30.0
        kx = P.Proj(lat0, lon0).kx
        ky = P.Proj(lat0, lon0).ky

        def ll(x_ft, y_ft):
            return [lon0 + x_ft * FT / kx, lat0 + y_ft * FT / ky]

        def poly(x0, y0, x1, y1):
            return [[ll(x0, y0), ll(x1, y0), ll(x1, y1), ll(x0, y1), ll(x0, y0)]]

        parcels = {"type": "FeatureCollection", "features": [
            {"type": "Feature", "properties": {"pin": "1", "owner": "DOE JOHN ET AL"},
             "geometry": {"type": "Polygon", "coordinates": poly(500, -500, 1500, 500)}},
            {"type": "Feature", "properties": {"pin": "2", "owner": "BAYOU PIPELINE LLC"},
             "geometry": {"type": "Polygon", "coordinates": poly(1500, -500, 2500, 500)}}]}
        if route_geom == "line":
            route_geom = {"type": "LineString", "coordinates": [ll(0, 0), ll(3000, 0)]}
        with tempfile.TemporaryDirectory() as d:
            pf, rf = Path(d, "parcels.geojson"), Path(d, "route.geojson")
            pf.write_text(json.dumps(parcels))
            rf.write_text(json.dumps({"type": "Feature", "properties": {"source": source}, "geometry": route_geom}))
            sys.argv = ["parcels.py", "route", "--route", str(rf), "--parcels-file", str(pf), "--json",
                        "--out", str(Path(d, "corridor.geojson"))] + list(extra)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                P.main()
            res = json.loads(buf.getvalue())
            res["_corridor"] = json.loads(Path(d, "corridor.geojson").read_text())
            return res

    def test_parcels_file_run(self):
        res = self.run_route("line", ["--exclude-owner", "BAYOU PIPELINE"])
        self.assertEqual([r["pin"] for r in res["parcels"]], ["1"])
        r = res["parcels"][0]
        self.assertEqual(r["flags"], ["ET ALS"])
        self.assertAlmostEqual(r["crossing_ft"], 1000, delta=15)
        self.assertEqual(res["counts"]["co_owned_crossed"], 1)
        self.assertEqual(res["_corridor"]["features"][0]["geometry"]["type"], "MultiPolygon")

    def test_coarse_needs_wide_corridor(self):
        with self.assertRaises(SystemExit):
            with contextlib.redirect_stderr(io.StringIO()):
                self.run_route("line", ["--coarse"])

    def test_national_layer_line_refused_without_coarse(self):
        geom = {"type": "LineString", "coordinates": [[-90.5, 30.0], [-90.49, 30.0]]}
        with self.assertRaises(SystemExit):
            with contextlib.redirect_stderr(io.StringIO()):
                self.run_route(geom, source="BTS CrudeOil_Pipelines_US_202001 OBJECTID 214")

    def test_sparse_line_needs_trust_line(self):
        geom = {"type": "LineString", "coordinates": [[-90.5, 30.0], [-90.45, 30.0]]}  # one 3-mile segment
        with self.assertRaises(SystemExit):
            with contextlib.redirect_stderr(io.StringIO()):
                self.run_route(geom)
        res = self.run_route(geom, ["--trust-line"])
        self.assertEqual(res["counts"]["parcels_crossed"], 2)

    def test_polygon_route_refused(self):
        with self.assertRaises(SystemExit):
            with contextlib.redirect_stderr(io.StringIO()):
                self.run_route({"type": "Polygon", "coordinates": [[[-90.5, 30], [-90.49, 30], [-90.49, 30.01], [-90.5, 30]]]})


if __name__ == "__main__":
    unittest.main()
