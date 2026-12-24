"""Offline tests for clock.py: holiday arithmetic, counting modes, the LDEQ grouping and EPA's table.

Fixtures copy the shapes of real records: Formosa (AI 198351) and Nucor Convent (AI 157847) EDMS
documents and EPA's Louisiana timeline rows, as read on 2026-11-17.

Run: python3 -B -m unittest discover -s skills/decision-clock/tests
"""
import datetime as dt
import importlib.util
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve()
spec = importlib.util.spec_from_file_location("clock", HERE.parents[1] / "clock.py")
clock = importlib.util.module_from_spec(spec)
spec.loader.exec_module(clock)
D = dt.date


def doc(date, entered, fn, typ, sub, desc, acts=(), i=0):
    return {"documentDate": date + "T00:00:00", "entryDate": entered + "T00:00:00", "function": fn, "documentType": typ,
            "documentSubtype": sub, "description": desc, "activityNumbers": list(acts), "docIDSecured": "x%d" % i}


FORMOSA = [
    doc("2020-01-06", "2020-01-09", "Permits", "Permits", "Final Permit", "Permit No. 3154-V0; Utility 2 Plant", ["PER20150015"], 1),
    doc("2020-01-06", "2020-01-09", "Permits", "Permits", "Final Permit", "PSD-LA-812", ["PER20150001"], 2),
    doc("2020-01-06", "2020-01-09", "Permits", "Permits", None,
        "Basis for Decision and Public Comments Response Summary; Permit Nos. 3141-V0", ["PER20150001"], 3),
    doc("2020-01-07", "2020-01-10", "Permit Support Services", "Permits", "Public Notice", "PUBLIC COMMENTS", (), 4),
    doc("2020-01-15", "2020-05-13", "Permits", "Correspondence-Received", "Returned Mail",
        "Returned Notifications of Final Permit Action", ["PER20150001"], 5),
    doc("2020-01-22", "2020-05-13", "Permits", "Correspondence-Received", "Returned Mail",
        "Returned Notifications of Final Permit Action", ["PER20150001"], 6),
    doc("2020-02-19", "2020-03-12", "Legal", "Legal", "Judgment/Decision/Order",
        "Petition for Judicial Review; Service Copy; Order Signed 2/20/20; Docket No. 694029", (), 7),
]

NUCOR = [
    doc("2023-09-19", "2023-09-25", "Permits", "Permits", None, "Correspondence from EPA Regarding Proposed Permit No. 3086-V10", (), 1),
    doc("2023-09-20", "2023-09-27", "Permits", "Permits", "Final Permit", "Title V Regular Permit Renewal/Modification; 3086-V10; DRI",
        ["PER20200003"], 2),
    doc("2023-09-20", "2023-09-27", "Permits", "Permits", "Final Permit", "Response to Comment; 3086-V10", ["PER20200003"], 3),
    doc("2023-09-28", "2023-09-28", "Permits", "Permits", "Final Permit", "Affidavit of mailing.", (), 4),
    doc("2023-09-30", "2023-10-18", "Enforcement", "Reports", "DMR", "LA0123587 - 001 - A", (), 5),
]

EPA_PAGE = """<table id="datatable"><thead><tr><th>Company</th><th>Authorization Number</th><th>EPA 45 day</th>
<th>60 day</th><th>Comments</th></tr></thead><tbody>
<tr><td>Nucor Steel Louisiana - Nucor Steel Louisiana Convent DRI Facility AI 157847</td><td>3086-V10</td><td>10/2/23</td>
<td>12/4/23</td><td>EPA Received a new proposed permit on 5/5/23 and objected to that proposed permit on June 16, 2023.</td></tr>
<tr><td>Valero Refining - New Orleans LLC &nbsp;- St Charles Refinery &nbsp;AI 26003</td><td>2520-00027-V27&nbsp;</td>
<td>12/14/26</td><td>02/12/27</td><td>Significant Modification</td></tr>
<tr><td>Entergy Louisiana, LLC - Titanium Advanced Power Station AI 245286</td><td>2460-00034-V0</td><td>11/24/25</td>
<td>01/26/26 Initial Permit</td><td>Initial Permit</td></tr>
<tr><td>Air Products and Chemicals, Inc. - Clean Energy Production Facility AI 233211</td><td>0180-00231-V0</td><td></td><td></td>
<td>Initial Permit. EPA Review suspended. Public comments received.</td></tr>
<tr><td>broken row</td><td>x</td></tr>
</tbody></table><div>Last updated on November 16, 2026</div>"""


