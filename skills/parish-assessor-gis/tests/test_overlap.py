"""Offline tests for parcels.py overlap: scanline areas, the shared-edge walk, and the neighbour control.

Run: python3 -B -m unittest discover -s skills/parish-assessor-gis/tests

The Esperanza fixtures are St. Charles parcel polygons (parish GIS, pulled 2026-12-06) and the two
rezoning districts traced from the applicant's 2026 map, reprojected to lon/lat. Owner names are
replaced with ESPERANZA (applicant) or NEIGHBOR so no individual's name is in the repository.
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
APPLICANT = ["150800006011", "150800006007", "100800006022", "160311800012"]


def rect(x0, y0, x1, y1):
    """One xy polygon (a ring list) wound clockwise like Esri outer rings."""
    return [[(x0, y0), (x0, y1), (x1, y1), (x1, y0), (x0, y0)]]


class Synthetic(unittest.TestCase):
    """A 3,000 x 1,000 ft zone; the applicant owns all but a 75-ft strip along the north edge."""

    def setUp(self):
        self.zone = [rect(0, 0, 3000 * FT, 1000 * FT)]
        self.app = {"A": [rect(0, -200 * FT, 3000 * FT, 925 * FT)]}
        self.nb = {"N": [rect(0, 925 * FT, 3000 * FT, 2000 * FT)],
                   "S": [rect(0, -900 * FT, 3000 * FT, -200 * FT)]}

    def test_strip_area_and_depth(self):
        r = P.overlap_core(self.zone, self.app, self.nb, edge_m=30 * FT, step_m=3 * FT)
        n = r["neighbors"]["N"]
        self.assertAlmostEqual(r["zone_m2"] / P.SQM_PER_ACRE, 3000 * 1000 / 43560, delta=0.5)
        self.assertAlmostEqual(n["in_zone_m2"] * P.FT_PER_M ** 2, 3000 * 75, delta=3000 * 75 * 0.02)
        self.assertAlmostEqual(n["edge_m"] * P.FT_PER_M, 3000, delta=60)
        depth = n["in_zone_m2"] * P.FT_PER_M ** 2 / (n["edge_m"] * P.FT_PER_M)
        self.assertAlmostEqual(depth, 75, delta=1.5)
        self.assertAlmostEqual(r["uncovered_m2"], n["in_zone_m2"], delta=n["in_zone_m2"] * 0.02)
        self.assertLess(r["uncovered_unparcelled_m2"], 1.0)
        self.assertEqual(r["neighbors"]["S"]["in_zone_m2"], 0)

    def test_rotated_strip_still_measured(self):
        # A diagonal 75-ft strip: a count-based sample grid can step over it, scanlines cannot.
        import math
        c, s = math.cos(math.radians(37)), math.sin(math.radians(37))
        rot = lambda polys: [[[(x * c - y * s, x * s + y * c) for x, y in r] for r in rs] for rs in polys]
        r = P.overlap_core(rot(self.zone), {"A": rot(self.app["A"])}, {"N": rot(self.nb["N"])},
                           edge_m=30 * FT, step_m=3 * FT)
        n = r["neighbors"]["N"]
        self.assertAlmostEqual(n["in_zone_m2"] * P.FT_PER_M ** 2, 3000 * 75, delta=3000 * 75 * 0.02)

    def test_internal_lot_line_not_counted(self):
        # Split the applicant into two parcels: their shared line must not count as outer boundary.
        app = {"A1": [rect(0, -200 * FT, 1500 * FT, 925 * FT)], "A2": [rect(1500 * FT, -200 * FT, 3000 * FT, 925 * FT)]}
        one = P.overlap_core(self.zone, self.app, self.nb, step_m=3 * FT)["outer_boundary_m"]
        two = P.overlap_core(self.zone, app, self.nb, step_m=3 * FT)["outer_boundary_m"]
        self.assertAlmostEqual(one, two, delta=10 * FT)

    def test_hole_is_not_inside(self):
        zone = [rect(0, 0, 1000 * FT, 1000 * FT) + [[(400 * FT, 400 * FT), (600 * FT, 400 * FT),
                                                    (600 * FT, 600 * FT), (400 * FT, 600 * FT), (400 * FT, 400 * FT)]]]
        r = P.overlap_core(zone, {"A": [rect(0, 0, 1000 * FT, 1000 * FT)]}, {}, step_m=2 * FT)
        self.assertAlmostEqual(r["zone_m2"] * P.FT_PER_M ** 2, 1000 * 1000 - 200 * 200, delta=4000)


class WholeLotInside(unittest.TestCase):
    """A 5-acre lot inside the zone, across a 40-ft road from the applicant: no shared edge at 30 ft."""

    def test_flagged_first(self):
        d = tempfile.mkdtemp()
        lon0, lat0 = -90.4, 29.95
        proj = P.Proj(lat0, lon0)
        to_ll = lambda x, y: [lon0 + x * FT / proj.kx, lat0 + y * FT / proj.ky]
        box = lambda x0, y0, x1, y1: [[to_ll(x0, y0), to_ll(x1, y0), to_ll(x1, y1), to_ll(x0, y1), to_ll(x0, y0)]]
        zones = {"type": "Feature", "properties": {}, "geometry": {"type": "Polygon", "coordinates": box(0, 0, 2000, 1000)}}
        feats = [("APP", box(0, 0, 2000, 500)),                 # applicant: south half
                 ("LOT", box(500, 540, 967, 1007)),             # ~5 ac, 40 ft north of the applicant
                 ("STRIP", box(1200, 480, 2000, 4000))]         # long tract reaching 20 ft into the applicant's half
        parcels = {"type": "FeatureCollection", "features": [
            {"type": "Feature", "properties": {"pin": pin, "owner": "X"}, "geometry": {"type": "Polygon", "coordinates": c}}
            for pin, c in feats]}
        for name, obj in (("z.geojson", zones), ("p.geojson", parcels)):
            with open(d + "/" + name, "w") as fh:
                json.dump(obj, fh)
        res = run_cli("overlap", "--zones", d + "/z.geojson", "--parcels-file", d + "/p.geojson", "--pins", "APP")
        top = res["neighbors"][0]
        self.assertEqual(top["pin"], "LOT")
        self.assertIsNone(top["acres_per_1000ft"])
        self.assertGreater(top["share_of_parcel_in_zones"], 0.9)
        self.assertIn("inside", top["flag"])


class Intervals(unittest.TestCase):
    def test_ops(self):
        self.assertEqual(P.iv_union([[(0, 2)], [(1, 3), (5, 6)]]), [(0, 3), (5, 6)])
        self.assertEqual(P.iv_intersect([(0, 3), (5, 6)], [(2, 5.5)]), [(2, 3), (5, 5.5)])
        self.assertEqual(P.iv_subtract([(0, 10)], [(2, 3), (5, 6)]), [(0, 2), (3, 5), (6, 10)])


def run_cli(*argv):
    out = io.StringIO()
    old = sys.argv
    sys.argv = ["parcels.py", "--json"] + list(argv)
    try:
        with contextlib.redirect_stdout(out):
            P.main()
    finally:
        sys.argv = old
    return json.loads(out.getvalue())


class Esperanza(unittest.TestCase):
    """Regression on a 2026 St. Charles rezoning: one neighbouring tract stands out from every other neighbour.

    The same measurement in shapely on EPSG:3553 gave Tract A 18.4 ac inside the zones along 13,926 ft
    of shared edge (1.32 ac per 1,000 ft), LA DOTD 0.52, everyone else 0.29 or less.
    """

    @classmethod
    def setUpClass(cls):
        cls.res = run_cli("overlap", "--zones", str(HERE / "fixtures/esperanza-zones.geojson"),
                          "--parcels-file", str(HERE / "fixtures/esperanza-parcels.geojson"),
                          "--pins", ",".join(APPLICANT))
        cls.nb = {r["pin"]: r for r in cls.res["neighbors"]}

    def test_totals(self):
        self.assertAlmostEqual(self.res["zone_acres"], 1130.6, delta=1.5)
        self.assertAlmostEqual(self.res["covered_acres"], 1106.9, delta=1.5)
        self.assertAlmostEqual(self.res["uncovered_acres"], 23.7, delta=0.5)

    def test_tract_a_stands_out(self):
        a = self.nb["10080000000A"]
        self.assertAlmostEqual(a["acres_in_zones"], 18.4, delta=0.3)
        self.assertAlmostEqual(a["shared_edge_ft"], 13926, delta=150)
        self.assertAlmostEqual(a["acres_per_1000ft"], 1.32, delta=0.03)
        self.assertEqual(self.res["neighbors"][0]["pin"], "10080000000A")
        others = [r["acres_per_1000ft"] for r in self.res["neighbors"][1:] if r["acres_per_1000ft"] is not None]
        self.assertLessEqual(max(others), 0.53)
        self.assertAlmostEqual(self.nb["LA_DOTD"]["acres_per_1000ft"], 0.52, delta=0.03)

    def test_no_names_in_fixture(self):
        with open(HERE / "fixtures/esperanza-parcels.geojson") as fh:
            owners = {f["properties"]["owner"] for f in json.load(fh)["features"]}
        self.assertEqual(owners, {"ESPERANZA (applicant)", "NEIGHBOR"})


class Guards(unittest.TestCase):
    def test_projected_zones_rejected(self):
        with tempfile.NamedTemporaryFile("w", suffix=".geojson", delete=False) as fh:
            json.dump({"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [
                [[3400000, 520000], [3401000, 520000], [3401000, 521000], [3400000, 520000]]]}}, fh)
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
            run_cli("overlap", "--zones", fh.name, "--parcels-file", str(HERE / "fixtures/esperanza-parcels.geojson"),
                    "--pins", APPLICANT[0])
        self.assertIn("EPSG:4326", err.getvalue())

    def test_lots_needs_subdivision_field(self):
        p = dict(P.REG["parishes"]["st-james"])
        self.assertNotIn("subdivision_field", p["parcels"])
        self.assertEqual(P.REG["parishes"]["st-charles"]["parcels"]["subdivision_field"], "subdivision")


if __name__ == "__main__":
    unittest.main()
