"""Offline tests for the shared reference-data schema: aqs.py and epa-webfire-reports/fenceline.js.

Run: python3 -B -m unittest discover -s skills/public-air-monitors/tests
No network. AirData rows copy the column layout of EPA's pre-generated files as observed on
2026-12-08; values are made up. Fenceline rows copy the Qlik field layout of EPA's Benzene
Fenceline Monitoring Dashboard; facility, sampler names and values are invented.
"""
import contextlib
import csv
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.join(HERE, "..")
FENCELINE = os.path.join(SKILL, "..", "epa-webfire-reports", "fenceline.js")
spec = importlib.util.spec_from_file_location("aqs", os.path.join(SKILL, "aqs.py"))
aqs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(aqs)

HOURLY_HEAD = ["State Code", "County Code", "Site Num", "Parameter Code", "POC", "Latitude", "Longitude",
               "Datum", "Parameter Name", "Date Local", "Time Local", "Date GMT", "Time GMT",
               "Sample Measurement", "Units of Measure", "MDL", "Uncertainty", "Qualifier", "Method Type",
               "Method Code", "Method Name", "State Name", "County Name", "Date of Last Change"]
DAILY_HEAD = ["State Code", "County Code", "Site Num", "Parameter Code", "POC", "Latitude", "Longitude",
              "Datum", "Parameter Name", "Sample Duration", "Pollutant Standard", "Date Local",
              "Units of Measure", "Event Type", "Observation Count", "Observation Percent",
              "Arithmetic Mean", "1st Max Value", "1st Max Hour", "AQI", "Method Code", "Method Name",
              "Local Site Name", "Address", "State Name", "County Name", "City Name", "CBSA Name",
              "Date of Last Change"]


def hourly_row(**kw):
    r = dict(zip(HOURLY_HEAD, ["22", "51", "1001", "88101", "3", "30.041238", "-90.272826", "NAD83",
                               "PM2.5 - Local Conditions", "2026-03-01", "00:00", "2026-03-01", "06:00",
                               "5.7", "Micrograms/cubic meter (LC)", "0.1", "", "", "FEM", "638",
                               "Example analyzer", "Louisiana", "Jefferson", "2026-04-23"]))
    r.update(kw)
    return r


def daily_row(**kw):
    r = dict(zip(DAILY_HEAD, ["22", "005", "0004", "45201", "1", "30.229653", "-90.965628", "NAD83",
                              "Benzene", "3 HOURS", "", "2025-01-01", "Parts per billion Carbon", "None",
                              "7", "88.0", "1.6", "2.3", "18", "", "123", "Example canister method",
                              "Example Site", "1 Example Rd", "Louisiana", "Ascension", "", "", "2026-03-17"]))
    r.update(kw)
    return r


def zip_csv(path, head, rows):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=head, quoting=csv.QUOTE_ALL)
    w.writeheader()
    for r in rows:
        w.writerow(r)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(os.path.basename(path).replace(".zip", ".csv"), buf.getvalue())


def schema_from_reference():
    with open(os.path.join(SKILL, "references", "reference-data-schema.md"), encoding="utf-8") as fh:
        text = fh.read()
    return re.findall(r"^\| \d+ \| `([a-z_]+)` \|", text, flags=re.M)