class Holidays(unittest.TestCase):
    def test_movable_feasts(self):
        self.assertEqual(clock.easter(2026), D(2026, 4, 5))
        self.assertEqual(clock.easter(2024), D(2024, 3, 31))
        h = clock.holidays(2026)
        self.assertEqual(h[D(2026, 2, 17)], "Mardi Gras")
        self.assertEqual(h[D(2026, 4, 3)], "Good Friday")
        self.assertEqual(h[D(2026, 11, 26)], "Thanksgiving")
        self.assertEqual(h[D(2026, 5, 25)], "Memorial Day")
        self.assertEqual(h[D(2026, 1, 19)], "Martin Luther King, Jr. Day")

    def test_sunday_observance_and_baton_rouge(self):
        self.assertIn(D(2022, 12, 26), clock.holidays(2022))  # Christmas 2022 was a Sunday
        self.assertNotIn(D(2027, 12, 24), clock.holidays(2027))  # Saturday Christmas: Friday only by local ordinance
        self.assertNotIn(D(2028, 1, 10), clock.holidays(2028))
        self.assertIn(D(2028, 1, 10), clock.holidays(2028, baton_rouge=True))

    def test_saturday_is_a_holiday_for_counting(self):
        self.assertTrue(clock.is_holiday(D(2026, 11, 21)))
        self.assertTrue(clock.is_holiday(D(2026, 11, 22)))
        self.assertFalse(clock.is_holiday(D(2026, 11, 23)))


class Compute(unittest.TestCase):
    def test_ldeq_plain_calendar(self):
        o = clock.compute("ldeq-appeal", D(2023, 9, 20))
        self.assertEqual((o["raw_last_day"], o["file_by"]), ("2023-10-20", "2023-10-20"))
        self.assertEqual(o["alternatives"], [])

    def test_formosa_mailing_count_matches_filing(self):
        self.assertEqual(clock.compute("ldeq-appeal", D(2020, 1, 15))["file_by"], "2020-02-14")

    def test_holiday_last_day_files_early_and_shows_rollover(self):
        o = clock.compute("cup-review", D(2026, 11, 20))
        self.assertEqual(o["raw_last_day"], "2026-12-20")
        self.assertEqual(o["file_by"], "2026-12-18")
        alts = [a["date"] for a in o["alternatives"]]
        self.assertEqual(alts, ["2026-12-21", "2027-01-06"])

    def test_d1_only_for_dce_rules(self):
        self.assertFalse(any("5059(D)(1)" in a["basis"] for a in clock.compute("ldeq-appeal", D(2026, 11, 20))["alternatives"]))
        self.assertTrue(any("5059(D)(1)" in a["basis"] for a in clock.compute("conservation-order", D(2026, 11, 20))["alternatives"]))

    def test_federal_weekend_is_warned_not_moved(self):
        o = clock.compute("titlev-order-review", D(2026, 9, 26))  # +60 = Wed 2026-11-25
        self.assertEqual(o["file_by"], "2026-11-25")
        o = clock.compute("titlev-order-review", D(2026, 9, 22))  # +60 = Sat 2026-11-21
        self.assertEqual(o["file_by"], "2026-11-21")
        self.assertTrue(o["warnings"])

    def test_no_period(self):
        o = clock.compute("rezoning", D(2026, 12, 3))
        self.assertIsNone(o["file_by"])
        self.assertIn("No period", o["warnings"][0])

    def test_every_rule_has_its_fields(self):
        for k, r in clock.RULES.items():
            for f in ("days", "count", "what", "trigger", "authority", "venue", "status", "note"):
                self.assertIn(f, r, k)


