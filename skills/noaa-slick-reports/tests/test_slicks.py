"""Offline tests: sample list rows and report texts in NOAA's three layouts, no network."""
import contextlib
import io
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import slicks as S  # noqa: E402

P = "/data/ocean/marinepollution/"


def row(path, issued="12-24-2026", sat="LANDSAT9", image="12-23-2026 1626 UTC", area="0.44", conf="High", erma=None):
    link = ('<td><a href="https://erma.noaa.gov/gulfofamerica/erma.html#/layers=1+5&x=%s&y=%s&z=11">ERMA</a></td>'
            % (erma[1], erma[0])) if erma else ""
    return ('<tr align="center"><td><i>%s</i></td><td>%s</td><td>GULF OF AMERICA</td><td><i>%s</i></td><td>%s</td>'
            '<td>%s</td><td><a href="%s%s">txt</a>&nbsp;|<a href="x_OIL.jpg">jpg</a></td>%s</tr>'
            % (issued, sat, image, area, conf, P, path, link))


def page(*rows):
    return "<table><tr><th>Report</th></tr>" + "".join(rows) + '<tr align="center"><td></td></tr></table>'


TXT = """REPORT DATE: 01-09-2026
REPORT TIME: 0200 UTC
REGION: GULF OF AMERICA
AREA/BLOCK: SHIP SHOAL 43
IMAGE DATE: 01-08-2026
IMAGE TIME: 2358 UTC
DATA SOURCE: RADARSAT2
MODE: ScanSAR Narrow VV
RESOLUTION: 50 meter
LOCATION: 29\u00b001'27" N/90\u00b047'28" W
AREA: 1.11 square kilometers
CONFIDENCE: Medium-High
REPORT MAP/GIS FILES: https://www.ospo.noaa.gov/products/ocean/marinepollution/
REMARKS: Possible oil was observed in satellite imagery. This anomaly is unconfirmed as oil. It was distinct from
natural seeps. This report is associated with NRC 1452005, and NRC reports #1376257 and #1376258. Winds were 15kts.

UNCERTAINTIES: A point source could not be determined.

If you would like to share any feedback about this report, contact oceanmap@noaa.gov.
"""
HTML = """<html><b>Satellite Source:</b> Sentinel 1A<br>
Mode: Interferometric Wide (IW) VV
Resolution: 5x20 meter
Image Date &amp; Time: 03-06-2018 0001 UTC
Confidence: High
Issued Date: 03-06-2018
Region: Gulf of Mexico
Location: 28\u00b056'16" N, 88\u00b058'14" W
Coverage Area: 89.25 km^2
Remarks:
Possible oil was observed. The slick emanated from the
destroyed Taylor platform site.
Uncertainties:
Low winds.
Analyst: Velasco
</html>"""


