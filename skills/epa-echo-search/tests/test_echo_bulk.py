"""Offline tests: small zips with ECHO's real column names, and canned EDMS replies."""
import contextlib
import csv
import io
import os
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import echo_bulk as E  # noqa: E402

BUILT = (2026, 10, 4, 9, 0, 0)
FAC = ["NPDES_ID", "FACILITY_UIN", "FACILITY_NAME", "CITY", "COUNTY_CODE"]
PERMIT = ["EXTERNAL_PERMIT_NMBR", "VERSION_NMBR", "PERMIT_STATUS_CODE", "MAJOR_MINOR_STATUS_FLAG",
          "ORIGINAL_ISSUE_DATE", "PERMIT_NAME"]
QNCR = ["NPDES_ID", "YEARQTR", "HLRNC", "NUME90Q", "NUMCVDT", "NUMSVCD", "NUMPSCH", "NUMD8090Q"]
INSP = ["REGISTRY_ID", "NPDES_ID", "COMP_MONITOR_TYPE_DESC", "STATE_EPA_FLAG", "ACTUAL_BEGIN_DATE",
        "ACTUAL_END_DATE"]
AFAC = ["PGM_SYS_ID", "REGISTRY_ID", "FACILITY_NAME", "CITY", "COUNTY_NAME", "STATE",
        "AIR_POLLUTANT_CLASS_DESC", "AIR_OPERATING_STATUS_CODE"]
AVIO = ["PGM_SYS_ID", "ENF_RESPONSE_POLICY_CODE", "EARLIEST_FRV_DETERM_DATE", "HPV_DAYZERO_DATE",
        "HPV_RESOLVED_DATE", "DSCV_PATHWAY_DATE", "NFTC_PATHWAY_DATE"]
AEVAL = ["PGM_SYS_ID", "STATE_EPA_FLAG", "COMP_MONITOR_TYPE_CODE", "COMP_MONITOR_TYPE_DESC", "ACTUAL_END_DATE"]


def make_zip(folder, name, members):
    with zipfile.ZipFile(os.path.join(folder, name), "w") as z:
        for member, (cols, rows) in members.items():
            buf = io.StringIO()
            w = csv.writer(buf)
            w.writerow(cols)
            w.writerows(rows)
            z.writestr(zipfile.ZipInfo(member + ".csv", BUILT), buf.getvalue())


def fac(i, reg="", county="LA089"):
    return [i, reg, "PLANT " + i, "NORCO", county]


def permit(i, status="EFF", version="1"):
    return [i, version, status, "N", "01/01/2010", "a\0b"]


def q(i, yq, code, e90=0, cs=0, sev=0, ps=0, dmr=0):
    return [i, yq, code, e90, cs, sev, ps, dmr]


class Dates(unittest.TestCase):
    def test_quarters_are_fiscal(self):
        self.assertEqual([d.isoformat() for d in E.quarter("20261")], ["2025-10-01", "2025-12-31"])
        self.assertEqual([d.isoformat() for d in E.quarter("20262")], ["2026-01-01", "2026-03-31"])
        self.assertEqual([d.isoformat() for d in E.quarter("20264")], ["2026-07-01", "2026-09-30"])

    def test_both_date_formats(self):
        self.assertEqual((E.iso("08/31/2023"), E.iso("10-24-2017"), E.iso("")), ("2023-08-31", "2017-10-24", ""))

    def test_parish_codes(self):
        self.assertEqual(len(E.PARISHES), 64)
        for name, code in (("St. Charles", 89), ("saint john", 95), ("LaSalle Parish", 59), ("desoto", 31),
                           ("Winn", 127), ("St. James", 93)):
            self.assertEqual(2 * E.parish_index(name) + 1, code, name)
        with self.assertRaises(ValueError):
            E.parish_index("Harris")


class Kinds(unittest.TestCase):
    def kinds(self, *a, **k):
        return E.quarter_kinds(dict(zip(QNCR, [str(x) for x in q("x", "20261", *a, **k)])))

    def test_carried_over_status_is_not_new_noncompliance(self):
        for code in "PQRU ":
            self.assertEqual(self.kinds(code), set(), code)

    def test_counts_and_codes(self):
        self.assertEqual(self.kinds("P", e90=2), {"limit"})
        self.assertEqual(self.kinds("D"), {"report"})
        self.assertEqual(self.kinds("N", cs=1, dmr=3), {"schedule", "report"})
        self.assertEqual(self.kinds("V"), {"unspecified"})


