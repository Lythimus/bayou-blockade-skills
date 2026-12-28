"""Offline tests for traffic.py: distance, missing counts, ramps, grouping and paging.

Run: python3 -B -m unittest discover -s skills/road-traffic/tests
"""
import contextlib
import importlib.util
import io
import json
import os
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("traffic", os.path.join(HERE, "..", "traffic.py"))
tr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tr)

LA, LO = 30.0, -95.0
KX, KY = tr.metres_per_degree(LA)


def seg(pts_m, oid=1, route="R1", cls=4, fac=2, aadt=1000, su=None, co=None, name=None, vt="A", state=48):
    return {"attributes": {"OBJECTID": oid, "DATA_YEAR": 2024, "STATE_ID": state, "ROUTE_ID": route,
                           "RouteName": name, "F_SYSTEM": cls, "FACILITY_TYPE": fac, "AADT": aadt,
                           "AADT_VT": vt, "AADT_SINGLE_UNIT": su, "AADT_COMBINATION": co},
            "geometry": {"paths": [[[LO + x / KX, LA + y / KY] for x, y in pts_m]]}}


def report(segs, radius=500):
    return tr.build_report(LA, LO, radius, segs)


def text(segs, radius=500):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        tr.print_report(report(segs, radius))
    return out.getvalue()


class Distance(unittest.TestCase):
    def test_metres_per_degree_match_published_wgs84_values(self):
        # NGA's length-of-a-degree table at 30 degrees: longitude 96,486 m, latitude 110,852 m
        self.assertAlmostEqual(KX, 96486, delta=2)
        self.assertAlmostEqual(KY, 110852, delta=2)

    def test_measured_to_the_line_not_to_its_vertices(self):
        f = seg([(-400, 120), (400, 120)])
        self.assertAlmostEqual(tr.distance_m(f["geometry"], LA, LO), 120, places=3)

    def test_past_the_end_measures_to_the_endpoint(self):
        f = seg([(30, 40), (300, 400)])
        self.assertAlmostEqual(tr.distance_m(f["geometry"], LA, LO), 50, places=3)

    def test_nearest_of_several_paths(self):
        g = {"paths": seg([(0, 300), (10, 300)])["geometry"]["paths"]
             + seg([(0, 90), (10, 90)])["geometry"]["paths"]}
        self.assertAlmostEqual(tr.distance_m(g, LA, LO), 90, places=3)

    def test_zero_length_segment(self):
        self.assertAlmostEqual(tr.distance_m(seg([(60, 80), (60, 80)])["geometry"], LA, LO), 100, places=3)

    def test_box_corner_outside_the_radius_is_dropped(self):
        r = report([seg([(400, 400), (450, 450)])])
        self.assertEqual(r["roads"], [])

    def test_no_geometry_is_reported_not_placed(self):
        f = seg([(0, 0), (1, 0)])
        f["geometry"] = {}
        r = report([f])
        self.assertEqual((r["roads"], r["no_geometry_segments"]), ([], 1))


class MissingCounts(unittest.TestCase):
    def test_uncounted_road_is_never_zero(self):
        r = report([seg([(0, 10), (50, 10)], aadt=None)])["roads"][0]
        self.assertIsNone(r["aadt"])
        self.assertIsNone(r["light_vehicles"])
        self.assertIn("not counted", text([seg([(0, 10), (50, 10)], aadt=None)]))

    def test_counted_road_without_truck_counts(self):
        segs = [seg([(0, 10), (50, 10)], aadt=90000)]
        r = report(segs)["roads"][0]
        self.assertEqual(r["aadt"], 90000)
        self.assertIsNone(r["trucks_and_buses"])
        self.assertIsNone(r["light_vehicles"])
        self.assertEqual(text(segs).count("not counted"), 2)

    def test_one_truck_field_missing_gives_no_total(self):
        r = report([seg([(0, 10), (50, 10)], su=30)])["roads"][0]
        self.assertEqual(r["single_unit_trucks_and_buses"], 30)
        self.assertIsNone(r["trucks_and_buses"])

    def test_real_zero_stays_zero(self):
        segs = [seg([(0, 10), (50, 10)], su=0, co=0)]
        r = report(segs)["roads"][0]
        self.assertEqual((r["trucks_and_buses"], r["light_vehicles"]), (0, 1000))
        self.assertNotIn("not counted", text(segs))

    def test_uncounted_nearest_segment_does_not_borrow_silently(self):
        segs = [seg([(0, 10), (50, 10)], aadt=None), seg([(0, 200), (50, 200)], oid=2, aadt=700)]
        r = report(segs)["roads"][0]
        self.assertIsNone(r["aadt"])
        self.assertEqual((r["aadt_min"], r["aadt_max"], r["uncounted_segments"]), (700, 700, 1))
        self.assertIn("elsewhere on this route", text(segs))


