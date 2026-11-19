"""Offline tests for incident_log.py (no network)."""
import contextlib
import datetime
import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import incident_log as il  # noqa: E402

REFERENCE = os.path.join(il.PLUGIN_ROOT, "references", "complaint-routing.md")
UTC = datetime.timezone.utc


def run(argv):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        il.main(["--json"] + argv)
    return json.loads(buf.getvalue())


class RoutingMatchesReference(unittest.TestCase):
    def setUp(self):
        self.rt = il.load_routing()
        with open(REFERENCE, encoding="utf-8") as fh:
            self.ref = fh.read()

    def test_every_contact_appears_in_the_reference(self):
        missing = []
        for bid, b in self.rt["bodies"].items():
            for k in ("phones", "emails", "urls"):
                for v in b.get(k, []):
                    if v not in self.ref:
                        missing.append("%s %s %s" % (bid, k, v))
        self.assertEqual(missing, [])

    def test_types_point_at_known_bodies(self):
        for t, m in self.rt["types"].items():
            for b in m["primary"] + m.get("also", []):
                self.assertIn(b, self.rt["bodies"], t)

    def test_every_script_type_is_routed(self):
        self.assertEqual(set(il.TYPE_PHRASE), set(self.rt["types"]))

    def test_checked_date_matches_reference(self):
        self.assertIn("read %s" % self.rt["checked"], self.ref)


class Route(unittest.TestCase):
    def setUp(self):
        self.rt = il.load_routing()

    def test_odor_goes_to_the_phone_first(self):
        r = il.route(self.rt, "odor")
        self.assertEqual(r["primary"], ["ldeq-phone"])

    def test_emergency_puts_911_first(self):
        r = il.route(self.rt, "release", emergency=True)
        self.assertEqual(r["primary"][0], "911")
        self.assertTrue(r["notes"][0].startswith("Emergency"))

    def test_outside_coastal_zone_drops_ocm(self):
        r = il.route(self.rt, "fill", coastal="no")
        self.assertNotIn("ocm", r["primary"] + r["also"])

    def test_unknown_coastal_zone_adds_note(self):
        r = il.route(self.rt, "fill")
        self.assertTrue(any("Coastal Zone" in n for n in r["notes"]))

    def test_inside_coastal_zone_promotes_ocm(self):
        r = il.route(self.rt, "clearing", coastal="yes")
        self.assertIn("ocm", r["primary"])

    def test_unknown_type_falls_back_to_other(self):
        r = il.route(self.rt, "nonsense")
        self.assertEqual(r["primary"], self.rt["types"]["other"]["primary"])


class TNumbers(unittest.TestCase):
    def test_spellings(self):
        for desc in ("Incident T-230586 follow-up", "T 230586 report", "T230586", "Spill or Complaint #: T230586",
                     "INC# 230586; complaint; flaring", "Incident No. 230586"):
            self.assertEqual(il.tnums_in(desc), ["230586"], desc)

    def test_no_match_inside_words_or_longer_runs(self):
        self.assertEqual(il.tnums_in("ST230586 and T2305861"), [])

    def test_certified_mail_numbers_are_not_matches(self):
        desc = "Certified mail 7019 2305 8600 0123 4567 to facility"
        self.assertIsNone(il.match_ref(desc, "230586"))

    def test_bare_six_digits_flagged_as_bare(self):
        self.assertEqual(il.match_ref("Response to complaint 230586", "230586"), "bare")
        self.assertEqual(il.match_ref("Response to T-230586", "230586"), "tnum")

    def test_tnum_digits(self):
        self.assertEqual(il.tnum_digits("T-227093"), "227093")
        self.assertIsNone(il.tnum_digits("NRC 1234"))


class Time(unittest.TestCase):
    def test_winter_is_cst(self):
        d = il.parse_local("2025-12-21 21:45")
        self.assertEqual(il.iso(il.utc(d)), "2025-12-22T03:45+00:00")

    def test_summer_is_cdt(self):
        d = il.parse_local("2026-07-04 12:00")
        self.assertEqual(d.utcoffset(), datetime.timedelta(hours=-5))

    def test_across_the_spring_change(self):
        before = il.parse_local("2026-03-08 01:30")
        after = il.parse_local("2026-03-08 03:30")
        self.assertEqual(before.utcoffset(), datetime.timedelta(hours=-6))
        self.assertEqual(after.utcoffset(), datetime.timedelta(hours=-5))
        self.assertEqual(il.utc(after) - il.utc(before), datetime.timedelta(hours=1))

    def test_explicit_offsets(self):
        self.assertEqual(il.parse_local("2026-01-01T10:00Z").utcoffset(), datetime.timedelta(0))
        self.assertEqual(il.parse_local("2026-01-01 10:00-0500").utcoffset(), datetime.timedelta(hours=-5))

    def test_rejects_other_formats(self):
        with self.assertRaises(ValueError):
            il.parse_local("12/21/2025 9:45 PM")

    def test_iem_day2_is_exclusive(self):
        p = il.iem_params("MSY", datetime.datetime(2025, 12, 22, 2, 45, tzinfo=UTC),
                          datetime.datetime(2025, 12, 22, 4, 45, tzinfo=UTC))
        self.assertEqual((p["year1"], p["month1"], p["day1"]), (2025, 12, 22))
        self.assertEqual((p["year2"], p["month2"], p["day2"]), (2025, 12, 23))

    def test_iem_day2_rolls_over_the_year(self):
        p = il.iem_params("MSY", datetime.datetime(2025, 12, 31, 22, 0, tzinfo=UTC),
                          datetime.datetime(2025, 12, 31, 23, 0, tzinfo=UTC))
        self.assertEqual((p["year2"], p["month2"], p["day2"]), (2026, 1, 1))