class Water(unittest.TestCase):
    def run_water(self, **members):
        base = {"ICIS_FACILITIES": (FAC, []), "ICIS_PERMITS": (PERMIT, []), "NPDES_QNCR_HISTORY": (QNCR, []),
                "NPDES_INSPECTIONS": (INSP, [])}
        for k, v in members.items():
            base[k] = (base[k][0], v)
        with tempfile.TemporaryDirectory() as d:
            make_zip(d, E.WATER, base)
            rows, scope = E.water([E.parish_index("St. Charles")], 5, d)
        return {r["id"]: r for r in rows}, scope

    def test_join(self):
        got, scope = self.run_water(
            ICIS_FACILITIES=[fac("LA1"), fac("LA2"), fac("LA3", "R3"), fac("LA4"), fac("LA5"), fac("LA6"),
                             fac("LA7", county="LA095")],
            # LA6's newest version is expired, whatever order the versions come in.
            ICIS_PERMITS=[permit("LA%d" % i) for i in (1, 2, 3, 4, 5, 7)]
            + [permit("LA6", "EXP", "2"), permit("LA6", "EFF", "1")],
            NPDES_QNCR_HISTORY=[q("LA1", "20253", "E", e90=1), q("LA1", "20254", "D", dmr=1), q("LA2", "20253", "V", e90=1),
                                q("LA3", "20253", "V", e90=1), q("LA4", "20253", "D", dmr=1),
                                q("LA5", "20204", "E", e90=1), q("LA6", "20253", "E", e90=1),
                                q("LA7", "20253", "E", e90=1)],
            NPDES_INSPECTIONS=[["", "LA1", "Evaluation", "S", "", "09/30/2021"],
                               ["", "LA2", "Evaluation", "S", "", "10/31/2023"],
                               # Filed under a permit outside the parish list, but the same registry ID.
                               ["R3", "LA99", "Evaluation", "E", "03/01/2024", ""]])
        self.assertEqual(set(got), {"LA1", "LA4"})
        self.assertEqual(got["LA1"]["kinds"], {"limit": 1, "report": 1})
        self.assertEqual(got["LA1"]["last_inspection"]["date"], "2021-09-30")
        self.assertFalse(got["LA1"]["reports_only"])
        self.assertTrue(got["LA4"]["reports_only"])
        self.assertIsNone(got["LA4"]["last_inspection"])
        self.assertFalse(got["LA4"]["new_permit"])
        self.assertEqual((scope["noncompliant"], scope["inactive"], scope["start"]), (4, 1, "2021-10-04"))


class Air(unittest.TestCase):
    def test_join(self):
        def f(i, status="OPR", county="St. Charles"):
            return [i, "", "PLANT " + i, "NORCO", county, "LA", "Major Emissions", status]
        with tempfile.TemporaryDirectory() as d:
            make_zip(d, E.AIR, {
                "ICIS-AIR_FACILITIES": (AFAC, [f("A1"), f("A2"), f("A3"), f("A4", "CLS"), f("A5"), f("A6")]),
                "ICIS-AIR_VIOLATION_HISTORY": (AVIO, [
                    ["A1", "HPV", "", "05-20-2024", "", "", ""], ["A2", "HPV", "", "05-20-2024", "", "", ""],
                    ["A3", "FRV", "", "", "", "", ""], ["A4", "HPV", "", "05-20-2024", "", "", ""],
                    ["A5", "HPV", "", "05-20-2010", "01-01-2012", "", ""],
                    ["A6", "HPV", "", "05-20-2010", "", "", ""]]),
                "ICIS-AIR_FCES_PCES": (AEVAL, [
                    ["A1", "E", "PFF", "PCE Off-Site", "01-02-2025"], ["A2", "S", "FOO", "FCE On-Site", "01-02-2025"]])})
            rows, scope = E.air([E.parish_index("St. Charles")], 5, d)
        self.assertEqual({r["id"] for r in rows}, {"A1", "A6"})
        self.assertIsNone(next(r for r in rows if r["id"] == "A1")["last_inspection"])
        self.assertEqual((scope["noncompliant"], scope["undated"]), (3, 1))


class Edms(unittest.TestCase):
    ROW = {"program": "water", "name": "ABITA BREWING CO LLC - ABITA SPRINGS FACILITY", "parish": "St. Tammany"}
    AI = {"data": [{"id": 31084, "name": "Abita Brewing Co LLC - Abita Springs Facility", "parish": "St. Tammany"}]}

    def check(self, ai, docs):
        def post(url, body):
            if "aiSearch" in url:
                return ai
            if isinstance(docs, Exception):
                raise docs
            return {"total": len(docs), "data": docs}
        row = dict(self.ROW)
        with mock.patch.object(E, "post", post):
            E.check_ldeq([row], "2021-10-04", "2026-12-24")
        return row

    def test_ldeq_report_overrides_echo(self):
        r = self.check(self.AI, [{"documentDate": "2022-08-11T00:00:00Z", "media": ["Surface Water"],
                                  "documentSubtype": "Inspection"}])
        self.assertEqual((r["ldeq"], r["ldeq_dates"]), ("inspected", ["2022-08-11"]))

    def test_other_media_and_lab_studies_do_not_count(self):
        r = self.check(self.AI, [
            {"documentDate": "2022-08-11", "media": ["Hazardous Waste"], "documentSubtype": "Inspection"},
            {"documentDate": "2022-09-08", "media": ["Surface Water"], "documentSubtype": None}])
        self.assertEqual(r["ldeq"], "none found")

    def test_shared_generic_words_are_not_a_match(self):
        row = {"program": "water", "name": "GOLDEN RANCH FARMS LLC - SITE 1", "parish": "Lafourche"}
        hits = {"data": [{"id": 51954, "name": "Golden Ranch Farms LLC - Golden Ranch Farms Site 1", "parish": "Lafourche"},
                         {"id": 89847, "name": "Common Facility Production Site #1", "parish": "Lafourche"}]}
        with mock.patch.object(E, "post", lambda url, body: hits):
            self.assertEqual([a for a, _ in E.find_ais(row["name"], row["parish"])], ["51954"])

    def test_wrong_parish_is_not_a_match(self):
        ai = {"data": [dict(self.AI["data"][0], parish="Caddo")]}
        self.assertEqual(self.check(ai, [])["ldeq"], "not matched")

    def test_failure_is_never_reported_as_none_found(self):
        self.assertEqual(self.check(self.AI, E.SourceError("503"))["ldeq"], "check failed")


class Commands(unittest.TestCase):
    def test_missing_zip_asks_for_a_download(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(E, "CACHE", d), \
                contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(E.main(["uninspected", "--parish", "St. Charles"]), 4)
        self.assertIn("fetch npdes_downloads.zip", err.getvalue())


if __name__ == "__main__":
    unittest.main()