class Ldeq(unittest.TestCase):
    def test_formosa_returned_mail_is_an_upper_bound_and_never_closes(self):
        decs = clock.ldeq_decisions(FORMOSA, D(2020, 2, 10))
        self.assertEqual(len(decs), 1)
        x = decs[0]
        self.assertEqual(x["decision_date"], "2020-01-06")
        self.assertEqual(len(x["documents"]), 3)
        self.assertEqual(x["earliest"]["file_by"], "2020-02-05")
        self.assertEqual(x["likely"]["file_by"], "2020-02-14")
        self.assertIn("upper bound", x["likely"]["basis"])
        self.assertTrue(x["status"].startswith("unknown"))
        self.assertEqual(len(x["appeal_documents"]), 1)
        # Even long after, returned mail alone never yields "closed".
        self.assertNotIn("closed", clock.ldeq_decisions(FORMOSA, D(2020, 6, 1))[0]["status"].split(":")[0])

    def test_nucor_affidavit(self):
        x = clock.ldeq_decisions(NUCOR, D(2023, 10, 24))[0]
        self.assertEqual(x["decision_date"], "2023-09-20")
        self.assertEqual(x["likely"]["file_by"], "2023-10-27")
        self.assertTrue(x["status"].startswith("probably open"))
        self.assertTrue(clock.ldeq_decisions(NUCOR, D(2023, 10, 1))[0]["status"].startswith("open"))
        self.assertTrue(clock.ldeq_decisions(NUCOR, D(2023, 11, 1))[0]["status"].startswith("probably closed"))

    def test_classify(self):
        self.assertIsNone(clock.classify(NUCOR[0]))  # EPA correspondence is not the decision
        self.assertEqual(clock.classify(NUCOR[3]), "mailing")
        self.assertIsNone(clock.classify(NUCOR[4]))


class TitleV(unittest.TestCase):
    def setUp(self):
        self.rows, self.updated, self.odd = clock.epa_rows(EPA_PAGE)

    def test_parse(self):
        self.assertEqual(self.updated, "November 16, 2026")
        self.assertEqual(len(self.rows), 4)
        self.assertEqual(len(self.odd), 1)
        n = self.rows[0]
        self.assertEqual((n["ai"], n["permit"], n["review_end"], n["epa_petition_end"]),
                         ("157847", "3086-V10", "2023-10-02", "2023-12-04"))
        self.assertEqual(self.rows[1]["company"], "Valero Refining - New Orleans LLC - St Charles Refinery")
        self.assertEqual(self.rows[1]["permit"], "2520-00027-V27")
        self.assertEqual(self.rows[2]["epa_petition_end"], "2026-01-26")  # date with trailing text in the cell

    def test_nucor_earlier_date_and_objection_warning(self):
        r = clock.titlev_row(self.rows[0], D(2023, 11, 20))
        self.assertEqual(r["raw_petition_end"], "2023-12-01")
        self.assertEqual(r["file_by"], "2023-12-01")
        self.assertTrue(r["status"].startswith("petition window open"))
        self.assertTrue(any("+3 days" in w for w in r["warnings"]))
        self.assertTrue(any("objection" in w for w in r["warnings"]))
        late = clock.titlev_row(self.rows[0], D(2023, 12, 3))
        self.assertTrue(late["status"].startswith("past review end + 60"))

    def test_review_running_and_suspended(self):
        self.assertTrue(clock.titlev_row(self.rows[1], D(2026, 11, 17))["status"].startswith("EPA review running"))
        s = clock.titlev_row(self.rows[3], D(2026, 11, 17))
        self.assertIsNone(s["file_by"])
        self.assertIn("suspended", s["warnings"][0])

    def test_permit_normalization(self):
        self.assertEqual(clock.norm_permit("2520-00027-V27 "), clock.norm_permit("2520 00027 v27"))



