"""Offline tests for fisheries.py (no network)."""
import contextlib
import datetime
import gzip
import io
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import fisheries as f  # noqa: E402

SQUARE = {"rings": [[[-90.01, 30.01], [-89.99, 30.01], [-89.99, 29.99], [-90.01, 29.99], [-90.01, 30.01]]]}
PRIVATE = ("JANE Q LESSEE", "1234 PRIVATE ST", "504-555-0100", "ID99887766")


def lease(lease_no, idn, expires):
    return {"attributes": {"LEASE_NUMB": lease_no, "IDNUMBER": idn, "ACRES": 10.04, "LOCATION": "TEST BAY",
                           "PARISH": "PLAQUEMINES", "EXPIRES": expires, "NAME": PRIVATE[0], "MAILADDR": PRIVATE[1],
                           "PHONE": PRIVATE[2]}, "geometry": SQUARE}


def ms(y, m, d):
    return int((datetime.datetime(y, m, d) - datetime.datetime(1970, 1, 1)).total_seconds() * 1000)


class Geometry(unittest.TestCase):
    def test_inside_is_zero_and_edge_distance(self):
        self.assertEqual(f.distance_mi(30.0, -90.0, SQUARE), 0.0)
        self.assertAlmostEqual(f.distance_mi(30.02, -90.0, SQUARE), 0.69, places=2)

    def test_polyline_is_not_closed(self):
        # An L-shaped line: closing it would put the far point on the missing segment.
        line = {"paths": [[[-90.0, 30.0], [-90.0, 30.1], [-89.9, 30.1]]]}
        self.assertGreater(f.distance_mi(30.0, -89.9, line), 3)

    def test_no_geometry(self):
        self.assertIsNone(f.distance_mi(30.0, -90.0, None))


