"""Offline tests for clearing.py (no network). Fixtures are real Planetary Computer replies saved 2026-12-05."""
import contextlib
import datetime
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, ".."))
import clearing as c  # noqa: E402


def fx(name):
    with open(os.path.join(HERE, "fixtures", name)) as fh:
        return json.load(fh)


def stats(name):
    return fx(name)["properties"]["statistics"]


ITEMS = fx("stac_items.json")
S2 = c.scene_record("s2", ITEMS["s2"])
LS = c.scene_record("landsat", ITEMS["landsat"])
W1 = {"name": "W1", "role": "target", "geometry": fx("w1_zone.json")["geometry"]}
W1["acres"] = c.area_acres(W1["geometry"])


class Geometry(unittest.TestCase):
    def test_square_area(self):
        # 0.01 deg square at 30 N: 1113.2 m x 963.9 m = 265.1 ac.
        sq = {"type": "Polygon", "coordinates": [[[-90, 30], [-89.99, 30], [-89.99, 30.01], [-90, 30.01], [-90, 30]]]}
        self.assertAlmostEqual(c.area_acres(sq), 265.1, delta=1.0)

    def test_hole_subtracts(self):
        outer = [[-90, 30], [-89.99, 30], [-89.99, 30.01], [-90, 30.01], [-90, 30]]
        hole = [[-89.996, 30.004], [-89.994, 30.004], [-89.994, 30.006], [-89.996, 30.006], [-89.996, 30.004]]
        full = c.area_acres({"type": "Polygon", "coordinates": [outer]})
        holed = c.area_acres({"type": "Polygon", "coordinates": [outer, hole]})
        self.assertAlmostEqual(full - holed, full * 0.04, delta=0.2)

    def test_w1_traced_area(self):
        # The dossier's traced W1 measures 55.5 ac by its own method.
        self.assertAlmostEqual(W1["acres"], 55.6, delta=0.6)

    def test_load_geometry_forms(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "ra.json")
            with open(p, "w") as fh:
                json.dump({"w1": [[-90, 30], [-89.99, 30], [-89.99, 30.01]]}, fh)
            g = c.load_geometry(p + "#w1")
            self.assertEqual(g["coordinates"][0][0], g["coordinates"][0][-1])
            fc = os.path.join(d, "fc.json")
            with open(fc, "w") as fh:
                json.dump({"type": "FeatureCollection", "features": [{"type": "Feature", "geometry": g}] * 2}, fh)
            with self.assertRaises(ValueError):
                c.load_geometry(fc)
            self.assertEqual(c.load_geometry(fc + "@1")["type"], "Polygon")


class Expressions(unittest.TestCase):
    def test_s2_offset_by_baseline(self):
        self.assertEqual(S2["baseline"], "05.13")
        self.assertEqual(c.offset_dn(S2), -1000.0)
        self.assertEqual(c.offset_dn(dict(S2, baseline="02.14")), 0.0)
        self.assertEqual(c.index_expressions(S2)[0], "(B08-B04)/(B08+B04-2000.0000)")

    def test_landsat_offset_from_raster_bands(self):
        self.assertAlmostEqual(c.offset_dn(LS), -0.2 / 2.75e-05, places=3)
        self.assertTrue(c.index_expressions(LS)[0].startswith("(nir08-red)/(nir08+red-14545.45"))


class Classes(unittest.TestCase):
    def test_scl_full_swath_all_vegetation(self):
        counts = c.classify_histogram("s2", stats("s2_scl_full.json"))
        self.assertGreater(counts["veg"], 600)
        self.assertEqual(counts["cloud"], 0)

    def test_scl_edge_of_swath_is_not_coverage(self):
        row = c.summarize(S2, W1, {"classes": stats("s2_scl_edge.json"), "indices": None})
        self.assertLess(row["coverage"], 0.05)
        c.gate(row, 0.9, 0.9)
        self.assertFalse(row["usable"])
        self.assertIn("covers", row["reason"])

    def test_qa_bits(self):
        self.assertEqual(c.qa_class(5440), "veg")      # clear, low-confidence bits only
        self.assertEqual(c.qa_class(5440 | 8), "cloud")
        self.assertEqual(c.qa_class(1), "other")       # fill
        self.assertEqual(c.qa_class(1 << 7 | 1 << 6), "water")
        counts = c.classify_histogram("landsat", stats("ls_qa.json"))
        self.assertGreater(counts["veg"], 400)