class ListPage(unittest.TestCase):
    def test_fields(self):
        r = S.parse_list(page(row("2026/20261223_1626_LANDSAT9_OIL.txt", erma=(29.1968, -89.04396))), 2026)
        self.assertEqual(len(r), 1)
        r = r[0]
        self.assertEqual(r["id"], "20261223_1626_LANDSAT9")
        self.assertEqual((r["issued"], r["image"]), ("2026-12-24", "2026-12-23 16:26"))
        self.assertEqual((r["satellite"], r["area_km2"], r["confidence"]), ("LANDSAT9", 0.44, "High"))
        self.assertEqual(r["map"], (29.1968, -89.04396))

    def test_satellite_spelling_is_one(self):
        r = S.parse_list(page(row("2018/20180306_0001_SENTINEL1A_OIL.html", sat="Sentinel 1A ")), 2018)
        self.assertEqual(r[0]["satellite"], "SENTINEL1A")

    def test_html_reports_are_not_skipped(self):
        r = S.parse_list(page(row("2018/20180306_0001_SENTINEL1A_OIL.html")), 2018)
        self.assertEqual(r[0]["id"], "20180306_0001_SENTINEL1A")
        self.assertIsNone(r[0]["map"])

    def test_mistyped_image_date_gives_way_to_the_ids(self):
        r = S.parse_list(page(row("2020/20200730_1615_PLANETSCOPE_OIL.txt", issued="07-31-2020",
                                  image="07-03-2020 1615 UTC")), 2020)[0]
        self.assertEqual((r["image"], r["image_as_written"]), ("2020-07-30 16:15", "2020-07-03 16:15"))

    def test_image_date_stands_when_the_id_does_not_fit_the_issue_date(self):
        r = S.parse_list(page(row("2020/20200130_1615_PLANETSCOPE_OIL.txt", issued="07-31-2020",
                                  image="07-30-2020 1615 UTC")), 2020)[0]
        self.assertEqual((r["image"], r["image_as_written"]), ("2020-07-30 16:15", None))

    def test_late_evening_image_a_day_off_its_id_is_left_alone(self):
        r = S.parse_list(page(row("2026/20261224_0001_LANDSAT9_OIL.txt", image="12-23-2026 2359 UTC")), 2026)[0]
        self.assertEqual((r["image"], r["image_as_written"]), ("2026-12-23 23:59", None))

    def test_9999_is_no_time(self):
        r = S.parse_list(page(row("2019/20190428_0000c_RADARSAT2_OIL.txt", issued="04-29-2019",
                                  image="04-27-2018 9999 UTC")), 2019)[0]
        self.assertEqual((r["image"], r["image_as_written"]), ("2019-04-28", "2018-04-27"))
        r.update(lat=28.9, lon=-88.9, read=True)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            S.show_row(r)
        self.assertIn("2019-04-28, time not given", out.getvalue())
        self.assertIn("2018-04-27", out.getvalue())

    def test_zero_map_point_is_no_map_point(self):
        r = S.parse_list(page(row("2024/20241221_0018_SENTINEL1A_OIL.txt", erma=(0.000257, -0.000848))), 2024)
        self.assertIsNone(r[0]["map"])

    def test_repeated_row_counts_once(self):
        x = row("2021/20211108_2350_RADARSAT2_OIL.txt")
        self.assertEqual(len(S.parse_list(page(x, x), 2021)), 1)

    def test_dated_row_without_a_link_is_an_error_not_a_gap(self):
        with self.assertRaises(S.SourceDown):
            S.parse_list("<tr><td><i>12-24-2026</i></td><td>LANDSAT9</td></tr>", 2026)


class Text(unittest.TestCase):
    def test_txt(self):
        r = S.parse_report(TXT.encode("utf8"), False)
        self.assertAlmostEqual(r["lat"], 29.02417, 4)
        self.assertAlmostEqual(r["lon"], -90.79111, 4)
        self.assertEqual((r["block"], r["text_area_km2"], r["resolution"]), ("SHIP SHOAL 43", 1.11, "50 meter"))
        self.assertTrue(r["remarks"].startswith("Possible oil") and r["remarks"].endswith("15kts."))
        self.assertEqual(r["uncertainties"], "A point source could not be determined.")
        self.assertEqual(r["nrc_cited"], [1452005, 1376257, 1376258])

    def test_cp1252(self):
        self.assertAlmostEqual(S.parse_report(TXT.encode("cp1252"), False)["lat"], 29.02417, 4)

    def test_html(self):
        r = S.parse_report(HTML.encode("cp1252"), True)
        self.assertAlmostEqual(r["lat"], 28.93778, 4)
        self.assertEqual((r["text_area_km2"], r["block"]), (89.25, None))
        self.assertTrue(r["taylor"])
        self.assertEqual(r["uncertainties"], "Low winds.")

    def test_na_block_is_none(self):
        self.assertIsNone(S.parse_report(TXT.replace("SHIP SHOAL 43", "N/A").encode(), False)["block"])

    def test_invisible_character_before_a_label(self):
        r = S.parse_report(TXT.replace("REMARKS:", "\u200bREMARKS:").encode("utf8"), False)
        self.assertTrue(r["remarks"].startswith("Possible oil"))

    def test_remarks_without_their_label(self):
        r = S.parse_report(TXT.replace("REMARKS: ", "").encode("utf8"), False)
        self.assertTrue(r["remarks"].startswith("Possible oil"))
        self.assertNotIn("http", r["remarks"])

    def test_nrc_number_given_only_under_uncertainties(self):
        r = S.parse_report(TXT.replace("could not be determined.", "may be NRC #1460480. Maps and shapefiles can be "
                                       "accessed at: x").encode("utf8"), False)
        self.assertIn(1460480, r["nrc_cited"])
        self.assertNotIn("Maps", r["uncertainties"])

    def test_source_sentence_is_quoted(self):
        r = S.parse_report(TXT.encode(), False)
        self.assertIn("distinct from natural seeps", " ".join(r["source_sentences"]))
        self.assertFalse(r["taylor"])


