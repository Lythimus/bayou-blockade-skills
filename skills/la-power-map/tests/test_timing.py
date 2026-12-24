"""Offline tests for timing.py. No network. Gift rows and report text are invented.

Run: python3 -B -m unittest discover -s skills/la-power-map/tests
"""
import datetime as dt
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import timing as T  # noqa: E402

D = dt.date
HEADER = "FilerLastName,FilerFirstName,ReportNumber,ContributorName,ContributionType,ContributionDate,ContributionAmt\n"


def export(*rows):
    fh = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8-sig")
    fh.write(HEADER + "".join(",".join('"%s"' % c for c in r) + "\n" for r in rows))
    fh.close()
    return fh.name


class Load(unittest.TestCase):
    def setUp(self):
        self.path = export(
            ("Doe", "Jane", "LA-1", "ACME CHEMICAL CO", "CONTRIB", "10/14/2015", "$5,000.00"),
            ("Doe", "Jane", "LA-2", "Acme  Chemical Co", "CONTRIB", "10/14/2015", "$5,000.00"),
            ("Doe", "Jane", "LA-3", "ACME INTERNATIONAL FINANCE", "CONTRIB", "8/7/2018", "$1,000.00"),
            ("Roe", "Rex", "LA-4", "ACME CHEMICAL CO", "OTHER", "1/2/2019", "$75.00"),
            ("Roe", "Rex", "LA-5", "Alice Acmeson", "CONTRIB", "1/2/2019", "$20.00"),
        )

    def test_same_gift_in_two_reports_counts_once(self):
        gifts, _ = T.load_gifts([self.path, self.path], r"^ACME (CHEMICAL|INTERNATIONAL)")
        self.assertEqual([(g.date, g.amount) for g in gifts], [(D(2015, 10, 14), 5000.0), (D(2018, 8, 7), 1000.0)])

    def test_repeats_inside_one_report_are_separate_gifts(self):
        row = ("Doe", "Jane", "LA-1", "ACME", "CONTRIB", "1/2/2020", "$5.00")
        path = export(row, row, row[:2] + ("LA-2",) + row[3:])
        gifts, _ = T.load_gifts([path], "^ACME$")
        self.assertEqual(len(gifts), 2)

    def test_names_left_out_are_listed(self):
        _, names = T.load_gifts([self.path], r"^ACME CHEMICAL")
        self.assertEqual(sorted(names["counted"]), ["ACME CHEMICAL CO"])
        # Only names sharing the giver's own word are worth reading; "ALICE ACMESON" is a substring accident.
        self.assertEqual(sorted(names["not counted"]), ["ACME INTERNATIONAL FINANCE"])

    def test_html_entities_are_decoded(self):
        path = export(("Owen", "Robert &quot;Bob&quot;", "LA-1", "ACME", "CONTRIB", "1/2/2020", "$5.00"))
        gifts, _ = T.load_gifts([path], "^ACME$")
        self.assertEqual(gifts[0].recipient, 'Robert "Bob" Owen')


def gift(day, amount, who="Jane Doe", report="LA-1"):
    return T.Gift(day, amount, who, report)


