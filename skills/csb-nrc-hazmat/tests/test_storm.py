"""Offline tests for nrc-storm: fake workbook years in the parsed-JSON layout, no network and no openpyxl."""
import argparse
import contextlib
import datetime as dt
import io
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import hazmat as H  # noqa: E402

D = dt.date


def rec(when, county="CALCASIEU", medium="AIR", company="ACME", desc="RELEASE", cause="UNKNOWN",
        potential="N", received=None, state="LA"):
    return {"CALLS": [{"CALLTYPE": "INC", "RESPONSIBLE_COMPANY": company,
                       "DATE_TIME_RECEIVED": (received or when) + " 12:00"}],
            "INCIDENT_COMMONS": [{"INCIDENT_DATE_TIME": when + " 10:00", "LOCATION_STATE": state,
                                  "LOCATION_COUNTY": county, "TYPE_OF_INCIDENT": "FIXED",
                                  "INCIDENT_CAUSE": cause, "POTENTIAL_FLAG": potential,
                                  "DESCRIPTION_OF_INCIDENT": desc}],
            "INCIDENT_DETAILS": [{"MEDIUM_DESC": medium}]}


def args(**kw):
    base = dict(state="LA", county=None, city=None, type=None, company=None, text=None, material=None, years=None,
                near=None, radius_km=None, include_drills=False, storm=None, landfall=None, before=2, after=11,
                reference="years", csv=None, refresh=False, yes=False, list=False)
    base.update(kw)
    return argparse.Namespace(**base)


def run(years, published="2024-04-18", **kw):
    """cmd_nrc_storm over {year: {seqnos: rec}}; asking for any other year is an error."""
    vint = [{"year": y, "published": published, "retrieved": "2026-12-24", "url": "u"} for y in years]
    with mock.patch.object(H, "ensure_years") as ens, \
            mock.patch.object(H, "load_year", side_effect=lambda y: years[y]), \
            mock.patch.object(H, "nrc_vintage", side_effect=lambda ys: [v for v in vint if v["year"] in ys]):
        out = H.cmd_nrc_storm(args(**kw))
    return out, ens


class Storms(unittest.TestCase):
    def test_name_lookup(self):
        self.assertEqual(H.find_storm("ida")["date"], D(2021, 8, 29))
        self.assertEqual(H.find_storm("Cindy 2017")["date"], D(2017, 6, 22))

    def test_repeated_name_needs_a_year(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()) as e:
            H.find_storm("cindy")
        self.assertIn("2005", e.getvalue())
        self.assertIn("2017", e.getvalue())

    def test_unknown_name_points_to_landfall(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()) as e:
            H.find_storm("harold")
        self.assertIn("--landfall", e.getvalue())

    def test_dates_are_local_not_utc(self):
        # Isaac came ashore at 0000 UTC on 29 August, the evening of the 28th in Louisiana.
        self.assertEqual(H.find_storm("isaac")["date"], D(2012, 8, 28))


class ReferenceYears(unittest.TestCase):
    def test_skips_years_that_fall_in_another_storm(self):
        refs, skipped = H.year_references(D(2021, 8, 27), D(2021, 9, 9))
        self.assertEqual([r[0].year for r in refs], [2019, 2022])
        self.assertIn("Laura", skipped[0][1])
        refs, skipped = H.year_references(D(2020, 8, 25), D(2020, 9, 7))
        self.assertEqual([r[0].year for r in refs], [2019, 2022])
        self.assertIn("Ida", skipped[0][1])

    def test_keeps_weekdays_and_length(self):
        for a, b in H.year_references(D(2020, 8, 25), D(2020, 9, 7))[0]:
            self.assertEqual(a.weekday(), D(2020, 8, 25).weekday())
            self.assertEqual((b - a).days, 13)

    def test_never_asks_for_the_future(self):
        t = H.datetime.date.today()
        refs, _ = H.year_references(t - dt.timedelta(20), t - dt.timedelta(7))
        self.assertTrue(all(r[1] < t for r in refs))
        self.assertEqual(len(refs), 1)


class SameYear(unittest.TestCase):
    def test_blocks_avoid_storms_and_stay_in_year(self):
        blocks = H.same_year_references(D(2020, 8, 25), D(2020, 9, 7), D(2020, 12, 31))
        self.assertGreater(len(blocks), 5)
        for a, b in blocks:
            self.assertEqual((a.year, b.year), (2020, 2020))
            self.assertEqual(a.weekday(), D(2020, 8, 25).weekday())
            self.assertFalse(H.storm_overlap(a, b))

    def test_stops_at_publication(self):
        blocks = H.same_year_references(D(2020, 8, 25), D(2020, 9, 7), D(2020, 6, 1))
        self.assertTrue(all(b <= D(2020, 6, 1) for _, b in blocks))


class Events(unittest.TestCase):
    def rows(self, recs):
        return [H.summarize(s, r, 2020) for s, r in recs.items()]

    def test_update_chain_is_one_event(self):
        ev, updates = H.storm_events(self.rows({
            "1285730": rec("2020-08-27", potential="Y"),
            "1286114": rec("2020-08-27", desc="UPDATE FOR NRC REPORT NUMBER 1285730."),
            "1286140": rec("2020-08-27", desc="UPDATE TO NRC REPORT #1286114")}))
        self.assertEqual((len(ev), updates), (1, 2))
        self.assertEqual(ev[0]["seqnos"], 1285730)

    def test_update_can_confirm_a_potential_release(self):
        ev, _ = H.storm_events(self.rows({
            "1285736": rec("2020-08-27", potential="Y"),
            "1286450": rec("2020-08-27", desc="UPDATE TO NRC REPORT 1285736: ACTUAL RELEASE")}))
        self.assertFalse(ev[0]["potential"])

    def test_updates_with_missing_original_still_count_once(self):
        ev, _ = H.storm_events(self.rows({
            "1300001": rec("2020-08-27", desc="UPDATE TO NRC REPORT 1299999"),
            "1300002": rec("2020-08-27", desc="UPDATE TO NRC REPORT 1299999")}))
        self.assertEqual(len(ev), 1)

    def test_self_citation_does_not_loop(self):
        ev, _ = H.storm_events(self.rows({"1300001": rec("2020-08-27", desc="UPDATE TO NRC 1300001")}))
        self.assertEqual(len(ev), 1)


