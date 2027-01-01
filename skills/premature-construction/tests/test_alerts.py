"""Offline tests for `clearing.py alerts` (OPERA DIST-ALERT status tiles from NASA GIBS). Tiles are built here."""
import contextlib
import datetime
import io
import json
import os
import struct
import sys
import tempfile
import unittest
import zlib
from unittest import mock

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, ".."))
import clearing as c  # noqa: E402

COLORS = [(18, 18, 18), (0, 85, 85), (137, 127, 78), (222, 224, 67), (0, 136, 136), (228, 135, 39), (224, 27, 7),
          (119, 119, 119), (221, 221, 221)]


def tile(rows, palette, transparent=()):
    """An 8-bit palette PNG with filter 0 on every row."""
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    trns = bytes(0 if i in transparent else 255 for i in range(len(palette)))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", len(rows[0]), len(rows), 8, 3, 0, 0, 0))
            + chunk(b"PLTE", b"".join(bytes(p) for p in palette)) + chunk(b"tRNS", trns)
            + chunk(b"IDAT", zlib.compress(b"".join(b"\x00" + bytes(r) for r in rows))) + chunk(b"IEND", b""))


DATA_PALETTE = COLORS + [(0, 0, 0)] * 247
EMPTY_PALETTE = [(0, 0, 0)] + COLORS + [(0, 0, 0)] * 246
EMPTY = tile([[0] * 512] * 512, EMPTY_PALETTE, transparent=[0] + list(range(10, 256)))


def data_tile(cls, box=None, rest=0):
    """512x512 tile holding `cls` everywhere, or only inside box (row0, row1, col0, col1)."""
    r0, r1, c0, c1 = box or (0, 512, 0, 512)
    rows = [[cls if r0 <= y < r1 and c0 <= x < c1 else rest for x in range(512)] for y in range(512)]
    return tile(rows, DATA_PALETTE, transparent=range(9, 256))


def square(name, row, col, y, x, n, role="target", ztype="forest"):
    """A zone covering exactly n x n pixels of one tile, from pixel (y, x)."""
    px = c.DIST_PX
    w, top = -180 + (col * 512 + x) * px, 90 - (row * 512 + y) * px
    e, bot = w + n * px, top - n * px
    return {"name": name, "role": role, "type": ztype, "corridor": None, "acres": 1.0,
            "geometry": {"type": "Polygon", "coordinates": [[[w, bot], [e, bot], [e, top], [w, top], [w, bot]]]}}


class Tiles(unittest.TestCase):
    def test_classes_come_from_the_official_colors(self):
        rows = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 255]]
        self.assertEqual(c.dist_classes(tile(rows, DATA_PALETTE, range(9, 256))),
                         [[0, 1, 2, 3, 4, 5, 6, 7, 8, None]])

    def test_empty_tile_with_shifted_palette_is_no_data(self):
        self.assertEqual({v for r in c.dist_classes(EMPTY) for v in r}, {None})

    def test_shifted_palette_does_not_shift_the_class(self):
        self.assertEqual(c.dist_classes(tile([[0, 6, 7]], EMPTY_PALETTE, [0])), [[None, 5, 6]])

    def test_unknown_color_is_refused(self):
        with self.assertRaises(c.SourceError):
            c.dist_classes(tile([[0]], [(1, 2, 3)]))

    def test_truecolor_png_is_refused(self):
        with self.assertRaises(c.SourceError):
            c.dist_classes(c.png_encode(1, 1, [bytearray([18, 18, 18])]))

    def test_a_reply_that_is_not_a_png_is_a_source_failure(self):
        with self.assertRaises(c.SourceError):
            c.dist_classes(b"<html>busy</html>")

    def test_a_truncated_tile_is_a_source_failure(self):
        whole = data_tile(6)
        for cut in (20, 60, len(whole) - 40):
            with self.subTest(cut=cut), self.assertRaises(c.SourceError):
                c.dist_classes(whole[:cut])