class Wind(unittest.TestCase):
    def test_circular_mean_across_north(self):
        mean, spread = il.circular_mean([(350, 5), (10, 5)])
        self.assertLess(il.angdiff(mean, 0), 0.01)
        self.assertAlmostEqual(spread, 10, places=3)

    def test_calms_ignored(self):
        self.assertEqual(il.circular_mean([(None, 0), (0, 0)]), (None, None))

    def test_parse_iem_and_reading(self):
        txt = ("station,valid,drct,sknt,gust\n"
               "MSY,2025-12-22 03:53,150.00,5.00,M\n"
               "MSY,2025-12-22 04:53,140.00,4.00,M\n"
               "MSY,2025-12-23 03:53,10.00,4.00,M\n")
        start = datetime.datetime(2025, 12, 22, 3, 45, tzinfo=UTC)
        rows = il.parse_iem(txt, start - datetime.timedelta(hours=1), start + datetime.timedelta(hours=2))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["local"], "2025-12-21T21:53-06:00")
        # Source due south-east of the location: wind from ~145 carries air toward it.
        src, rcp = (29.90, -90.30), (29.95, -90.36)
        s = il.wind_summary(rows, start, src, rcp)
        self.assertEqual(s["nearest_to_start"]["drct"], 150.0)
        self.assertLessEqual(s["off_axis_deg"], 45)
        self.assertTrue(s["reading"].startswith("consistent"))

    def test_get_wind_measures_nearest_from_incident_start(self):
        txt = ("station,valid,drct,sknt,gust\n"
               "MSY,2025-12-22 02:53,0.00,0.00,M\n"
               "MSY,2025-12-22 03:53,150.00,5.00,M\n"
               "MSY,2025-12-22 04:53,190.00,5.00,M\n")
        start = datetime.datetime(2025, 12, 22, 3, 45, tzinfo=UTC)
        saved = il.asos_stations, il.http
        il.asos_stations = lambda: [("MSY", "New Orleans", 29.99, -90.25)]
        il.http = lambda *a, **k: txt
        try:
            w = il.get_wind(30.0, -90.41, start - datetime.timedelta(hours=1), start + datetime.timedelta(hours=2),
                            at=start)
        finally:
            il.asos_stations, il.http = saved
        self.assertEqual(w["nearest_to_start"]["utc"], "2025-12-22T03:53+00:00")
        self.assertEqual(w["nearest_to_start"]["drct"], 150.0)

    def test_compass(self):
        self.assertEqual(il.compass(150), "SSE")
        self.assertEqual(il.compass(355), "N")


class Sharing(unittest.TestCase):
    def test_scope_ladder(self):
        self.assertFalse(il.scope_allows("private", "campaign"))
        self.assertTrue(il.scope_allows("campaign", "campaign"))
        self.assertFalse(il.scope_allows("campaign", "agency"))
        self.assertTrue(il.scope_allows("public-anon", "public"))
        self.assertFalse(il.scope_allows("agency", "public"))
        self.assertFalse(il.scope_allows("unresolved", "campaign"))

    def test_name_visibility(self):
        self.assertTrue(il.name_visible("campaign", "campaign"))
        self.assertFalse(il.name_visible("public-anon", "agency"))
        self.assertTrue(il.name_visible("agency", "agency"))
        self.assertFalse(il.name_visible("agency", "public"))
        self.assertTrue(il.name_visible("public-named", "public"))

    def test_public_rounding(self):
        rec = {"location": {"lat": 29.987654, "lon": -90.401234, "home": True}}
        self.assertEqual(il.public_coords(rec), (29.99, -90.4))
        rec["location"]["home"] = False
        self.assertEqual(il.public_coords(rec), (29.988, -90.401))