class Cache(unittest.TestCase):
    def test_index_write_survives_another_process(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(H, "CACHE", d):
            real = os.replace

            def racing(src, dst):
                # Another run finishes its own write between this one's write and rename.
                stale = dst + ".part"
                if os.path.exists(stale):
                    os.remove(stale)
                real(src, dst)
            with mock.patch.object(H.os, "replace", side_effect=racing):
                H.save_index({"2020": {}})
            self.assertEqual(H.nrc_index(), {"2020": {}})


class Command(unittest.TestCase):
    def years(self, storm_n=12, ref_n=6):
        out = {}
        for y, start, n in ((2020, D(2020, 8, 27), storm_n), (2019, D(2019, 8, 29), ref_n),
                            (2022, D(2022, 8, 25), ref_n)):
            out[y] = {str(y * 1000 + i): rec((start + dt.timedelta(i % 5)).isoformat()) for i in range(n)}
        return out

    def test_counts_and_ratio(self):
        r, ens = run(self.years(), storm="laura")
        self.assertEqual(ens.call_args[0][0], [2019, 2020, 2022])
        self.assertEqual(r["window"]["start"], "2020-08-25")
        self.assertEqual(r["window"]["end"], "2020-09-07")
        row = r["table"][0]
        self.assertEqual((row["storm"], row["refs"], row["ratio"]), (12, [6, 6], 2.0))

    def test_small_reference_gets_no_ratio(self):
        r, _ = run(self.years(ref_n=2), storm="laura")
        self.assertIsNone(r["table"][0]["ratio"])

    def test_window_uses_incident_date_not_call_date(self):
        y = self.years(storm_n=0)
        y[2020] = {"1": rec("2020-08-27", received="2020-09-24"), "2": rec("2020-08-01", received="2020-08-27")}
        r, _ = run(y, storm="laura")
        self.assertEqual(r["table"][0]["storm"], 1)

    def test_storm_count_does_not_depend_on_the_reference(self):
        # A call made in 2022 about the 2020 storm is visible only when 2022 is loaded as a reference.
        y = self.years(storm_n=3)
        y[2022]["99"] = rec("2020-08-27", received="2022-01-10")
        for ref in ("years", "same-year"):
            self.assertEqual(run(y, storm="laura", reference=ref)[0]["table"][0]["storm"], 3)

    def test_potential_and_non_release_are_kept_apart(self):
        y = self.years(storm_n=3)
        y[2020].update({"8": rec("2020-08-27", potential="Y"), "9": rec("2020-08-27", medium="NON-RELEASE (N/A)")})
        r, _ = run(y, storm="laura")
        self.assertEqual(r["table"][0]["storm"], 3)
        self.assertEqual(r["window"]["potential"], 1)
        self.assertEqual(r["window"]["non_release"], 1)

    def test_offshore_split(self):
        y = self.years(storm_n=3)
        y[2020]["9"] = rec("2020-08-27", county="MISSISSIPPI CANYON AREA", medium="WATER")
        t = {x["label"]: x["storm"] for x in run(y, storm="laura")[0]["table"]}
        self.assertEqual((t["All releases"], t["In a parish"], t["Offshore or no parish given"]), (4, 3, 1))

    def test_unknown_sheens_can_be_set_aside(self):
        y = self.years(storm_n=3)
        y[2020]["9"] = rec("2020-08-27", medium="WATER")
        y[2020]["9"]["INCIDENT_COMMONS"][0]["TYPE_OF_INCIDENT"] = "UNKNOWN SHEEN"
        t = {x["label"]: x["storm"] for x in run(y, storm="laura")[0]["table"]}
        self.assertEqual((t["All releases"], t["Without unknown sheens"]), (4, 3))

    def test_no_reports_is_an_answer_not_an_error(self):
        r, _ = run(self.years(storm_n=0), storm="laura")
        self.assertEqual(r["table"][0]["storm"], 0)

    def test_filter_that_matches_nothing_anywhere_exits_3(self):
        with self.assertRaises(SystemExit) as e, contextlib.redirect_stderr(io.StringIO()):
            run(self.years(), storm="laura", company="NOSUCH")
        self.assertEqual(e.exception.code, 3)

    def test_incomplete_window_is_flagged(self):
        r, _ = run(self.years(), published="2020-09-10", storm="laura")
        self.assertTrue(any("incomplete" in w for w in r["warnings"]))

    def test_same_year_reference_reads_one_workbook(self):
        r, ens = run(self.years(), published="2024-04-18", storm="laura", reference="same-year")
        self.assertEqual(ens.call_args[0][0], [2020])
        self.assertEqual(r["table"][0]["storm"], 12)

    def test_other_state_needs_landfall(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            run({}, storm="laura", state="TX")

    def test_show_prints_the_caveat(self):
        r, _ = run(self.years(), storm="laura")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            H.show("nrc-storm", r)
        self.assertIn("2.0x", out.getvalue())
        self.assertIn("suppress", out.getvalue())


if __name__ == "__main__":
    unittest.main()