class Oysters(unittest.TestCase):
    def test_newest_service_by_date_in_name(self):
        names = ["OysterLease_120125", "OysterLease_032326", "OysterLease_old", "OysterLease_139926", "Prohibited"]
        self.assertEqual(f.newest_lease_service(names), ("OysterLease_032326", "2026-03-23"))
        self.assertIsNone(f.newest_lease_service(["Prohibited"]))

    def test_expired_rows_are_flagged_and_lessees_counted_once(self):
        r = f.summarize_leases(30.0, -90.0, [lease("1", "A", ms(2026, 1, 1)), lease("2", "A", ms(2030, 1, 1)),
                                             lease("3", "B", None)], "2026-12-02")
        self.assertEqual((r["leases"], r["distinct_lessees"], r["expired_but_still_shown"]), (3, 2, 1))
        self.assertEqual(r["nearest_mi"], 0.0)

    def test_no_private_field_is_requested_or_printed(self):
        asked = []

        def fake(url, params):
            asked.append(params["outFields"])
            return [lease("77", PRIVATE[3], ms(2030, 1, 1))] if url.endswith("/14") or "OysterLease" in url else []

        with mock.patch.object(f, "arcgis_query", fake), \
                mock.patch.object(f, "get_json", lambda *a, **k: {"services": [{"name": "OysterLease_032326"}]}):
            r = f.oysters_check(30.0, -90.0, 3, "2026-12-02")
        for fields in asked:
            for bad in ("NAME", "FIRSTNAME", "LASTNAME", "MAILADDR", "CITY", "ZIP", "PHONE"):
                self.assertNotIn(bad, [x for x in fields.split(",") if x != "Name"])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            f.print_oysters(r, 10)
        for secret in PRIVATE:
            self.assertNotIn(secret, out.getvalue())
            self.assertNotIn(secret, json.dumps(r))
        self.assertIn("lease 77", out.getvalue())

    def test_one_failed_part_is_not_none_found(self):
        def fake(url, params):
            if url.endswith("/12"):
                raise f.SourceError("down")
            return []

        with mock.patch.object(f, "arcgis_query", fake), \
                mock.patch.object(f, "get_json", lambda *a, **k: {"services": [{"name": "OysterLease_032326"}]}):
            r = f.oysters_check(30.0, -90.0, 3, "2026-12-02")
        self.assertEqual(r["status"], "source_failed")
        self.assertEqual(r["public_seed_grounds"]["status"], "source_failed")
        self.assertEqual(r["leases_ldwf"]["status"], "none_found")

    def test_text_output_when_one_lease_layer_fails(self):
        def fake(url, params):
            if url.endswith("/14"):
                raise f.SourceError("LDWF down")
            return [lease("77", "x", ms(2030, 1, 1))] if "OysterLease" in url else []

        with mock.patch.object(f, "arcgis_query", fake), \
                mock.patch.object(f, "get_json", lambda *a, **k: {"services": [{"name": "OysterLease_032326"}]}):
            r = f.oysters_check(30.0, -90.0, 3, "2026-12-02")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            f.print_oysters(r, 10)
        text = out.getvalue()
        self.assertIn("SOURCE FAILED, not checked (LDWF down)", text)
        self.assertIn("lease 77", text)
        self.assertEqual(text.count("SOURCE FAILED"), 1)

    def test_whole_check_failure_is_still_reported(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            f.print_oysters({"status": "source_failed", "error": "no network"}, 10)
            f.print_shellfish({"status": "source_failed", "error": "no network"})
        self.assertEqual(out.getvalue().count("SOURCE FAILED, not checked (no network)"), 2)

    def test_shellfish_text_output_when_one_part_fails(self):
        r = {"harvest_area": {"status": "source_failed", "error": "LDWF down"},
             "season_map": {"status": "found", "prohibited_here": False, "nearest_prohibited_mi": 2.0,
                            "season_line_mi": 1.0, "season_title": "November February 2027", "web_map": "abc"},
             "status": "source_failed", "open_or_closed": "not determined"}
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            f.print_shellfish(r)
        text = out.getvalue()
        self.assertIn("SOURCE FAILED, not checked (LDWF down)", text)
        self.assertIn("nearest is 2.0 mi", text)


class Season(unittest.TestCase):
    def test_window_crosses_the_year(self):
        self.assertEqual(f.season_window("November February 2027"),
                         (datetime.date(2026, 11, 1), datetime.date(2027, 2, 28)))
        self.assertEqual(f.season_window("May-August 2026"), (datetime.date(2026, 5, 1), datetime.date(2026, 8, 31)))
        self.assertIsNone(f.season_window("2025/2026 FDA review"))

    def test_next_seasons_map_posted_early_is_not_used(self):
        rows = [{"title": "November February 2027", "modified": 9, "id": "next"},
                {"title": "September October 2026", "modified": 5, "id": "now"},
                {"title": "Untitled experience 2", "modified": 99, "id": "x"}]
        self.assertEqual(f.pick_season(rows, datetime.date(2026, 10, 25))["id"], "now")
        self.assertIsNone(f.pick_season(rows, datetime.date(2027, 3, 5)))

    def test_undiscovered_season_is_a_failure_not_a_clear_result(self):
        with mock.patch.object(f, "get_json", lambda *a, **k: {"results": []}), \
                mock.patch.object(f, "arcgis_query", lambda *a, **k: []):
            r = f.shellfish_check(30.0, -90.0, datetime.date(2026, 12, 2))
        self.assertEqual(r["status"], "source_failed")
        self.assertNotIn("prohibited_here", r["season_map"])

    def test_empty_prohibited_layer_is_a_failure(self):
        wm = {"operationalLayers": [{"title": "Prohibited", "url": f.LDH + "/Prohibited/FeatureServer/0"}]}
        with mock.patch.object(f, "get_json", lambda *a, **k: wm), \
                mock.patch.object(f, "layer_meta", lambda u: {"geometryType": "esriGeometryPolygon"}), \
                mock.patch.object(f, "arcgis_query", lambda *a, **k: []):
            r = f.shellfish_check(30.0, -90.0, datetime.date(2026, 12, 2), webmap="0" * 32)
        self.assertEqual(r["season_map"]["status"], "source_failed")


class WebMap(unittest.TestCase):
    def test_hidden_layers_and_groups_are_skipped(self):
        layers = [{"title": "old", "url": "u1", "visibility": False}, {"title": "new", "url": "u2"},
                  {"title": "g", "visibility": False, "layers": [{"title": "in hidden group", "url": "u3"}]},
                  {"title": "g2", "layers": [{"title": "in shown group", "url": "u4"}]}]
        self.assertEqual([u for _, u in f.visible_layers(layers)], ["u2", "u4"])


class Advisories(unittest.TestCase):
    def test_merge_by_index_and_gulf_points_fold_into_the_polygon(self):
        poly = [{"attributes": {"GIS_Map_In": 1, "Waterbody_": "Bayou X", "Advisory_T": "Advisory"}, "geometry": SQUARE},
                {"attributes": {"GIS_Map_In": 2, "Waterbody_": "Gulf"}, "geometry": None}]
        pts = [{"attributes": {"GIS_Map_Index_1": 1, "Waterbody_Name_1": "Bayou X", "Fish_Affected": "crab"},
                "geometry": {"x": -90.0, "y": 30.0}},
               {"attributes": {"GIS_Map_Index_1": 60, "Waterbody_Name_1": "Gulf"}, "geometry": {"x": -90.0, "y": 29.0}},
               {"attributes": {"GIS_Map_Index_1": 70, "Waterbody_Name_1": "No Shape Lake"}, "geometry": None}]
        m = f.merge_advisories(30.0, -90.0, poly, pts, 3)
        self.assertEqual([r["waterbody"] for r in m["here"]], ["Bayou X"])
        self.assertEqual(m["here"][0]["fish"], "crab")
        self.assertEqual([r["waterbody"] for r in m["no_polygon"]], ["No Shape Lake"])


class Ais(unittest.TestCase):
    def body(self, **attrs):
        return {"results": [{"attributes": attrs}]}

    def test_count_class_and_nodata_stay_distinct(self):
        self.assertEqual(f.ais_value(self.body(**{"Classify.Pixel Value": "4448", "Classify.Class value": "8"})),
                         ("count", 4448))
        self.assertEqual(f.ais_value(self.body(**{"UniqueValue.Pixel Value": "9"})), ("class", "1,501+"))
        self.assertEqual(f.ais_value(self.body(**{"Classify.Pixel Value": "NoData"})), ("nodata", None))

    def test_error_body_raises(self):
        with self.assertRaises(f.SourceError):
            f.ais_value({"error": {"code": 500}})


class Landings(unittest.TestCase):
    def test_nulls_are_not_zero_and_sources_stay_apart(self):
        rows = [{"collection": "Commercial", "source": "GULFFIN", "dollars": 10.0, "pounds": None, "ts_afs_name": "OYSTER"},
                {"collection": "Commercial", "source": "EXCEPTIONS", "dollars": 5.0, "pounds": 2, "ts_afs_name": "MENHADEN"},
                {"collection": "Commercial", "source": "GULFFIN", "dollars": None, "pounds": None, "ts_afs_name": None},
                {"collection": "Recreational", "source": "MRIP", "dollars": None, "pounds": 9, "ts_afs_name": "DRUM"}]
        s = f.summarize_landings(rows)
        self.assertEqual((s["rows"], s["rows_without_dollars"]), (3, 1))
        self.assertEqual(s["dollars_by_source"], {"GULFFIN": 10, "EXCEPTIONS": 5})
        self.assertIsNone(s["top"][0]["pounds"])


class Transport(unittest.TestCase):
    def test_gzip_without_a_header_is_decoded(self):
        self.assertEqual(f.decode(gzip.compress(b'{"a": 1}')), {"a": 1})
        self.assertEqual(f.decode(b'{"a": 1}'), {"a": 1})

    def test_arcgis_error_body_is_a_failure(self):
        with mock.patch.object(f, "get_json", lambda *a, **k: {"error": {"code": 400}}):
            with self.assertRaises(f.SourceError):
                f.arcgis_query("u", {})

    def test_repeated_page_is_a_failure(self):
        page = {"features": [{"attributes": {"OBJECTID": 1}}], "exceededTransferLimit": True}
        with mock.patch.object(f, "get_json", lambda *a, **k: page):
            with self.assertRaises(f.SourceError):
                f.arcgis_query("u", {})


if __name__ == "__main__":
    unittest.main()