class Evidence(unittest.TestCase):
    WIND = {"status": "ok", "station": "MSY", "station_name": "New Orleans", "station_distance_mi": 9.8,
            "nearest_to_start": {"utc": "2025-12-22T03:53+00:00", "drct": 150.0, "sknt": 5.0}}

    def test_hm_local(self):
        self.assertEqual(il.hm_local("2025-12-22T05:00"), "11:00 PM CST")
        self.assertEqual(il.hm_local("2026-07-04T17:00+00:00"), "12:00 PM CDT")

    def test_wind_sentence_in_central_time(self):
        s = il.evidence_sentences({"enrichment": {"wind": self.WIND}})[0]
        self.assertIn("from 150° (SSE) at 5 knots at 9:53 PM CST", s)

    def test_calm_is_not_a_direction(self):
        w = dict(self.WIND, nearest_to_start={"utc": "2025-12-22T02:53+00:00", "drct": 0.0, "sknt": 0.0})
        s = il.evidence_sentences({"enrichment": {"wind": w}})[0]
        self.assertIn("calm or variable", s)
        self.assertNotIn("0°", s)

    def test_airnow_rows_nearest_site_first(self):
        raw = [{"Latitude": 30.0494, "Longitude": -90.6367, "UTC": "2025-12-22T03:00", "Parameter": "OZONE",
                "Unit": "PPB", "Value": 19.0, "AQI": 18, "Category": 1, "SiteName": "Garyville"},
               {"Latitude": 30.0411, "Longitude": -90.2728, "UTC": "2025-12-22T03:00", "Parameter": "PM2.5",
                "Unit": "UG/M3", "Value": 8.1, "AQI": 45, "Category": 1, "SiteName": "Kenner"}]
        rows = il.parse_airnow(raw, 30.001, -90.414)
        self.assertEqual(rows[0]["site"], "Kenner")
        s = il.evidence_sentences({"enrichment": {"airnow": {"status": "ok", "rows": rows}}})[0]
        self.assertIn("Kenner", s)
        self.assertIn("9:00 PM CST", s)


class Barkjohn(unittest.TestCase):
    def test_low_and_high_branches(self):
        self.assertEqual(il.barkjohn(20, 50), round(0.52 * 20 - 0.086 * 50 + 5.75, 1))
        self.assertEqual(il.barkjohn(400, 50), round(0.46 * 400 + 0.000393 * 400 ** 2 + 2.97, 1))
        self.assertIsNone(il.barkjohn(None, 50))


class Exif(unittest.TestCase):
    def test_no_offset_assumes_central(self):
        p = il.parse_exiftool({"DateTimeOriginal": "2025:12:21 21:44:10", "GPSLatitude": 29.99, "GPSLongitude": -90.4})
        self.assertEqual(p["taken"], "2025-12-21 21:44:10")
        self.assertIn("assumed America/Chicago", p["taken_offset"])

    def test_offset_kept(self):
        p = il.parse_exiftool({"DateTimeOriginal": "2025:12:21 21:44:10", "OffsetTimeOriginal": "-06:00"})
        self.assertEqual(p["taken_offset"], "-06:00")