class Enforcement(unittest.TestCase):
    """Waiting periods give an earliest filing day and move only later; deadlines move only earlier."""

    def test_wait_on_weekend_moves_later(self):
        o = clock.compute("caa-304-notice", D(2026, 12, 1))  # day 60 = Sat 2027-01-30
        self.assertEqual(o["not_before"], "2027-01-30")
        self.assertEqual(o["earliest_open_day"], "2027-02-01")
        self.assertIsNone(o["file_by"])
        self.assertGreater(clock.parse_date(o["earliest_open_day"]), clock.parse_date(o["not_before"]))

    def test_wait_on_weekday_unchanged(self):
        o = clock.compute("cwa-505-notice", D(2026, 12, 3))  # day 60 = Mon 2027-02-01
        self.assertEqual(o["not_before"], "2027-02-01")
        self.assertEqual(o["earliest_open_day"], "2027-02-01")

    def test_state_wait_uses_louisiana_holidays(self):
        o = clock.compute("state-citizen-notice", D(2026, 11, 25))  # day 30 = Fri 2026-12-25, Christmas
        self.assertEqual(o["not_before"], "2026-12-25")
        self.assertEqual(o["earliest_open_day"], "2026-12-28")  # past Sat and Sun
        self.assertIn("Christmas", " ".join(o["warnings"]))

    def test_deadline_on_holiday_still_moves_earlier(self):
        o = clock.compute("ldeq-settlement-comment", D(2026, 11, 10))  # day 45 = Fri 2026-12-25
        self.assertEqual(o["raw_last_day"], "2026-12-25")
        self.assertEqual(o["file_by"], "2026-12-24")
        self.assertNotIn("not_before", o)

    def test_settlement_backtest(self):
        self.assertEqual(clock.compute("ldeq-settlement-comment", D(2026, 2, 6))["raw_last_day"], "2026-03-23")

    def test_eca_category_a_is_a_deadline_before_day_30(self):
        o = clock.compute("eca-category-a-30", D(2026, 10, 8))  # Papua LNG ESIA date on EXIM's table
        self.assertEqual(o["file_by"], "2026-11-06")  # EXIM may act from 2026-11-07
        self.assertNotIn("not_before", o)
        self.assertEqual(o["warnings"], [])

    def test_309g6_last_day_is_119(self):
        o = clock.compute("cwa-309g6-120", D(2026, 12, 1))
        self.assertEqual(o["file_by"], "2027-03-30")
        self.assertEqual((clock.parse_date(o["file_by"]) - D(2026, 12, 1)).days, 119)

    def test_penalty_limitations_years(self):
        o = clock.compute("penalty-limitations", D(2022, 1, 31))
        self.assertEqual(o["file_by"], "2027-01-31")
        self.assertIn("Sunday", " ".join(o["warnings"]))
        self.assertEqual(clock.compute("penalty-limitations", D(2024, 2, 29))["file_by"], "2029-02-28")

    def test_consent_decree_has_no_computed_date(self):
        o = clock.compute("doj-consent-decree", D(2026, 12, 1))
        self.assertIsNone(o["file_by"])
        self.assertIn("Federal Register", o["note"])

    def test_text_labels(self):
        t = clock.text_compute(clock.compute("caa-304-notice", D(2026, 12, 1)))
        self.assertIn("NOT BEFORE: 2027-01-30", t)
        self.assertNotIn("FILE BY", t)


class Nepa(unittest.TestCase):
    def test_agency_deadline_is_never_a_filing_date(self):
        o = clock.compute("nepa-ea-due", D(2026, 12, 8), as_of=D(2026, 12, 8))
        self.assertIsNone(o["file_by"])
        self.assertEqual((o["kind"], o["due_by"], o["days_left"]), ("due", "2027-12-08", 365))
        t = clock.text_compute(o)
        self.assertIn("AGENCY DUE BY: 2027-12-08", t)
        self.assertNotIn("FILE BY", t)

    def test_eis_two_years_and_leap_day(self):
        self.assertEqual(clock.compute("nepa-eis-due", D(2026, 3, 2))["due_by"], "2028-03-02")
        self.assertEqual(clock.compute("nepa-ea-due", D(2028, 2, 29))["due_by"], "2029-02-28")

    def test_due_weekend_is_not_moved(self):
        o = clock.compute("nepa-ea-due", D(2026, 12, 5))  # 2027-12-05 is a Sunday
        self.assertEqual(o["due_by"], "2027-12-05")
        self.assertNotIn("Friday", " ".join(o["warnings"]))

    def test_public_notice_period_comes_from_the_notice(self):
        o = clock.compute("usace-pn-comment", D(2026, 12, 1))
        self.assertIsNone(o["file_by"])
        self.assertIn("notice sets the period (15-30", o["warnings"][0])
        self.assertEqual(clock.period_label(clock.RULES["usace-pn-comment"]), "15-30")
        self.assertEqual(clock.period_label(clock.RULES["nepa-eis-due"]), "due 2y")


if __name__ == "__main__":
    unittest.main()