class Pixels(unittest.TestCase):
    def test_zone_covers_the_pixels_whose_centers_it_holds(self):
        px = c.dist_pixels(square("z", 427, 637, 100, 200, 3))
        self.assertEqual({k: sorted(v) for k, v in px.items()},
                         {(427, 637): [(y, x) for y in (100, 101, 102) for x in (200, 201, 202)]})

    def test_zone_across_a_tile_edge_reads_both_tiles(self):
        px = c.dist_pixels(square("z", 427, 637, 10, 510, 4))
        self.assertEqual({k: len(v) for k, v in px.items()}, {(427, 637): 8, (427, 638): 8})

    def test_known_place_lands_on_the_probed_tile(self):
        # 29.95 N, 90.40 W is St. Charles Parish.
        z = {"geometry": {"type": "Polygon", "coordinates": [[[-90.401, 29.949], [-90.399, 29.949], [-90.399, 29.951],
                                                                [-90.401, 29.951], [-90.401, 29.949]]]}}
        self.assertEqual(list(c.dist_pixels(z)), [(427, 637)])


class FirstAlert(unittest.TestCase):
    def first(self, days, total):
        return c.dist_first_alert([(d, k) for d, k in days], total)

    def test_heavy_loss_needs_ten_percent_of_the_zone(self):
        days = [("2024-01-01", {"6": 9, "0": 91}), ("2024-01-05", {"6": 7, "8": 3, "0": 90})]
        self.assertEqual(self.first(days, 100), ("2024-01-05", "heavy"))

    def test_heavy_loss_needs_nine_pixels_in_a_small_zone(self):
        self.assertIsNone(self.first([("2024-01-01", {"6": 8, "0": 12})], 20))
        self.assertEqual(self.first([("2024-01-01", {"6": 9, "0": 11})], 20), ("2024-01-01", "heavy"))

    def test_partial_loss_needs_half_the_zone(self):
        self.assertIsNone(self.first([("2024-01-01", {"3": 49, "0": 51})], 100))
        self.assertEqual(self.first([("2024-01-01", {"3": 30, "7": 15, "6": 5, "0": 50})], 100), ("2024-01-01", "any"))

    def test_the_earlier_reading_wins(self):
        days = [("2024-01-01", {"3": 60, "0": 40}), ("2024-01-05", {"6": 60, "0": 40})]
        self.assertEqual(self.first(days, 100), ("2024-01-01", "any"))

    def test_share_is_of_the_whole_zone_not_of_the_pixels_seen(self):
        self.assertIsNone(self.first([("2024-01-01", {"6": 9, "none": 191})], 200))

    def test_unconfirmed_loss_never_alerts(self):
        self.assertIsNone(self.first([("2024-01-01", {"1": 100, "2": 100, "4": 100, "5": 100})], 400))