class LogCommands(unittest.TestCase):
    def setUp(self):
        self.log = tempfile.mkdtemp(prefix="incident-log-test-")
        run(["init", self.log])

    def tearDown(self):
        shutil.rmtree(self.log, ignore_errors=True)

    def new(self, *extra):
        return run(["new", "--log", self.log, "--type", "odor", "--start", "2025-12-21 21:45",
                    "--end", "2025-12-21 22:30", "--lat", "29.99", "--lon", "-90.40", "--parish", "St. Charles",
                    "--what", "Strong rotten-egg smell outside.", "--facility", "Shell Norco",
                    "--ai", "1406", "--offline"] + list(extra))["id"]

    def test_log_inside_repo_is_refused(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            run(["init", os.path.join(il.PLUGIN_ROOT, "scratch-log")])
        self.assertFalse(os.path.exists(os.path.join(il.PLUGIN_ROOT, "scratch-log")))

    def test_new_records_local_and_utc(self):
        iid = self.new()
        rec = il.load_incident(self.log, iid)
        self.assertEqual(iid, "20251221-2145-odor-1")
        self.assertEqual(rec["observed"]["start_utc"], "2025-12-22T03:45+00:00")
        self.assertEqual(rec["sharing"]["scope"], "unresolved")
        self.assertTrue(rec["observer"]["anonymous"])

    def test_draft_refused_for_private_scope(self):
        iid = self.new("--scope", "campaign")
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            run(["draft", "--log", self.log, iid, "--body", "ldeq-phone"])

    def test_draft_unresolved_scope_is_flagged(self):
        iid = self.new()
        out = run(["draft", "--log", self.log, iid, "--body", "ldeq-form"])
        t = out["text"]
        self.assertIn("DRAFT ONLY. Not filed.", t)
        self.assertIn("[Sharing scope unresolved:", t)
        self.assertIn("refuses anonymous complaints", t)
        self.assertIn("A resident observed an odor", t)
        self.assertIn("The resident asks", t)
        self.assertIn("Method 41", t)
        self.assertNotIn("Disclosure", t)
        self.assertTrue(os.path.exists(out["draft"]))

    def test_named_draft_is_first_person(self):
        iid = self.new("--scope", "agency", "--observer", "Pat Doe")
        t = run(["draft", "--log", self.log, iid, "--body", "ldeq-form"])["text"]
        self.assertIn("I observed an odor", t)
        self.assertIn("| First/Last Name | Pat Doe |", t)
        self.assertNotIn("refuses anonymous", t)

    def test_synthetic_banner_and_export_exclusion(self):
        iid = self.new("--scope", "public-anon", "--synthetic")
        t = run(["draft", "--log", self.log, iid, "--body", "ldeq-phone"])["text"]
        self.assertIn("SYNTHETIC TEST ENTRY", t)
        self.assertEqual(run(["export", "--log", self.log, "--audience", "public"])["count"], 0)
        self.assertEqual(run(["export", "--log", self.log, "--audience", "campaign"])["count"], 1)

    def test_public_export_hides_name_and_rounds(self):
        self.new("--scope", "public-anon", "--observer", "Pat Doe", "--home")
        md = run(["export", "--log", self.log, "--audience", "public"])["markdown"]
        self.assertNotIn("Pat Doe", md)
        self.assertIn("29.99, -90.4 (rounded)", md)

    def test_purpleair_draft_carries_camra(self):
        iid = self.new("--scope", "agency")
        rec = il.load_incident(self.log, iid)
        rec["enrichment"]["purpleair"] = {"status": "ok", "sensors": [
            {"distance_mi": 0.4, "peak": {"corrected": 41.2, "utc": "2025-12-22T04:10+00:00"}}]}
        il.save_incident(self.log, rec)
        t = run(["draft", "--log", self.log, iid, "--body", "ldeq-form"])["text"]
        self.assertIn("Community Air Monitoring Reliability Act", t)

    def test_adverse_wind_is_called_out(self):
        iid = self.new("--scope", "agency")
        rec = il.load_incident(self.log, iid)
        rec["enrichment"]["wind"] = dict(Evidence.WIND, mean_from=185, off_axis_deg=115, source_to_location_bearing=250,
                                         reading="not carrying air from the source toward the location")
        il.save_incident(self.log, rec)
        t = run(["draft", "--log", self.log, iid, "--body", "ldeq-phone"])["text"]
        self.assertIn("115° off the line from the source", t)

    def test_coc_sheet(self):
        iid = self.new()
        out = run(["coc", "--log", self.log, iid, "--samples", "3"])
        t = out["text"]
        self.assertIn("ldeq-lelap-labs", t)
        self.assertIn("%s-S03 |" % iid, t)
        self.assertNotIn("%s-S04" % iid, t)
        self.assertEqual(len(re.findall(r"^\| \| \| \| \| \|$", t, re.M)), 4)

    def test_photo_hash_and_verify(self):
        iid = self.new()
        photo = os.path.join(self.log, "p.bin")
        with open(photo, "wb") as fh:
            fh.write(b"not really a photo")
        out = run(["photos", "--log", self.log, iid, "--add", photo, photo])
        self.assertEqual(len(out["photos"]), 1)
        self.assertEqual(out["photos"][0]["sha256"], il.sha256(photo))
        self.assertEqual(run(["verify", "--log", self.log])["problems"], [])
        with open(photo, "ab") as fh:
            fh.write(b"!")
        self.assertEqual(run(["verify", "--log", self.log])["problems"][0]["status"], "CHANGED")

    def test_filed_reference_feeds_followup_refs(self):
        iid = self.new()
        run(["filed", "--log", self.log, iid, "--body", "ldeq-phone", "--date", "2025-12-22", "--ref", "T-227093"])
        rec = il.load_incident(self.log, iid)
        self.assertEqual(rec["filings"][0]["reference"], "T-227093")


class Edms(unittest.TestCase):
    def test_body_paging_fields(self):
        b = il.edms_body("", "2025-12-21", "2026-02-19", 500, 1000)
        self.assertEqual(b["filter"]["skip"], 1000)
        self.assertEqual(b["start"], 1000)
        self.assertEqual(b["filter"]["aiInformation"], "")
        self.assertEqual(b["refinerFilter"]["functions"], il.EDMS_FUNCS)

    def test_row_url(self):
        r = il.edms_row({"id": 1, "docIDSecured": "abc", "documentDate": "2025-12-30T00:00:00Z"})
        self.assertEqual(r["url"], "https://edms.deq.louisiana.gov/edmsv2/document/abc")
        self.assertEqual(r["date"], "2025-12-30")


if __name__ == "__main__":
    unittest.main()