class Windows(unittest.TestCase):
    def test_placebo_counts_every_start_date(self):
        gifts = [gift(D(2020, 1, 10), 100.0)]
        # A 3-day window holds the gift from three start dates of the 364 that fit in 2020.
        self.assertEqual(T.placebo(gifts, 3, 100.0, D(2020, 1, 1), D(2020, 12, 31)), (3, 364))

    def test_window_ends_inclusive(self):
        gifts = [gift(D(2020, 1, 1), 1.0), gift(D(2020, 1, 3), 2.0), gift(D(2020, 1, 4), 4.0)]
        self.assertEqual(T.total(gifts, D(2020, 1, 1), D(2020, 1, 3)), (3.0, 2))

    def test_same_dates_in_other_years_survive_leap_day_and_new_year(self):
        self.assertEqual(T.shift(D(2024, 2, 29), D(2024, 3, 2), 2023), (D(2023, 2, 28), D(2023, 3, 2)))
        self.assertEqual(T.shift(D(2024, 12, 30), D(2025, 1, 2), 2020), (D(2020, 12, 30), D(2021, 1, 2)))

    def test_every_incident_gets_the_same_window(self):
        gifts = [gift(D(2020, 3, 2), 500.0)]
        incidents = [D(2020, 3, 1), D(2020, 6, 1)]
        self.assertEqual(T.after_incidents(gifts, incidents, 3, 500.0),
                         {"incidents": 2, "windows at least as large": 1, "gift days": 1,
                          "gift days in a window": 1, "share of all days in a window": 6 / 366})

    def test_incidents_outside_the_baseline_are_dropped(self):
        days = [D(1999, 1, 1), D(2016, 1, 1), D(2025, 12, 31), D(2026, 1, 1)]
        self.assertEqual(T.within(days, 2016, 2025), [D(2016, 1, 1), D(2025, 12, 31)])

    def test_window_argument(self):
        self.assertEqual(T.parse_window("report=11/19/2024:2024-11-21"),
                         ("report", D(2024, 11, 19), D(2024, 11, 21)))
        with self.assertRaises(ValueError):
            T.parse_window("report=11/21/2024:11/19/2024")


class Incidents(unittest.TestCase):
    def test_dates_from_edms_index_and_from_text(self):
        index = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        index.write('{"documents": [{"documentDate": "2024-11-19T12:00:00Z", "documentSubtype": "Incident"},'
                    '{"documentDate": "2024-11-20T12:00:00Z", "function": "Incidents - Emergency"},'
                    '{"documentDate": "2024-12-01T12:00:00Z", "documentSubtype": "DMR"}]}')
        index.close()
        self.assertEqual(T.incident_dates(index.name), [D(2024, 11, 19), D(2024, 11, 20)])
        plain = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False)
        plain.write("11/19/2024\n# note\n2024-11-20\n")
        plain.close()
        self.assertEqual(T.incident_dates(plain.name), [D(2024, 11, 19), D(2024, 11, 20)])


class Sessions(unittest.TestCase):
    def test_dates_read_from_session_page(self):
        page = ("<p>Convened on Wednesday, November 6, 2024&nbsp;&nbsp;-&nbsp;&nbsp;"
                "Final Adjournment on Friday, November 22, 2024</p>")
        self.assertEqual(T.parse_session(page), (D(2024, 11, 6), D(2024, 11, 22)))
        self.assertIsNone(T.parse_session("<p>2024 First Extraordinary Session</p>"))


REPORT = """\
                                   SCHEDULE A-1: CONTRIBUTIONS
  1. Name and Address of Contributor      2. Contributions this Reporting Period
 ACME CHEMICAL CO                         11/21/2024      $5,000.00      $5,000.00
 1 Main St
 SOMEONE ELSE
 2 Main St                                11/21/2024      $100.00        $100.00
 ANOTHER DONOR                            11/25/2024      $500.00        $500.00
 TOO LATE                                 12/30/2024      $50.00         $50.00
                                   SCHEDULE E-1: EXPENDITURES
 A CAFE                                   11/21/2024      MEAL           $ 7.43
 A VENDOR                                 11/21/2024      $15.00
"""


class Receipts(unittest.TestCase):
    def test_only_contribution_schedule_is_counted(self):
        got = T.receipts(REPORT, D(2024, 11, 18), D(2024, 11, 25))
        self.assertEqual(got, [(D(2024, 11, 21), 5000.0), (D(2024, 11, 21), 100.0), (D(2024, 11, 25), 500.0)])

    def test_report_without_a_contribution_schedule_is_unreadable(self):
        self.assertIsNone(T.receipts(re.sub("SCHEDULE A-1", "PAGE", REPORT), D(2024, 1, 1), D(2024, 12, 31)))


if __name__ == "__main__":
    unittest.main()