class Blocks(unittest.TestCase):
    def test_spellings_match(self):
        for a, b in (("SHIP SHOAL   331", "ship shoal 331"), ("MAIN PASS MP0041", "Main Pass 41"),
                     ("VERMILLION 31", "Vermilion 31"), ("Chandeleur Sound CS0054", "chandeleur sound 54"),
                     ("MISSISSIPPI CANYON 20", "MC20"), ("MISSISSIPPI CANYON 20", "MC 20"),
                     ("HIGH ISLAND A 442", "High Island A442"), ("SOUTH MARSH 160", "South Marsh Island 160")):
            self.assertTrue(S.block_match(b, a), (a, b))

    def test_number_must_match_whole(self):
        self.assertFalse(S.block_match("Ship Shoal 33", "SHIP SHOAL 331"))

    def test_area_alone_matches_every_block(self):
        self.assertTrue(S.block_match("ship shoal", "SHIP SHOAL 331"))
        self.assertFalse(S.block_match("ship shoal", "SOUTH PASS 24"))
        self.assertFalse(S.block_match("ship shoal", None))


class Search(unittest.TestCase):
    """S.search over a fake site: {path: text or None for a failed read}."""

    def run_search(self, rows, texts, years=(2026,), **kw):
        pages = {}
        for y, r in rows:
            pages.setdefault(y, []).append(r)

        def fetch(path, refresh=False):
            t = texts.get(path)
            if t is None:
                raise S.SourceDown(path + ": HTTP 502")
            return t.encode()
        a = dict(near=None, radius_km=None, block=None, start=None, end=None, refresh=False)
        a.update(kw)
        with mock.patch.object(S, "list_page", side_effect=lambda y, refresh=False: (page(*pages[y])
                                                                                     if y in pages else None)), \
                mock.patch.object(S, "report_bytes", side_effect=fetch), \
                mock.patch.object(S, "list_years", return_value=list(years)):
            return S.search(**a)

    A = "2026/20260108_2358_RADARSAT2_OIL.txt"
    B = "2026/20260109_2358_RADARSAT2_OIL.txt"

    def rows(self, *erma):
        return [(2026, row(p, image=i, erma=e)) for p, i, e in
                zip((self.A, self.B), ("01-08-2026 2358 UTC", "01-09-2026 2358 UTC"), erma)]

    def test_near_uses_written_position(self):
        r = self.run_search(self.rows((29.05, -90.79)), {P + self.A: TXT}, near=(29.0242, -90.7911), radius_km=1)
        self.assertEqual(len(r["rows"]), 1)
        self.assertLess(r["rows"][0]["distance_km"], 0.1)

    def test_near_also_uses_the_map_outline(self):
        r = self.run_search(self.rows((29.4, -90.79)), {P + self.A: TXT}, near=(29.4, -90.79), radius_km=5)
        self.assertEqual(len(r["rows"]), 1)
        self.assertGreater(r["rows"][0]["distance_km"], 40)
        self.assertLess(r["rows"][0]["map_distance_km"], 0.1)

    def test_far_report_is_left_out_without_being_read(self):
        r = self.run_search(self.rows((24.0, -83.0)), {}, near=(29.0, -90.8), radius_km=5)
        self.assertEqual((r["rows"], r["unread"]), ([], []))
        self.assertGreater(r["nearest_km"], 500)

    def test_row_without_map_point_is_read(self):
        r = self.run_search(self.rows(None), {P + self.A: TXT}, near=(29.0242, -90.7911), radius_km=1)
        self.assertEqual(len(r["rows"]), 1)

    def test_unreadable_report_is_reported(self):
        r = self.run_search(self.rows(None, (29.02, -90.79)), {P + self.B: TXT}, near=(29.0242, -90.7911), radius_km=5)
        self.assertEqual([x["id"] for x in r["unread"]], ["20260108_2358_RADARSAT2"])
        self.assertTrue(any("could not be read" in w for w in r["warnings"]))

    def test_unreadable_report_inside_the_circle_is_still_listed(self):
        r = self.run_search(self.rows((29.02, -90.79)), {}, near=(29.0242, -90.7911), radius_km=5)
        self.assertEqual(len(r["rows"]), 1)

    def test_dates_are_inclusive_and_use_the_image_date(self):
        t = {P + self.A: TXT, P + self.B: TXT}
        r = self.run_search(self.rows((29, -90), (29, -90)), t, start="2026-01-09", end="2026-01-09")
        self.assertEqual([x["id"] for x in r["rows"]], ["20260109_2358_RADARSAT2"])

    def test_block(self):
        r = self.run_search(self.rows((29, -90)), {P + self.A: TXT}, block="ship shoal 43")
        self.assertEqual(len(r["rows"]), 1)

    def test_corrected_area_is_the_lists(self):
        r = self.run_search(self.rows((29.02, -90.79)), {P + self.A: TXT}, near=(29.02, -90.79), radius_km=5)
        self.assertEqual((r["rows"][0]["area_km2"], r["rows"][0]["text_area_km2"]), (0.44, 1.11))

    def test_new_year_without_a_list_is_a_warning(self):
        r = self.run_search(self.rows((29.02, -90.79)), {P + self.A: TXT}, years=(2026, 2027), block="ship shoal 43")
        self.assertEqual(len(r["rows"]), 1)
        self.assertTrue(any("2027" in w for w in r["warnings"]))

    def test_spots_group_by_place_not_date(self):
        far = TXT.replace("29\u00b001'27\"", "28\u00b001'27\"")
        c = "2026/20260110_2358_RADARSAT2_OIL.txt"
        rows = self.rows((29.02, -90.79), (29.02, -90.79)) + [
            (2026, row(c, image="01-10-2026 2358 UTC", erma=(28.02, -90.79)))]
        r = self.run_search(rows, {P + self.A: TXT, P + self.B: TXT, P + c: far}, start="2026-01-01")
        self.assertEqual([(s["reports"], s["days"]) for s in r["spots"]], [(2, 2), (1, 1)])