class SchemaContract(unittest.TestCase):
    def test_reference_table_matches_aqs(self):
        self.assertEqual(schema_from_reference(), aqs.SCHEMA)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_fenceline_header_identical(self):
        out = subprocess.run(["node", FENCELINE, "--print-header"], capture_output=True, text=True, check=True)
        self.assertEqual(out.stdout.strip(), ",".join(aqs.SCHEMA))

    def test_aqs_print_header(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(aqs.main(["--print-header"]), 0)
        self.assertEqual(buf.getvalue().strip(), ",".join(aqs.SCHEMA))


class AirDataNormalize(unittest.TestCase):
    def test_hourly_row(self):
        r = aqs.norm_airdata(hourly_row(), "2026-12-08")
        self.assertEqual(list(r), aqs.SCHEMA)
        self.assertEqual(r["site_id"], "22-051-1001")
        self.assertEqual(r["monitor_id"], "22-051-1001-88101-3")
        self.assertEqual(r["sample_start_local"], "2026-03-01T00:00")
        self.assertEqual(r["sample_start_utc"], "2026-03-01T06:00:00Z")
        self.assertEqual((r["duration"], r["statistic"], r["method_type"], r["mdl"]), ("1 HOUR", "sample", "FEM", "0.1"))
        self.assertEqual(r["value"], "5.7")

    def test_daily_row_keeps_unit_and_flags(self):
        r = aqs.norm_airdata(daily_row(), "2026-12-08")
        self.assertEqual(r["unit"], "Parts per billion Carbon")
        self.assertEqual((r["duration"], r["statistic"]), ("3 HOURS", "daily_mean"))
        self.assertEqual(r["sample_start_utc"], "")
        self.assertEqual(r["validity"], "obs_pct=88.0")
        self.assertEqual(r["event_type"], "None")
        self.assertEqual(json.loads(r["extra"])["first_max"], "2.3")
        self.assertEqual(r["site_name"], "Example Site")

    def test_nonnumeric_value_kept_as_text(self):
        r = aqs.norm_airdata(hourly_row(**{"Sample Measurement": ""}), "x")
        self.assertEqual((r["value"], r["value_text"]), ("", ""))

    def test_datamart_record(self):
        rec = {"state_code": "22", "county_code": "005", "site_number": "0004", "parameter_code": "45201",
               "poc": 1, "latitude": 30.229653, "longitude": -90.965628, "datum": "NAD83",
               "parameter": "Benzene", "date_local": "2025-06-01", "time_local": "06:00",
               "date_gmt": "2025-06-01", "time_gmt": "12:00", "sample_measurement": 0.9,
               "units_of_measure": "Parts per billion Carbon", "sample_duration": "3 HOURS",
               "sample_frequency": "EVERY 6TH DAY", "detection_limit": 0.08, "uncertainty": None,
               "qualifier": None, "method_type": "Non-FRM", "method": "Example", "method_code": "123",
               "date_of_last_change": "2026-01-10"}
        r = aqs.norm_datamart(rec, "2026-12-08")
        self.assertEqual(list(r), aqs.SCHEMA)
        self.assertEqual((r["site_id"], r["poc"], r["sample_start_utc"]), ("22-005-0004", "1", "2025-06-01T12:00:00Z"))
        self.assertEqual((r["value"], r["mdl"], r["uncertainty"], r["qualifier"]), ("0.9", "0.08", "", ""))


class Filters(unittest.TestCase):
    def args(self, **kw):
        base = dict(state=None, county=None, site=None, param=None, method_type=None, near=None,
                    radius_km=15.0, date_from=None, date_to=None)
        base.update(kw)
        return mock.Mock(**base)

    def test_state_param_near(self):
        keep = aqs.make_filter(self.args(state="LA", param="88101", near="30.0,-90.41", radius_km=20))
        self.assertTrue(keep(hourly_row()))
        self.assertFalse(keep(hourly_row(**{"State Code": "48"})))
        self.assertFalse(keep(hourly_row(**{"Parameter Code": "44201"})))
        self.assertFalse(aqs.make_filter(self.args(near="30.0,-90.41", radius_km=5))(hourly_row()))

    def test_county_by_name_or_code_and_dates(self):
        self.assertTrue(aqs.make_filter(self.args(county="Jefferson"))(hourly_row()))
        self.assertTrue(aqs.make_filter(self.args(county="051"))(hourly_row()))
        self.assertFalse(aqs.make_filter(self.args(date_from="2026-03-02"))(hourly_row()))
        self.assertFalse(aqs.make_filter(self.args(method_type="FRM"))(hourly_row()))

    def test_unknown_state(self):
        with self.assertRaises(ValueError):
            aqs.state_code("XX")


class Catalog(unittest.TestCase):
    PAGE = ('<TD><a href="hourly_VOCS_2025.zip">hourly_VOCS_2025.zip</a><BR>6,831,741 Rows<BR>62,652 KB'
            '<BR>As of 2026-06-25</TD><TD><a href="daily_HAPS_2026.zip">daily_HAPS_2026.zip</a><BR>9,336 Rows'
            '<BR>78 KB<BR>As of 2026-06-25</TD>')

    def test_parse(self):
        cat = aqs.parse_catalog(self.PAGE)
        self.assertEqual(cat[0], {"file": "hourly_VOCS", "year": 2025, "rows": 6831741, "kb": 62652, "as_of": "2026-06-25"})
        self.assertEqual(aqs.find_file(cat, "daily_haps", 2026)["kb"], 78)

    def test_size_guard_refuses_without_yes(self):
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(aqs, "fetch", return_value=self.PAGE.encode()) as f, \
                contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as cm:
                aqs.open_airdata("hourly_VOCS", 2025, yes=False, cache_dir=d)
            self.assertEqual(cm.exception.code, 2)
            self.assertEqual(f.call_count, 1)  # only the catalog page was read

    def test_cached_file_rows(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "daily_HAPS_2026.zip")
            zip_csv(p, DAILY_HEAD, [daily_row(), daily_row(**{"State Code": "06"})])
            with open(p + ".asof", "w") as fh:
                fh.write("2026-06-25")
            with mock.patch.object(aqs, "fetch", return_value=self.PAGE.encode()), \
                    contextlib.redirect_stderr(io.StringIO()):
                path, entry = aqs.open_airdata("daily_HAPS", 2026, yes=False, cache_dir=d)
            rows = list(aqs.iter_zip_csv(path))
            self.assertEqual(len(rows), 2)
            self.assertEqual(aqs.norm_airdata(rows[0], "x")["site_id"], "22-005-0004")


class DataMartCalls(unittest.TestCase):
    def a(self, **kw):
        base = dict(site=None, county=None, box=None, param="45201", date_from="2024-11-01", date_to="2025-02-01")
        base.update(kw)
        return mock.Mock(**base)

    def test_split_by_year(self):
        calls = aqs.datamart_calls(self.a(site="22-5-4"))
        self.assertEqual([c[1]["bdate"] + "-" + c[1]["edate"] for c in calls], ["20241101-20241231", "20250101-20250201"])
        self.assertEqual(calls[0][0], "sampleData/bySite")
        self.assertEqual((calls[0][1]["county"], calls[0][1]["site"]), ("005", "0004"))

    def test_box_and_limits(self):
        calls = aqs.datamart_calls(self.a(box="30.6,-89.9,29.8,-91.3"))
        self.assertEqual(calls[0][1]["minlat"], 29.8)
        self.assertEqual(calls[0][1]["minlon"], -91.3)
        with self.assertRaises(ValueError):
            aqs.datamart_calls(self.a(county="22-033", param="1,2,3,4,5,6"))
        with self.assertRaises(ValueError):
            aqs.datamart_calls(self.a())

    def test_missing_key_exits_2(self):
        with mock.patch.object(aqs, "credential", return_value=None), \
                contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as cm:
                aqs.main(["datamart", "--param", "45201", "--from", "2025-01-01", "--to", "2025-01-02", "--site", "22-005-0004"])
            self.assertEqual(cm.exception.code, 2)


    def test_signup_prints_epa_reply(self):
        reply = json.dumps({"Header": [{"status": "Success"}], "Data": ["You should receive a registration confirmation email"]})
        buf = io.StringIO()
        with mock.patch.object(aqs, "fetch", return_value=reply.encode()) as f, contextlib.redirect_stdout(buf):
            self.assertEqual(aqs.main(["signup", "--email", "someone@example.org"]), 0)
        self.assertIn("signup?email=someone%40example.org", f.call_args[0][0])
        self.assertIn("confirmation", buf.getvalue())


FL_FIELDS = ["Standardized_FacilityName", "FRS Site ID", "State", "SamplerName", "SamplerType", "Latitude",
             "Longitude", "PeriodStartDate", "PeriodEndDate", "BenzeneAmt", "CorrectedBenzeneAmt",
             "CorrectedBenzene_Y/N", "BdlFlag", "BdlAmt", "OutlierFlag", "SkippedFlag", "PeriodAvg",
             "AnnualAvg", "Report ID", "Submission Time", "CEDRI_ID", "ResultsComments", "SSMP_Y/N", "Status"]


def fl_row(**kw):
    r = dict(zip(FL_FIELDS, ["Example Bayou Refinery", "110000000001", "LA", "EB-01", "Regular Monitor",
                             "30.01", "-90.40", "3/28/2024", "4/11/2024", "1.72", "-", "N", "No", "0.112",
                             "No", "No", "3.63", "5.32", "1000", "2024-05-13 17:18:28", "CEDRI1", "-", "N",
                             "In WebFIRE"]))
    r.update(kw)
    return [r[f] for f in FL_FIELDS]


@unittest.skipUnless(shutil.which("node"), "node not installed")
class FencelineNormalize(unittest.TestCase):
    def run_rows(self, rows):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "raw.json")
            with open(p, "w") as fh:
                json.dump({"F": FL_FIELDS, "n": len(rows), "rows": rows}, fh)
            out = subprocess.run(["node", FENCELINE, "--normalize", p], capture_output=True, text=True, check=True)
        return list(csv.DictReader(io.StringIO(out.stdout)))

    def test_basic_row(self):
        (r,) = self.run_rows([fl_row()])
        self.assertEqual(list(r), aqs.SCHEMA)
        self.assertEqual((r["sample_start_local"], r["sample_end_local"], r["duration"]), ("2024-03-28", "2024-04-11", "14 DAY"))
        self.assertEqual((r["value"], r["unit"], r["mdl"], r["qualifier"]), ("1.72", "ug/m3", "0.112", ""))
        e = json.loads(r["extra"])
        self.assertEqual((e["period_delta_c"], e["annual_delta_c"], e["report_ids"]), ("3.63", "5.32", ["1000"]))
        self.assertNotIn("corrected_value", e)

    def test_resubmission_kept_once_from_latest_report(self):
        rows = [fl_row(), fl_row(**{"Report ID": "1200", "FRS Site ID": "110000000002", "Submission Time": "2024-08-01 09:00:00"})]
        (r,) = self.run_rows(rows)
        self.assertEqual(r["report_id"], "1200")
        self.assertEqual(json.loads(r["extra"])["report_ids"], ["1000", "1200"])

    def test_renamed_facility_same_cedri_kept_once(self):
        rows = [fl_row(), fl_row(**{"Standardized_FacilityName": "Example Bayou Terminal", "Report ID": "1300"}),
                fl_row(**{"Standardized_FacilityName": "Other Refinery", "CEDRI_ID": "CEDRI2"})]
        out = self.run_rows(rows)
        self.assertEqual(len(out), 2)  # same sampler label at another refinery is not a duplicate
        mine = [r for r in out if json.loads(r["extra"])["cedri_id"] == "CEDRI1"][0]
        self.assertEqual((mine["site_name"], mine["report_id"]), ("Example Bayou Terminal", "1300"))

    def test_bdl_outlier_and_missing_coordinates(self):
        (r,) = self.run_rows([fl_row(BenzeneAmt="< 0.119", BdlFlag="Yes", OutlierFlag="Yes", Latitude="Not provided")])
        self.assertEqual((r["value"], r["value_text"], r["qualifier"]), ("0.119", "< 0.119", "BDL"))
        self.assertEqual(r["validity"], "outlier;no_coordinates")
        self.assertEqual(r["latitude"], "")

    def test_comment_with_comma_and_newline_round_trips(self):
        (r,) = self.run_rows([fl_row(ResultsComments='Field blank > MDL, "estimated"\nsecond line')])
        self.assertEqual(json.loads(r["extra"])["comments"], 'Field blank > MDL, "estimated"\nsecond line')


if __name__ == "__main__":
    unittest.main()
