"""Offline tests for section106.py geometry and NRHP merging (no network)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import section106 as s  # noqa: E402

SQUARE = {"rings": [[[-90.01, 30.01], [-89.99, 30.01], [-89.99, 29.99], [-90.01, 29.99], [-90.01, 30.01]]]}


class Geometry(unittest.TestCase):
    def test_inside_polygon_is_zero(self):
        self.assertEqual(s.distance_mi(30.0, -90.0, SQUARE), 0.0)

    def test_outside_polygon_measures_to_edge(self):
        # 0.01 deg of latitude north of the top edge is about 0.69 mi.
        self.assertAlmostEqual(s.distance_mi(30.02, -90.0, SQUARE), 0.69, places=2)

    def test_point_distance(self):
        self.assertAlmostEqual(s.distance_mi(30.0, -90.0, {"x": -90.0, "y": 30.01}), 0.69, places=2)

    def test_no_geometry(self):
        self.assertIsNone(s.distance_mi(30.0, -90.0, None))


class Merge(unittest.TestCase):
    def feats(self):
        a = lambda **k: dict({"NRIS_Refnum": "1", "RESNAME": "X", "ResType": "building", "Is_NHL": None,
                              "STATUS": "Listed"}, **k)
        return [
            ("point", {"attributes": a(RESNAME="District, House 1"), "geometry": {"x": -90.0, "y": 30.03}}),
            ("point", {"attributes": a(RESNAME="District, House 2"), "geometry": {"x": -90.0, "y": 30.05}}),
            ("polygon", {"attributes": a(RESNAME="District", ResType="district", Is_NHL="X"), "geometry": SQUARE}),
            ("point", {"attributes": a(NRIS_Refnum="2", RESNAME="Gone", STATUS="Removed"),
                       "geometry": {"x": -90.0, "y": 30.1}}),
        ]

    def test_merges_by_refnum_keeps_nearest_and_flags(self):
        rows = s.merge_properties(30.0, -90.0, self.feats())
        self.assertEqual([r["nris_refnum"] for r in rows], ["1", "2"])
        d = rows[0]
        self.assertEqual(d["name"], "District")
        self.assertEqual(d["type"], "district")
        self.assertTrue(d["nhl"])
        self.assertEqual(d["distance_mi"], 0.0)
        self.assertEqual(sorted(d["layers"]), ["point", "polygon"])
        self.assertEqual(rows[1]["status"], "Removed")


if __name__ == "__main__":
    unittest.main()
