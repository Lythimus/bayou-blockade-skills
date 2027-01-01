"""Offline tests: telling NOAA's satellite reports, relayed to the NRC, from people calling in."""
import contextlib
import io
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_storm import H, args, rec, run  # noqa: E402

RELAYED = [
    "// NOAA/NESDIS MPSR ISSUED FOR: ATLANTIC //\n\nPOSSIBLE, UNCONFIRMED OIL WAS OBSERVED IN SATELLITE IMAGERY.",
    "REPORT DATE: 01-06-2026\nREPORT TIME: 1436 UTC\nIMAGE DATE: 01-06-2026\nIMAGE TIME: 1206 UTC",
    "A POSSIBLE OIL ANOMALY WAS OBSERVED IN SATELLITE IMAGERY. THIS ANOMALY IS UNCONFIRMED AS OIL.",
    "MARINE POLLUTION SURVEILLANCE REPORTS ARE FOR INTERNAL GOVERNMENT USE ONLY.",
    "A POSSIBLE OIL SLICK WAS OBSERVED IN SATELLITE IMAGERY EXTENDING NORTH AND SOUTH FROM AN OIL FACILITY",
    "///NOAA POLLUTION REPORT.///SATELLITE IMAGERY REVEALED AN ANOMALY BELIEVED TO BE OIL",
    "///NOAA SATELLITE IMAGE REPORT/// OIL SHEEN WAS OBSERVED ON THE ATLANTIC OCEAN.",
    "***NEDIS OIL POLLUTION REPORT**** PLEASE NOTE THIS IMAGE WAS FROM YESTERDAY DECEMBER 14 AT 1626Z.",
    "***MARINE SURVEILLANCE REPORT*** SUSPECTED OIL ORIGINATING FROM UNKNOWN POINT SOURCE OFFSHORE",
    "REMARKS: MARINE POLLUTION REPORT SUSPECTED OIL SLICK ORIGINATING FROM THE DESTROYED PLATFORM.\nTHE ANOMALY MEASURE "
    "15 MILES LONG",
    "SUSPECTED AREA OF OIL IS OF AN UNKNOWN POINT SOURCE. EDGES OF ANOMALY ARE DARK, IRREGULAR",
    "*****MARINE POLLUTION SERVEILLANCE REPORT***** AN OIL SLICK FROM THE DESTROYED PLATFORM EXTENDED 6.6 MILES",
    "///MARINE POLLUTIONSURVEILLANCE REPORT///RECENT ANALYSIS",
    "///////MARINE POLLUTION\nSURVEILLANCE REPORT/////",
    "REPORT RECEIVED FROM NOAA EMAIL: SUNGLINT OVER THE GULF OF MEXICO ALLOWS FOR THE VIEWING OF THE OIL",
    "SATELLITE AND OBSERVATION DATE/TIME: TERRA MODIS 05/25/2017 1700Z",
    "ANOMALY 7.5 MILES LONG WAS DETECTED IN SATELLITE IMAGERY CENTERED IN EUGENE ISLAND BLOCK 277",
    "SATELLITE IMAGERY SHOWS A SLICK EXTENDING APPROXIMATELY 40 KM NE FROM THE DESTROYED PLATFORM",
    "AN AREA OF POSSIBLE OIL IS SEEN APPROXIMATELY 15 MILES SOUTHWEST OF GRAND ISLE, LA.",
    "A NARROW SLICK WAS SEEN EXTENDING SOUTHWEST FROM THE DESTROYED PLATFORM.",
]
CALLED_IN = [
    "CALLER REPORTED THAT SATELLITE IMAGERY DETECTED A SUSPECTED OIL SHEEN, AND AT 0750 THEY CONFIRMED IT WAS COMING "
    "FROM A CONCRETE BARGE AT AN OUT OF SERVICE FACILITY.",
    "10-15 GALLONS OF CRUDE OIL WAS DISCHARGED INTO BAYOU LAFOURCHE FROM A SATELLITE WELL 284.",
    "ISTOP ANOMALY REPORT RAPPORT D'ANOMALIE SIPPS ISSUED IMAGE DATE / DATE DE L'IMAGE: 10/05/2022 14:40:06 UTC",
    "CALLER IS REPORTING AN UNKNOWN SHEEN FROM AN UNKNOWN SOURCE.",
    "/// MARINE POLLUTION REPORT /// SEWER LIFT STATION WAS DISCOVERED TO BE OUT OF SERVICE",
    "CALLER STATED AN UNKNOWN SHEEN IS COMING FROM UPSTREAM. THE SHEEN WAS SEEN AS EARLY AS 04-JUL-2011",
    "TAR PATTIES ON SATELLITE BEACH COMING FROM THE ATLANTIC OCEAN.",
    "THE NOAA SHIP FAIRWEATHER DISCHARGED HYDRAULIC OIL.",
    "AN ANOMALY WAS FOUND IN THE PIPELINE DURING AN INSPECTION. OIL WAS RELEASED.",
]