class Cli(unittest.TestCase):
    """The site is cleared (class 6) from 2024-03-05; the control never is."""
    site = square("site", 427, 637, 100, 100, 10)
    control = square("ctl", 427, 637, 300, 300, 10, role="control")

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = d.name
        p = mock.patch.object(c, "CACHE", os.path.join(d.name, "cache"))
        p.start()
        self.addCleanup(p.stop)
        self.urls = []

    def zones(self, zones):
        path = os.path.join(self.dir, "zones.geojson")
        with open(path, "w") as fh:
            json.dump({"type": "FeatureCollection", "features": [
                {"type": "Feature", "geometry": z["geometry"],
                 "properties": {"name": z["name"], "role": z["role"], "type": z["type"]}} for z in zones]}, fh)
        return path

    def fetch(self, url, **kw):
        self.urls.append(url)
        day = url.split("/default/")[1][:10]
        if day == "2024-03-04":
            return EMPTY
        if day == "2024-03-03":
            raise c.NoTile(url)
        return self.cut if day >= "2024-03-05" else self.quiet

    quiet = data_tile(0)
    cut = data_tile(6, box=(100, 110, 100, 105))

    def run_cli(self, *extra, zones=None, fetch=None):
        out, err = io.StringIO(), io.StringIO()
        args = ["alerts", "--zones", self.zones(zones or [self.site, self.control]),
                "--from", "2024-03-01", "--to", "2024-03-07"] + list(extra)
        with mock.patch.object(c, "http_bytes", side_effect=fetch or self.fetch), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = c.main(args)
        return code, out.getvalue(), err.getvalue()

    def test_reports_the_first_day_and_both_shares(self):
        code, out, _ = self.run_cli()
        self.assertEqual(code, 0)
        self.assertIn("ALERT: confirmed heavy loss on 50% of the zone by 2024-03-05", out)
        self.assertIn("control 0%", out)

    def test_partial_loss_over_the_zone_is_reported_as_such(self):
        _, out, _ = self.run_cli(fetch=lambda url, **k: data_tile(3, box=(0, 200, 0, 512)) if "03-06" in url else self.quiet)
        self.assertIn("ALERT: confirmed loss, mostly under half the vegetation, on 100% of the zone by 2024-03-06", out)

    def test_every_run_says_to_check_by_hand(self):
        for fetch in (None, lambda url, **k: self.quiet):
            _, out, _ = self.run_cli(fetch=fetch)
            self.assertIn("UNVALIDATED", out)
            self.assertIn("Check every reading by eye", out)

    def test_an_alert_date_is_only_a_latest_date(self):
        _, out, _ = self.run_cli("--event", "2024-03-06:NOI", "--event", "2024-03-02:JD")
        self.assertIn("before NOI (2024-03-06)", out)
        self.assertIn("does not show whether the change came before or after JD (2024-03-02)", out)

    def test_alert_on_the_first_day_with_data_may_predate_the_period(self):
        _, out, _ = self.run_cli(fetch=lambda url, **k: self.cut)
        self.assertIn("already alerted on the first day read", out)

    def test_quiet_zone_is_not_called_untouched(self):
        _, out, _ = self.run_cli(fetch=lambda url, **k: self.quiet)
        self.assertIn("No confirmed alert", out)
        self.assertIn("not evidence", out)

    def test_days_without_data_are_counted_apart(self):
        _, out, _ = self.run_cli()
        self.assertIn("5 of 7 days have data", out)

    def test_control_alert_is_flagged(self):
        _, out, _ = self.run_cli(fetch=lambda url, **k: data_tile(6))
        self.assertIn("the control is alerted too", out)

    def test_failed_day_exits_2_and_is_retried(self):
        def flaky(url, **kw):
            if "2024-03-02" in url:
                raise c.SourceError("HTTP 503")
            return self.fetch(url)
        code, out, _ = self.run_cli(fetch=flaky)
        self.assertEqual(code, 2)
        self.assertIn("1 day failed", out)
        self.urls = []
        self.assertEqual(self.run_cli()[0], 0)
        self.assertEqual(len([u for u in self.urls if "2024-03-02" in u]), 1)

    def test_old_days_are_cached_and_recent_ones_are_not(self):
        self.run_cli()
        self.urls = []
        self.run_cli()
        self.assertEqual(self.urls, [])
        with mock.patch.object(c, "dist_today", return_value=datetime.date(2024, 3, 10)), \
                mock.patch.object(c, "CACHE", os.path.join(self.dir, "fresh")):
            self.run_cli()
            self.urls = []
            self.run_cli()
        self.assertEqual(len(self.urls), 7)

    def test_marsh_zone_carries_the_untested_warning(self):
        _, out, _ = self.run_cli(zones=[dict(self.site, type="marsh"), dict(self.control, type="marsh")])
        self.assertIn("marsh", out)
        self.assertIn("not tested in marsh", out)

    def test_zone_under_nine_pixels_cannot_alert_and_says_so(self):
        _, out, _ = self.run_cli(zones=[square("tiny", 427, 637, 100, 100, 2), self.control])
        self.assertIn("too small", out)

    def test_start_before_the_product_is_bad_input(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = c.main(["alerts", "--zones", self.zones([self.site]), "--from", "2022-06-01", "--to", "2023-02-01"])
        self.assertEqual(code, 3)
        self.assertIn("2023-01-01", err.getvalue())

    def test_json_report(self):
        path = os.path.join(self.dir, "r.json")
        self.run_cli("--json-out", path, "--event", "2024-03-06:NOI")
        with open(path) as fh:
            z = json.load(fh)["zones"][0]
        self.assertEqual((z["zone"], z["alerted_by"], z["pixels"]), ("site", "2024-03-05", 100))
        self.assertEqual(z["placement"], ["before NOI (2024-03-06)"])
        self.assertEqual((z["reading"], z["validation"]), ("heavy", "unvalidated"))


if __name__ == "__main__":
    unittest.main()