class Summary(unittest.TestCase):
    def test_full_row_from_fixtures(self):
        raw = {"classes": stats("s2_scl_full.json"), "indices": stats("s2_index.json")}
        row = c.gate(c.summarize(S2, W1, raw), 0.9, 0.9)
        self.assertTrue(row["usable"], row["reason"])
        self.assertGreater(row["ndvi_mean"], 0.8)      # forest in October once the offset is right
        self.assertLess(row["ndvi_lt06"], 0.01)
        self.assertGreater(row["coverage"], 0.9)

    def test_bin_fraction(self):
        s = {"histogram": [[1, 1, 2, 0, 0, 4, 2], c.BINS]}
        self.assertAlmostEqual(c.bin_fraction(s, 0.4), 0.2)
        self.assertAlmostEqual(c.bin_fraction(s, 0.6), 0.4)

    def test_series_roundtrip(self):
        raw = {"classes": stats("s2_scl_full.json"), "indices": stats("s2_index.json")}
        row = c.gate(c.summarize(S2, W1, raw), 0.9, 0.9)
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.csv")
            c.write_series([row], p)
            back = c.read_series(p)[0]
        self.assertTrue(back["usable"])
        self.assertAlmostEqual(back["ndvi_mean"], row["ndvi_mean"])


def synth(zone_fn, control_fn, start=datetime.date(2024, 1, 5), n=70, step=12):
    """Rows for a zone and a control every `step` days; fn(date) -> (ndvi_mean, ndvi_lt06)."""
    rows = []
    for i in range(n):
        d = start + datetime.timedelta(days=step * i)
        for name, fn in (("Z", zone_fn), ("C", control_fn)):
            nd, lt = fn(d, i)
            rows.append({"date": d.isoformat(), "zone": name, "usable": True, "ndvi_mean": nd, "ndvi_lt06": lt})
    return rows


def seasonal(d, i):
    # Leaf-off swing: 0.85 in summer, 0.55 in winter, with a little scene noise.
    import math
    s = 0.70 + 0.15 * math.cos((d.timetuple().tm_yday - 200) / 365.0 * 2 * math.pi)
    jitter = ((i * 37) % 7 - 3) * 0.004
    return s + jitter, max(0.0, 0.6 - s) + abs(jitter)


class Detection(unittest.TestCase):
    def test_no_change_with_leaf_off_and_control(self):
        rows = synth(seasonal, seasonal)
        pts = c.paired(rows, "Z", "C")
        res = c.detect(pts, "C", datetime.date(2024, 12, 31))
        self.assertEqual(res["events"], [])
        self.assertGreater(res["tested"], 50)

    def test_clearing_found_and_placed_before_permit(self):
        cut = datetime.date(2025, 6, 1)

        def zone(d, i):
            nd, lt = seasonal(d, i)
            return (nd - 0.35, lt + 0.45) if d >= cut else (nd, lt)
        rows = synth(zone, seasonal)
        pts = c.paired(rows, "Z", "C")
        res = c.detect(pts, "C", datetime.date(2024, 12, 31))
        self.assertEqual(len(res["events"]), 1)
        ev = res["events"][0]
        self.assertLess(c.parse_date(ev["onset_after"]), cut)
        self.assertLessEqual(ev["onset_after"], ev["last_unflagged"])
        self.assertGreaterEqual(c.parse_date(ev["first_seen"]), cut)
        self.assertTrue(ev["ongoing"])
        where = c.place_among_events(ev, [(datetime.date(2025, 10, 8), "Corps JD"),
                                          (datetime.date(2025, 1, 1), "NOI")])
        self.assertTrue(where[0].startswith("before Corps JD"))
        self.assertTrue(where[1].startswith("after NOI"))

    def test_single_bad_scene_is_not_a_change(self):
        def zone(d, i):
            nd, lt = seasonal(d, i)
            return (nd - 0.4, lt + 0.5) if i == 50 else (nd, lt)
        pts = c.paired(synth(zone, seasonal), "Z", "C")
        self.assertEqual(c.detect(pts, "C", datetime.date(2024, 12, 31))["events"], [])

    def test_without_control_uses_same_season(self):
        # Leaf-off alone must not trip the no-control path once a year of history exists.
        pts = c.paired(synth(seasonal, seasonal, n=95), "Z", None)
        res = c.detect(pts, None, datetime.date(2026, 12, 31))
        self.assertEqual(res["events"], [])
        self.assertGreater(res["tested"], 20)

    def test_partial_departure_is_not_the_last_normal_scene(self):
        cut = datetime.date(2025, 6, 1)

        def zone(d, i):
            nd, lt = seasonal(d, i)
            if d >= cut + datetime.timedelta(days=24):
                return nd - 0.35, lt + 0.45
            if d >= cut:
                return nd - 0.07, lt + 0.10   # departing, below the flag
            return nd, lt
        ev = c.detect(c.paired(synth(zone, seasonal), "Z", "C"), "C", datetime.date(2024, 12, 31))["events"][0]
        self.assertLess(c.parse_date(ev["onset_after"]), cut)
        self.assertGreaterEqual(c.parse_date(ev["last_unflagged"]), cut)

    def test_min_detectable_binds_on_the_larger_test(self):
        pts = c.paired(synth(seasonal, seasonal), "Z", "C")
        last, when, lo, hi = c.min_detectable(pts, "C", datetime.date(2024, 12, 31), 100.0)
        # Floors alone: share 3*0.04 = 12%; mean 3*0.03/(ndvi-0.2) is 13-26% depending on season.
        self.assertGreaterEqual(lo, 12.0)
        self.assertGreater(hi, lo)

    def test_straddle_wording(self):
        ev = {"onset_after": "2025-09-01", "first_seen": "2025-10-20"}
        self.assertIn("straddling", c.place_among_events(ev, [(datetime.date(2025, 10, 8), "JD")])[0])

    def test_parse_event(self):
        self.assertEqual(c.parse_event("2026-10-07:CSW NOI: dated")[1], "CSW NOI: dated")
        with self.assertRaises(ValueError):
            c.parse_event("2026-10-07")