def sheen(when, desc):
    r = rec(when, county="SHIP SHOAL AREA", medium="WATER", company=None, desc=desc)
    r["INCIDENT_COMMONS"][0]["TYPE_OF_INCIDENT"] = "UNKNOWN SHEEN"
    return r


class Wording(unittest.TestCase):
    def test_relayed_reports(self):
        for d in RELAYED:
            self.assertTrue(H.summarize("1", sheen("2026-01-06", d), 2026)["noaa_satellite"], d)

    def test_calls_from_people_and_canada(self):
        for d in CALLED_IN:
            self.assertFalse(H.summarize("1", sheen("2026-01-06", d), 2026)["noaa_satellite"], d)

    def test_no_description(self):
        self.assertFalse(H.summarize("1", sheen("2026-01-06", None), 2026)["noaa_satellite"])


class Download(unittest.TestCase):
    def test_missing_openpyxl_is_found_before_anything_is_downloaded(self):
        todo = [(2014, "http://x/CY14.xlsx", 1, "2024-04-18", "")]
        with mock.patch.object(H, "plan_years", return_value=todo), mock.patch.object(H, "download_year") as dl, \
                mock.patch.dict(sys.modules, {"openpyxl": None}), contextlib.redirect_stderr(io.StringIO()) as err:
            with self.assertRaises(SystemExit):
                H.ensure_years([2014], False, False)
        dl.assert_not_called()
        self.assertIn("uv run", err.getvalue())


class Counts(unittest.TestCase):
    YEAR = {"1": sheen("2026-01-06", RELAYED[0]), "2": sheen("2026-01-07", RELAYED[2]),
            "3": sheen("2026-01-08", CALLED_IN[3]), "4": rec("2026-01-09")}

    def command(self, name, fn):
        out = io.StringIO()
        with mock.patch.object(H, "ensure_years"), mock.patch.object(H, "load_year", return_value=self.YEAR), \
                mock.patch.object(H, "nrc_vintage", return_value=[]), contextlib.redirect_stdout(out):
            r = fn(args(years="2026"))
            H.show(name, r)
        return r, out.getvalue()

    def test_list_counts_and_flags_them(self):
        r, out = self.command("nrc", H.cmd_nrc)
        self.assertEqual((r["count"], r["noaa_satellite"]), (4, 2))
        self.assertEqual(out.count("[NOAA satellite report]"), 2)

    def test_summary_counts_them(self):
        r, out = self.command("nrc-summary", H.cmd_nrc_summary)
        self.assertEqual((r["noaa_satellite"], r["unknown_sheens"], r["noaa_unknown_sheens"]), (2, 3, 2))
        self.assertIn("2 of the 3 unknown sheens", out)

    def test_storm_table_sets_them_aside(self):
        y = {2020: {"1": sheen("2020-08-27", RELAYED[2]), "2": sheen("2020-08-27", CALLED_IN[3])}, 2019: {}, 2022: {}}
        t = {x["label"]: x["storm"] for x in run(y, storm="laura")[0]["table"]}
        self.assertEqual((t["All releases"], t["Without NOAA satellite"], t["Without unknown sheens"]), (2, 1, 0))


if __name__ == "__main__":
    unittest.main()