class RampsAndTypes(unittest.TestCase):
    def test_ramp_kept_apart_and_labelled(self):
        segs = [seg([(0, 20), (50, 20)], route="RAMP", cls=1, fac=4, aadt=161204),
                seg([(0, 100), (50, 100)], oid=2, route="IH45", cls=1, fac=1)]
        r = report(segs)
        self.assertEqual([x["route_id"] for x in r["roads"]], ["IH45"])
        self.assertEqual([x["route_id"] for x in r["ramps"]], ["RAMP"])
        self.assertIn("may be the adjoining freeway's", text(segs))

    def test_same_route_id_on_ramp_and_mainline_not_merged(self):
        segs = [seg([(0, 20), (50, 20)], fac=4, aadt=5), seg([(0, 100), (50, 100)], oid=2)]
        r = report(segs)
        self.assertEqual((r["roads"][0]["aadt"], r["ramps"][0]["aadt"]), (1000, 5))

    def test_opposite_side_is_tallied_not_called_uncounted(self):
        r = report([seg([(0, 20), (50, 20)], fac=6, aadt=None)])
        self.assertEqual((r["roads"], r["opposite_side_segments"]), ([], 1))

    def test_opposite_side_with_a_count_is_kept(self):
        r = report([seg([(0, 20), (50, 20)], fac=6, aadt=800)])
        self.assertEqual((len(r["roads"]), r["opposite_side_segments"]), (1, 0))

    def test_one_way_and_unknown_type(self):
        self.assertIn("one direction", report([seg([(0, 1), (9, 1)], fac=1)])["roads"][0]["direction"])
        self.assertIn("unknown", report([seg([(0, 1), (9, 1)], fac=None)])["roads"][0]["direction"])


class Grouping(unittest.TestCase):
    def test_one_row_per_route_nearest_segment_leads(self):
        segs = [seg([(0, 300), (50, 300)], oid=1, aadt=900), seg([(0, 40), (50, 40)], oid=2, aadt=700)]
        r = report(segs)["roads"]
        self.assertEqual(len(r), 1)
        self.assertEqual((r[0]["aadt"], r[0]["aadt_min"], r[0]["aadt_max"], round(r[0]["distance_m"])),
                         (700, 700, 900, 40))

    def test_blank_route_ids_are_not_merged(self):
        segs = [seg([(0, 30), (50, 30)], oid=1, route=None), seg([(0, 90), (50, 90)], oid=2, route=None)]
        self.assertEqual(len(report(segs)["roads"]), 2)

    def test_same_route_id_in_two_states_not_merged(self):
        segs = [seg([(0, 30), (50, 30)], oid=1), seg([(0, 90), (50, 90)], oid=2, state=22)]
        self.assertEqual(len(report(segs)["roads"]), 2)

    def test_identical_counts_on_different_routes_are_flagged(self):
        segs = [seg([(0, 10 * i), (50, 10 * i)], oid=i, route=f"L{i}", cls=7, aadt=55, su=4, co=3)
                for i in (1, 2, 3)]
        self.assertEqual([x["shared_count_routes"] for x in report(segs)["roads"]], [3, 3, 3])
        self.assertIn("may be an estimate", text(segs))
        self.assertNotIn("may be an estimate", text(segs[:1]))

    def test_uncounted_routes_are_not_flagged_as_identical(self):
        segs = [seg([(0, 10 * i), (50, 10 * i)], oid=i, route=f"L{i}", aadt=None) for i in (1, 2)]
        self.assertNotIn("may be an estimate", text(segs))