class Png(unittest.TestCase):
    def test_roundtrip_and_outline(self):
        w, h = 20, 10
        rows = [bytearray([10, 20, 30] * w) for _ in range(h)]
        data = c.png_encode(w, h, rows)
        w2, h2, back = c.png_decode(data)
        self.assertEqual((w2, h2), (w, h))
        self.assertEqual(back[3][:3], bytearray([10, 20, 30]))
        zone = {"name": "z", "role": "target",
                "geometry": {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]]}}
        c.outline_zones(back, w, h, [0, 0, 1, 1], [zone])
        self.assertEqual(bytes(back[0][:3]), bytes(c.PALETTE[0]))

    def test_paeth_filtered_rgba(self):
        import struct
        import zlib
        # One 2x1 RGBA row with Paeth filter: decoded pixels must equal the raw bytes when the row above is zero.
        # Paeth with no row above reduces to "left"; second pixel stores the difference from the first.
        raw = b"\x04" + bytes([1, 2, 3, 255, 4, 4, 4, 0])

        def chunk(t, d):
            return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
        png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 1, 8, 6, 0, 0, 0))
               + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))
        w, h, rows = c.png_decode(png)
        self.assertEqual(list(rows[0]), [1, 2, 3, 5, 6, 7])


class Cli(unittest.TestCase):
    def test_check_reports_no_change_on_flat_series(self):
        rows = synth(seasonal, seasonal)
        for r in rows:
            r.update({"item": "x", "platform": "p", "reason": "", "coverage": 1, "clear": 1})
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "s.csv")
            c.write_series(rows, p)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = c.main(["check", "--series", p, "--control", "C", "--event", "2025-01-15:Permit"])
        self.assertEqual(rc, 0)
        self.assertIn("No persistent change detected", out.getvalue())

    def test_source_failure_exit_code(self):
        with tempfile.TemporaryDirectory() as d:
            z = os.path.join(d, "z.geojson")
            with open(z, "w") as fh:
                json.dump({"type": "FeatureCollection", "features": [
                    {"type": "Feature", "properties": {"name": "W1"}, "geometry": W1["geometry"]}]}, fh)
            with mock.patch.object(c, "http_json", side_effect=c.SourceError("down")), \
                    contextlib.redirect_stderr(io.StringIO()):
                rc = c.main(["scenes", "--zones", z, "--from", "2026-01-01", "--to", "2026-02-01"])
        self.assertEqual(rc, 2)


class Footprint(unittest.TestCase):
    def test_zone_outside_half_swath_is_skipped_without_a_request(self):
        east_half = {"type": "Polygon", "coordinates": [[[-90.0, 29.0], [-89.0, 29.0], [-89.0, 31.0], [-90.0, 31.0],
                                                         [-90.0, 29.0]]]}
        scene = dict(S2, footprint=east_half)
        with mock.patch.object(c, "http_json") as h, mock.patch.object(c, "cache_get", return_value=None):
            raw = c.fetch_stats(scene, W1)
        h.assert_not_called()
        row = c.summarize(scene, W1, raw)
        self.assertTrue(row["reason"].startswith("zone outside"))

    def test_zone_inside_footprint(self):
        box = {"type": "Polygon", "coordinates": [[[-91, 29], [-90, 29], [-90, 31], [-91, 31], [-91, 29]]]}
        self.assertTrue(c.zone_in_footprint(W1, box))
        self.assertTrue(c.zone_in_footprint(W1, None))

    def test_edge_zone_500_becomes_no_data(self):
        # Footprint covering only the zone's east end: the service fails, and that is read as swath-edge no data.
        edge = {"type": "Polygon", "coordinates": [[[-90.415, 29.0], [-89.0, 29.0], [-89.0, 31.0], [-90.415, 31.0],
                                                    [-90.415, 29.0]]]}
        scene = dict(S2, footprint=edge)
        with mock.patch.object(c, "http_json", side_effect=c.SourceError("HTTP 500")), \
                mock.patch.object(c, "cache_get", return_value=None), mock.patch.object(c, "cache_put"):
            raw = c.fetch_stats(scene, W1)
        self.assertTrue(raw["outside"])
        with mock.patch.object(c, "http_json", side_effect=c.SourceError("HTTP 500")), \
                mock.patch.object(c, "cache_get", return_value=None), mock.patch.object(c, "cache_put"):
            with self.assertRaises(c.SourceError):
                c.fetch_stats(dict(S2, footprint=None), W1)


if __name__ == "__main__":
    unittest.main()