class Command(unittest.TestCase):
    def main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = S.main(list(argv))
            except SystemExit as e:
                code = e.code
        return code, out.getvalue(), err.getvalue()

    def test_needs_a_filter(self):
        self.assertEqual(self.main("search")[0], 2)

    def test_positive_longitude_is_refused(self):
        code, _, err = self.main("search", "--near", "29", "90.8", "--radius-km", "5")
        self.assertEqual(code, 2)
        self.assertIn("negative", err)

    def test_near_needs_a_radius(self):
        self.assertEqual(self.main("search", "--near", "29", "-90.8")[0], 2)

    def test_before_the_first_list_is_refused(self):
        code, _, err = self.main("search", "--start", "2015-01-01", "--end", "2015-12-31")
        self.assertEqual(code, 2)
        self.assertIn("2018", err)

    def test_nothing_found_says_what_that_means(self):
        empty = {"rows": [], "spots": [], "unread": [], "warnings": [], "nearest_km": 88.0, "years": [2026],
                 "newest": "2026-12-23 16:26", "listed": 363, "retrieved": "2026-12-31"}
        with mock.patch.object(S, "search", return_value=empty):
            code, out, _ = self.main("search", "--near", "30.0", "-90.4", "--radius-km", "5")
        self.assertEqual(code, 3)
        self.assertIn("not evidence of clean water", out)
        self.assertIn("88", out)

    def test_source_down_exits_5(self):
        with mock.patch.object(S, "search", side_effect=S.SourceDown("x")):
            self.assertEqual(self.main("search", "--block", "ship shoal 43")[0], 5)


class Cache(unittest.TestCase):
    def test_stale_copy_is_used_when_the_site_is_down(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(S, "CACHE", d), \
                mock.patch.object(S, "get", side_effect=[b"one", S.SourceDown("x")]), \
                contextlib.redirect_stderr(io.StringIO()) as e:
            self.assertEqual(S.cached("a/b.txt", "u", 0), b"one")
            self.assertEqual(S.cached("a/b.txt", "u", 0), b"one")
            self.assertIn("cached copy", e.getvalue())


if __name__ == "__main__":
    unittest.main()