class Output(unittest.TestCase):
    def test_states_year_and_what_aadt_means(self):
        t = text([seg([(0, 10), (50, 10)])])
        self.assertIn("2024", t)
        self.assertIn("yearly average", t)
        self.assertIn("not a count for a given day or hour", t)

    def test_empty_result_is_not_no_traffic(self):
        self.assertIn("does not mean no traffic", text([]))


class Paging(unittest.TestCase):
    def pages(self, *pages):
        seen = []

        def q(params):
            seen.append(params["resultOffset"])
            return pages[len(seen) - 1]
        return seen, mock.patch.object(tr, "query", q)

    def test_collects_every_page(self):
        a, b, c = (seg([(0, 0), (1, 0)], oid=i) for i in (1, 2, 3))
        seen, p = self.pages({"features": [a, b], "exceededTransferLimit": True}, {"features": [c]})
        with p:
            self.assertEqual(len(tr.segments(LA, LO, 500)), 3)
        self.assertEqual(seen, [0, 2])

    def test_repeated_page_stops(self):
        a = seg([(0, 0), (1, 0)])
        page = {"features": [a], "exceededTransferLimit": True}
        seen, p = self.pages(page, page, page)
        with p, self.assertRaisesRegex(tr.SourceError, "twice"):
            tr.segments(LA, LO, 500)
        self.assertEqual(len(seen), 2)

    def test_empty_page_with_more_promised_stops(self):
        _, p = self.pages({"features": [], "exceededTransferLimit": True})
        with p, self.assertRaisesRegex(tr.SourceError, "stalled"):
            tr.segments(LA, LO, 500)

    def test_response_without_features_stops(self):
        _, p = self.pages({"count": 3})
        with p, self.assertRaisesRegex(tr.SourceError, "no feature list"):
            tr.segments(LA, LO, 500)

    def test_classes_filter_on_the_server(self):
        got = {}
        with mock.patch.object(tr, "query", lambda p: got.update(p) or {"features": []}):
            tr.segments(LA, LO, 500, [1, 2])
        self.assertEqual(got["where"], "F_SYSTEM IN (1,2)")


class Query(unittest.TestCase):
    def run_with(self, *stdout):
        results = [mock.Mock(stdout=s, stderr="", returncode=0) for s in stdout]
        return mock.patch.object(tr.subprocess, "run", side_effect=results)

    def test_retries_then_succeeds(self):
        with self.run_with('{"error":{"code":500}}', '{"features":[]}'), mock.patch.object(tr.time, "sleep"):
            self.assertEqual(tr.query({}), {"features": []})

    def test_error_after_retries(self):
        with self.run_with(*['{"error":{"code":500}}'] * tr.TRIES), mock.patch.object(tr.time, "sleep"):
            with self.assertRaisesRegex(tr.SourceError, "500"):
                tr.query({})


class Arguments(unittest.TestCase):
    def code(self, *argv):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as e:
            tr.main(list(argv))
        return e.exception.code

    def test_bad_input_refused(self):
        self.assertEqual(self.code("95", "-90"), 2)
        self.assertEqual(self.code("30", "-90", "--radius-m", "5001"), 2)
        self.assertEqual(self.code("30", "-90", "--radius-m", "nan"), 2)
        self.assertEqual(self.code("30", "-90", "--classes", "8"), 2)

    def test_default_radius_and_json(self):
        out = io.StringIO()
        with mock.patch.object(tr, "segments", return_value=[]) as s, contextlib.redirect_stdout(out):
            self.assertEqual(tr.main(["30", "-90", "--json"]), 0)
        self.assertEqual(s.call_args.args[2], 500)
        self.assertEqual(json.loads(out.getvalue())["radius_m"], 500)

    def test_source_failure_exits_5(self):
        with mock.patch.object(tr, "segments", side_effect=tr.SourceError("down")):
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(tr.main(["30", "-90"]), 5)


if __name__ == "__main__":
    unittest.main()
