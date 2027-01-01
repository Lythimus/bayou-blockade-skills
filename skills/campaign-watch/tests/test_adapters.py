"""Offline tests for the S1b adapters: keys, prose dates, gap handling, filters. No network.

Run: python3 -B -m unittest discover -s skills/campaign-watch/tests
"""
import datetime as dt
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[1] / "scripts"))
from adapters import common as c, corps, edms, issuers, legislature as leg, lpsc, lpsc_new, miso, negotiations as neg, ocm, ocm_status, parish_agendas as pa, titlev  # noqa: E402

SKILLS = HERE.parents[2]
spec = importlib.util.spec_from_file_location("ocm_notices", SKILLS / "la-coastal-use-permits" / "ocm_notices.py")
ocm_notices = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ocm_notices)

TODAY = dt.date.today()
FUTURE = (TODAY + dt.timedelta(days=10)).isoformat()

# Shapes copied from agendas.py alerts --json for St. Charles, 2026-10 (titles shortened).
COUNCIL = {"parish": "st-charles", "meeting_id": "1988", "date": "2026-10-12", "body": "Parish Council",
           "section": "ORDINANCES INTRODUCED (PUBLIC HEARING AT A LATER MEETING)", "item_no": "",
           "title": "An ordinance to change the zoning classification from C-3 to M-1 and M-2 on Lots 12, 6007, Esperanza Plantation",
           "matter_file": "2026-0340", "action": "Publish/Scheduled for Public Hearing", "outcome": "",
           "hearing_date": "Monday, October 26, 2026, 6:00 pm, Council Chambers, Courthouse, Hahnville",
           "attachments": [{"name": "x", "url": "y"}], "url": "https://example/matter",
           "categories": {"rezoning": "zoning classification", "custom": "Esperanza"}}
PZ = {"parish": "st-charles", "meeting_id": "1967", "date": "2026-10-08", "body": "SCP Planning & Zoning Commission",
      "section": "", "item_no": "", "matter_file": "", "action": "", "outcome": "", "hearing_date": "",
      "title": "2026-12-R requested by Esperanza Land, LLC for a change of zoning from M-1 to M-2",
      "attachments": [], "url": "https://example/meeting", "categories": {"rezoning": "2026-12-R"}}


class WrittenDate(unittest.TestCase):
    def test_legistar_and_lpfa_prose(self):
        self.assertEqual(c.written_date(COUNCIL["hearing_date"]), "2026-10-26")
        self.assertEqual(c.written_date("on September 14, 2026, at ten o'clock (10:00) a.m."), "2026-09-14")
        self.assertEqual(c.written_date(""), "")
        self.assertEqual(c.written_date("at the next regular meeting"), "")


class ParishAgendas(unittest.TestCase):
    def test_keys(self):
        self.assertEqual(pa.item_key(COUNCIL), "st-charles|1988|2026-0340")
        k = pa.item_key(PZ)
        self.assertTrue(k.startswith("st-charles|1967|t"))
        # Re-spacing or re-casing a title on a revised agenda keeps its key; a different item in the same meeting does not.
        self.assertEqual(k, pa.item_key(dict(PZ, title=PZ["title"].upper().replace(" ", "  "))))
        self.assertNotEqual(k, pa.item_key(dict(PZ, title="2026-8-SPU requested by someone else")))
        # The same matter on a later agenda is a new appearance.
        self.assertNotEqual(pa.item_key(COUNCIL), pa.item_key(dict(COUNCIL, meeting_id="1989")))

    def test_item_deadline_match_and_flag(self):
        it = pa.item(COUNCIL, ["Esperanza"], "St. Charles Parish", TODAY.isoformat())
        self.assertEqual(it["deadline"]["date"], "2026-10-26")
        self.assertEqual(it["flag"], "rezoning")  # "custom" is the term, reported under match instead
        self.assertIn("term 'Esperanza'", it["match"])
        self.assertNotIn("attachments", it["track"])
        upcoming = pa.item(dict(PZ, date=FUTURE), [], "St. Charles Parish", TODAY.isoformat())
        self.assertEqual(upcoming["deadline"]["date"], FUTURE)
        past = pa.item(PZ, [], "St. Charles Parish", TODAY.isoformat())
        self.assertNotIn("deadline", past)

    def test_registry_key(self):
        reg = {"st-charles": {"name": "St. Charles Parish"}, "east-baton-rouge": {"name": "East Baton Rouge Parish (Metro Council)"},
               "orleans": {"name": "Orleans Parish (New Orleans City Council)"}}
        self.assertEqual(pa.registry_key("St. Charles", reg), "st-charles")
        self.assertEqual(pa.registry_key("East Baton Rouge", reg), "east-baton-rouge")
        self.assertEqual(pa.registry_key("Orleans", reg), "orleans")
        self.assertIsNone(pa.registry_key("Cameron", reg))

    def fetch(self, side_effect, parishes=("St. Charles",)):
        reg = '{"parishes": {"st-charles": {"name": "St. Charles Parish", "status": "verified"},' \
              '"iberia": {"name": "Iberia Parish", "status": "probed-unusable", "note": "nothing published"}}}'
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "parishes.json"
            p.write_text(reg)
            with mock.patch.object(pa, "REGISTRY", p), mock.patch.object(pa.c, "run_json", side_effect=side_effect):
                return pa.fetch({"parishes": list(parishes), "terms": ["Esperanza"]}, TODAY, TODAY)

    def test_stderr_gaps_split_from_unposted_agendas(self):
        err = "gap: st-charles 2026-12-03 SCP Planning & Zoning Commission: no agenda posted yet\n" \
              "gap: st-charles 2026-11-10 Parish Council: upstream: HTTP 500\n"
        got = self.fetch(lambda *a, **k: ([COUNCIL], err), parishes=("St. Charles", "Iberia", "Nowhere"))
        self.assertEqual(len(got["items"]), 1)
        self.assertTrue(any("no agenda posted yet: st-charles 2026-12-03" in x for x in got["checked"]))
        self.assertTrue(any("HTTP 500" in g for g in got["gaps"]))
        self.assertTrue(any(g.startswith("Iberia: agenda source probed-unusable") for g in got["gaps"]))
        self.assertTrue(any(g.startswith("Nowhere: no agenda source") for g in got["gaps"]))

    def test_guard_is_a_gap_and_total_failure_raises(self):
        def guard(*a, **k):
            raise c.GuardStop("alerts would download 40 agenda PDFs, 80 MB")
        # The only watched parish was guarded, so nothing was read: the core must keep the old snapshot.
        with self.assertRaises(RuntimeError):
            self.fetch(guard, parishes=("St. Charles",))


class RunJsonGuard(unittest.TestCase):
    def run_script(self, body, **kw):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "x").mkdir()
            (Path(d) / "x" / "s.py").write_text("import sys\n" + body)
            with mock.patch.object(c, "SKILLS", Path(d)):
                return c.run_json("x/s.py", [], **kw)

    def test_exit_2_is_a_guard_only_with_the_guard_message(self):
        with self.assertRaises(c.GuardStop):
            self.run_script("print('alerts would download 9 agenda PDFs, 80 MB', file=sys.stderr); sys.exit(2)",
                            guard_codes=(2,), guard_text="would download")
        with self.assertRaises(RuntimeError):
            self.run_script("print('usage: error: dates are YYYY-MM-DD', file=sys.stderr); sys.exit(2)",
                            guard_codes=(2,), guard_text="would download")

    def test_with_stderr(self):
        out, err = self.run_script("print('[1]'); print('gap: x', file=sys.stderr)", with_stderr=True)
        self.assertEqual((out, err.strip()), ([1], "gap: x"))


SWAPPED = ('<a href="https://sonlite.dnr.state.la.us/ords/f?p=129:570:::::P570_CUP_NUM,P570_SHOW_APPL_EMAIL:P20260872,N">'
           '<strong>P20260872</strong></a><strong>, </strong>McMoRan Oil &amp; Gas, LLC, '
           '<a href="https://sonlite.dnr.state.la.us/ords/f?p=129:550:::::P550_CUP_NUM,P550_REQUEST_ID:P20260872,5F">'
           'CS 69 SL 16798 No. 1 Well Flowline Removal</a>, <strong>Saint Bernard Parish</strong>, Notice Date '
           '<strong>11/07/2026</strong>, <a href="https://sonlite.dnr.state.la.us/dnrservices/redirectUrl.jsp?dID=23511982">'
           'submit comments</a> until <strong>12/02/2026</strong>.')
MAILTO = ('&nbsp;<a href="https://sonlite.dnr.state.la.us/x?p20_consistency_num=C20240045"><strong>C20240045 Mod 02</strong></a>'
          ' NRCS<strong>, </strong><a href="https://sonlite.dnr.state.la.us/dnrservices/redirectUrl.jsp?dDocname=1">South '
          'Grand Chenier Marsh Creation Project</a>, <strong>Cameron Parish</strong>, Notice Date <strong>11/02/2026</strong>, '
          '<a href="mailto:someone@la.gov">submit comments</a> 11/17/2026')


class OcmNotices(unittest.TestCase):
    def test_links_told_apart_by_url(self):
        r = ocm_notices.parse_notice("Coastal Use Permit", SWAPPED)
        self.assertEqual((r["number"], r["applicant"], r["parish"]), ("P20260872", "McMoRan Oil & Gas, LLC", "Saint Bernard Parish"))
        self.assertEqual(r["project"], "CS 69 SL 16798 No. 1 Well Flowline Removal")
        self.assertIn("redirectUrl.jsp", r["notice_url"])
        self.assertIn("P550_", r["comment_url"])
        self.assertEqual((r["notice_date"], r["comments_until"]), ("2026-11-07", "2026-12-02"))

    def test_mailto_not_stored(self):
        r = ocm_notices.parse_notice("Consistency", MAILTO)
        self.assertEqual(r["number"], "C20240045 Mod 02")
        self.assertEqual((r["comment_url"], r["comment_by_email"], r["comments_until"]), ("", True, "2026-11-17"))
        self.assertNotIn("someone", str(r))

    def test_adapter_filters(self):
        notices = [ocm_notices.parse_notice("Coastal Use Permit", SWAPPED),
                   dict(ocm_notices.parse_notice("Coastal Use Permit", SWAPPED), number="P20260999",
                        applicant="A Homeowner", project="Bulkhead replacement, Boat slip, and dock"),
                   dict(ocm_notices.parse_notice("Coastal Use Permit", SWAPPED), number="P20260998",
                        applicant="Hilcorp Energy Company", project="Bulkhead at the field office", parish="Cameron Parish")]
        page = {"notices": notices, "last_updated": "11/10/2026", "unparsed_paragraphs": 0}
        with mock.patch.object(ocm.c, "run_json", return_value=page):
            got = ocm.fetch({"parishes": ["St. Bernard"], "terms": ["Hilcorp"]}, TODAY, TODAY)
        keys = [i["key"].split("|")[0] for i in got["items"]]
        self.assertEqual(keys, ["P20260872", "P20260998"])  # homeowner dropped; a term match keeps small work
        self.assertEqual(got["items"][0]["deadline"]["date"], "2026-12-02")
        self.assertTrue(any("1 small residential" in x for x in got["checked"]))


class OcmStatus(unittest.TestCase):
    """Rows shaped like ocm_status.py search --json; names of private individuals are made up."""

    def row(self, cup, applicant, parish, section, report_date, **kw):
        r = {"cup": cup, "applicant": applicant, "parish": parish, "section": section, "status": section,
             "corps": "", "date": "", "report": "SR_x.pdf", "url": "https://example/SR_x.pdf", "method": "ocr",
             "period_start": "2026-11-01", "period_end": "2026-11-15", "report_date": report_date}
        r.update(kw)
        return r

    def fetch(self, rows, cfg, since, until, **extra):
        out = {"source": "s", "scope": "scope text", "rows": rows, "gaps": [],
               "coverage": {"reports": 2, "first_period_start": "2026-11-01", "last_period_end": "2026-11-30",
                            "missing_periods": []}, "ocr_check": {"disagreements": []}}
        out.update(extra)
        with mock.patch.object(ocm_status.c, "run_json", return_value=out) as m:
            got = ocm_status.fetch(cfg, since, until)
        return got, m

    def test_filters_privacy_window_and_latest_row(self):
        rows = [self.row("P20260900", "HILCORP ENERGY COMPANY", "VERMILION", "issued", "2026-11-16"),
                self.row("P20260901", "DOE, JANE", "VERMILION", "local-concern", "2026-11-16"),
                self.row("P20260902", "ROE, JOHN", "CAMERON", "local-concern", "2026-11-16"),
                self.row("P20260903", "TARGA RESOURCES", "CAMERON", "issued", "2026-11-16"),
                self.row("P20260904", "OLD CO, LLC", "VERMILION", "issued", "2026-10-01"),
                self.row("P20260900", "HILCORP ENERGY COMPANY", "VERMILION", "withdrawn", "2026-12-01",
                         date="2026-11-20", period_start="2026-11-16", period_end="2026-11-30")]
        got, m = self.fetch(rows, {"parishes": ["Vermillion Parish"], "terms": ["Roe, John"]},
                            dt.date(2026, 11, 10), dt.date(2026, 12, 4))
        args = m.call_args[0][1]
        self.assertEqual(args[args.index("--from") + 1], "2026-10-21")  # reads periods before `since`
        keys = [i["key"] for i in got["items"]]
        self.assertEqual(sorted(keys), ["P20260900", "P20260902"])  # person in parish counted; term lists one
        hil = next(i for i in got["items"] if i["key"] == "P20260900")
        self.assertEqual(hil["track"]["status"], "withdrawn")  # the later report wins
        self.assertEqual(hil["date"], "2026-11-20")
        self.assertTrue(any("1 local-concern or decided row" in x for x in got["checked"]))
        self.assertEqual(got["context"], ["scope text"])

    def test_missing_periods_and_ocr_disagreements_are_gaps(self):
        got, _ = self.fetch([], {"parishes": ["Cameron"]}, TODAY, TODAY,
                            coverage={"reports": 1, "missing_periods": ["2026-06-16 to 2026-06-30"]},
                            ocr_check={"disagreements": ["SR_x.pdf: only pass 1 [], only pass 2 ['P20250603']"]})
        self.assertEqual(len(got["gaps"]), 2)

    def test_private_person(self):
        self.assertTrue(ocm_status.private_person("DOE, JANE & JOHN"))
        self.assertFalse(ocm_status.private_person("CHAUVIN, JOHN - JP CHAUVIN HOLDINGS, LLC"))
        self.assertFalse(ocm_status.private_person("ENTERGY LOUISIANA, LLC"))


class Miso(unittest.TestCase):
    def test_unlocated_listed_once_and_eras_error_is_a_gap(self):
        unloc = {"projectNumber": "J4186", "applicationStatus": "Active", "summerNetMW": 1540.0, "queueDate": "2025-10-07",
                 "transmissionOwner": "ENTERGY LOUISIANA, LLC"}
        located = {"projectNumber": "J3871", "applicationStatus": "Withdrawn", "summerNetMW": 735.0, "county": "St. Charles",
                   "poiName": "WATERFORD 500 SS", "queueDate": "2024-12-19"}

        def run(script, args, **kw):
            parish = args[args.index("--parish") + 1]
            return {"matches": [located] if parish == "St. Charles" else [], "location_not_published": [unloc],
                    "eras_matches": [], "eras": {"source_error": "HTTP 404"} if parish == "Ascension" else {}}
        with mock.patch.object(miso.c, "run_json", side_effect=run):
            got = miso.fetch({"parishes": ["St. Charles", "Ascension"]}, TODAY, TODAY)
        by = {i["key"]: i for i in got["items"]}
        self.assertEqual(set(by), {"J3871", "J4186"})
        self.assertEqual(len(by["J4186"]["match"]), 2)
        self.assertEqual(by["J4186"]["flag"], "location not published")
        self.assertTrue(any("ERAS workbook not read" in g for g in got["gaps"]))


class LpfaNotices(unittest.TestCase):
    def test_parish_matched_in_location_and_hearing_deadline(self):
        rows = [{"posted": "2026-09-03", "title": "PUBLIC NOTICE: Exempt-Facility Revenue Bonds (STEEL LLC PROJECT)",
                 "url": "https://www.lpfa.com/n1/", "borrower": "Steel LLC", "par_not_to_exceed": "$900,000,000",
                 "hearing": "on %s, at ten o'clock" % (TODAY + dt.timedelta(days=5)).strftime("%B %d, %Y"),
                 "project_location": "8579 LA Highway 405, Donaldsonville, Louisiana in Ascension Parish"},
                {"posted": "2026-09-09", "title": "PUBLIC NOTICE: Charter School Project", "url": "https://www.lpfa.com/n2/",
                 "hearing": None, "project_location": None}]
        with mock.patch.object(issuers.c, "run_json", return_value=rows):
            got = issuers.fetch_notices({"parishes": ["Ascension"], "terms": []}, TODAY - dt.timedelta(days=90), TODAY)
        self.assertEqual([i["key"] for i in got["items"]], ["https://www.lpfa.com/n1/"])
        self.assertEqual(got["items"][0]["match"], ["parish Ascension"])
        self.assertEqual(got["items"][0]["deadline"]["date"], (TODAY + dt.timedelta(days=5)).isoformat())


class TitleV(unittest.TestCase):
    # Shape of clock.py titlev --all --json, 2026-11-17 (rows shortened).
    PAGE = {"source": "https://www.epa.gov/caa-permitting/operating-permit-timeline-louisiana", "table_updated": "November 16, 2026",
            "rows_in_table": 483, "unparsed_rows": [],
            "matches": [
                {"company": "Valero Refining - New Orleans LLC - St Charles Refinery", "ai": "26003", "permit": "2520-00027-V27",
                 "review_end": "2026-12-14", "epa_petition_end": "2027-02-12", "raw_petition_end": "2027-02-12",
                 "file_by": "2027-02-12", "status": "EPA review running until 2026-12-14", "comments": "Significant Modification",
                 "warnings": []},
                {"company": "Air Products and Chemicals, Inc. - Clean Energy Production Facility", "ai": "233211",
                 "permit": "0180-00231-V0", "review_end": None, "epa_petition_end": None, "raw_petition_end": None,
                 "file_by": None, "status": "no dates listed", "comments": "EPA Review suspended.", "warnings": ["x"]},
                {"company": "Westlake US 2 LLC - Lake Charles Operations", "ai": "1255", "permit": "2216-V7",
                 "review_end": "2026-12-07", "epa_petition_end": "2027-02-05", "file_by": "2027-02-05", "comments": "", "warnings": []}]}

    def test_match_key_track_and_deadline(self):
        with mock.patch.object(titlev.c, "run_json", return_value=self.PAGE) as rj:
            got = titlev.fetch({"ais": ["26003"], "terms": ["Air Products"]}, TODAY, TODAY)
        self.assertEqual(rj.call_args[0][1], ["titlev", "--all", "--json"])
        self.assertEqual([i["key"] for i in got["items"]], ["2520-00027-v27", "0180-00231-v0"])
        v = got["items"][0]
        self.assertEqual(v["match"], ["AI 26003"])
        self.assertEqual(v["deadline"]["date"], "2027-02-12")
        self.assertEqual(set(v["track"]), {"review_end", "epa_petition_end", "comments"})
        self.assertNotIn("deadline", got["items"][1])  # suspended review: no date to give
        self.assertIn("483 rows", got["checked"][0])


class EdmsAppealDeadline(unittest.TestCase):
    def doc(self, i, date, sub, desc):
        return {"id": i, "entryDate": date + "T00:00:00", "documentDate": date + "T00:00:00", "function": "Permits",
                "documentSubtype": sub, "description": desc, "docIDSecured": "s%d" % i, "aiNumbers": [157847]}

    def test_one_earliest_per_decision_and_a_likely_from_the_affidavit(self):
        page = {"total": 4, "data": [
            self.doc(1, "2023-09-20", "Final Permit", "Title V Regular Permit Renewal/Modification; 3086-V10; DRI"),
            self.doc(2, "2023-09-20", "Final Permit", "Response to Comment; 3086-V10"),
            self.doc(3, "2023-09-28", "Final Permit", "Affidavit of mailing."),
            self.doc(4, "2023-09-30", "DMR", "LA0123587 - 001 - A")]}
        with mock.patch.object(edms.c, "post_json", return_value=page):
            got = edms.fetch({"ais": ["157847"]}, dt.date(2023, 9, 1), dt.date(2023, 10, 31))
        dl = {i["key"]: i.get("deadline") for i in got["items"]}
        self.assertEqual(dl["1"]["date"], "2023-10-20")
        self.assertTrue(dl["1"]["what"].startswith("earliest"))
        self.assertIsNone(dl["2"])
        self.assertEqual(dl["3"]["date"], "2023-10-27")
        self.assertTrue(dl["3"]["what"].startswith("likely"))
        self.assertIsNone(dl["4"])


class Legislature(unittest.TestCase):
    BILL = {"instrument": "HB5", "session_code": "26RS", "author": "Mike Johnson",
            "status": "Involuntarily deferred in House Natural Resources - Considered 5/19/26",
            "history": [{"date": "05/19", "chamber": "H", "action": "Involuntarily deferred in committee."}],
            "documents": [{"label": "HB5 Original", "url": "x"}], "votes": [{"label": "vote", "url": "y"}],
            "url": "https://legis.la.gov/legis/BillInfo.aspx?s=26RS&b=HB5", "title": "ENERGY: ..."}
    AGENDAS = {"meetings": [
        {"chamber": "House Committee Meetings", "committee": "Natural Resources", "when": "Tue 5/19 9:00 a.m.",
         "where": "Room 6", "state": "Scheduled", "agenda": "https://legis.la.gov/legis/Agenda.aspx?m=25972",
         "items": [{"instrument": "HB5", "match": ["bill", "carbon dioxide"]}], "testimony": "House Rule 14.33 ..."},
        {"chamber": "Senate Committee Meetings", "committee": "Finance", "when": "Wed 5/20", "where": "A",
         "state": "Scheduled", "agenda": "https://legis.la.gov/legis/Agenda.aspx?m=1", "items": []}], "gaps": []}

    def test_fetch(self):
        def run(script, args, **kw):
            self.assertEqual(script, "la-legislature/legis.py")
            if args[0] == "bill":
                self.assertEqual(args[:4], ["bill", "HB5", "--json", "--session"])
                return self.BILL
            self.assertIn("--bills", args)
            return self.AGENDAS
        with mock.patch.object(leg.c, "run_json", side_effect=run), \
                mock.patch.object(leg, "meeting_date", return_value="2026-05-19"):
            r = leg.fetch({"bills": ["26RS:HB5"], "terms": ["carbon dioxide"]}, dt.date(2026, 5, 1), dt.date(2026, 5, 18))
        keys = [i["key"] for i in r["items"]]
        self.assertEqual(keys, ["bill|26RS|HB5", "agenda|25972"])  # an agenda with no hit is not an item
        self.assertEqual(r["items"][0]["date"], "2026-05-19")
        self.assertEqual(r["items"][1]["match"], ["carbon dioxide"])
        self.assertEqual(r["items"][1]["deadline"]["date"], "2026-05-19")

    def test_bill_error_is_a_gap(self):
        with mock.patch.object(leg.c, "run_json", side_effect=RuntimeError("legis.py exited 1: no bill")):
            r = leg.fetch({"bills": ["HB9999"]}, dt.date(2026, 5, 1), dt.date(2026, 5, 18))
        self.assertEqual(r["items"], [])
        self.assertTrue(any("HB9999" in g for g in r["gaps"]))

    def test_dates(self):
        self.assertEqual(leg.meeting_date("Thu 1/8 3:00 p.m.", today=dt.date(2026, 12, 20)), "2027-01-08")
        self.assertEqual(leg.meeting_date("Thu 12/10 3:00 p.m.", today=dt.date(2026, 11, 21)), "2026-12-10")
        self.assertEqual(leg.history_date("05/19", leg.session_year("26RS")), "2026-05-19")
        self.assertEqual(leg.parse_bill_entry("27rs: sb 12"), ("27RS", "SB12"))
        self.assertEqual(leg.parse_bill_entry("HB5"), ("", "HB5"))


class Negotiations(unittest.TestCase):
    OUT = {"source": "https://louisianapublicnotice.com", "read": ["archived notices 2025-01-01 to 2025-12-31"],
           "gaps": ["notices published 2026-11-02 to 2026-11-02 are in neither the current nor the archive search"],
           "determinations": [
               {"key": "44:22.1|port-of-south-louisiana|2025-09-05|project-lantern", "statute": "44:22.1",
                "body": "Port of South Louisiana", "determined": "2025-09-05", "project": "Project Lantern",
                "counterparty": "", "renewal": False, "summary": "the active negotiations ...",
                "papers": ["LaPlace L'Observateur"], "notice_ids": [1], "first_published": "2025-10-22",
                "url": "https://louisianapublicnotice.com/notices/1", "match": ["South Louisiana"], "notice_days": 10,
                "days_to_first_seen": 47, "confidential_until_at_most": "2026-09-05"},
               {"key": "44:22.1|port-of-south-louisiana|2024-12-20|the-active-negotiations-for-a-potential",
                "statute": "44:22.1", "body": "Port of South Louisiana", "determined": "2024-12-20", "project": "",
                "counterparty": "", "renewal": False, "summary": "the active negotiations for a potential project",
                "papers": ["LaPlace L'Observateur"], "notice_ids": [2], "first_published": "2025-01-08",
                "url": "https://louisianapublicnotice.com/notices/2", "match": [], "notice_days": 10,
                "days_to_first_seen": 19, "confidential_until_at_most": "2025-12-20"}],
           "mentions": [{"notice_id": 3, "published": "2025-02-12", "paper": "LaPlace L'Observateur", "statute": "44:22.1",
                         "excerpt": "...EXECUTIVE SESSION ... R.S. 44:22.1...", "url": "https://louisianapublicnotice.com/notices/3",
                         "match": []}]}

    def test_fetch_marks_terms_and_parishes_keys_and_late_appearance(self):
        def run(script, args, **kw):
            self.assertEqual(script, "led-project-signals/negotiation_notices.py")
            self.assertEqual(args[:5], ["search", "--since", "2025-01-01", "--until", "2025-12-31"])
            self.assertEqual(args[6:], ["--match", "South Louisiana", "--match", "St. James"])
            return self.OUT
        with mock.patch.object(neg.c, "run_json", side_effect=run):
            r = neg.fetch({"terms": ["South Louisiana"], "parishes": ["St. James"]}, dt.date(2025, 1, 1), dt.date(2025, 12, 31))
        named, unnamed, mention = r["items"]
        self.assertEqual(named["key"], "det|44:22.1|port-of-south-louisiana|2025-09-05|project-lantern")
        self.assertIn("Project Lantern", named["title"])
        self.assertEqual(named["fields"]["first seen on the site"], "47 days after the determination (statute: 10)")
        self.assertEqual(named["match"], ["term or parish 'South Louisiana'"])
        self.assertNotIn("deadline", named)  # a 12-month expiry would sit in every report for a year
        self.assertIn("no code name", unnamed["title"])
        self.assertEqual(mention["key"], "mention|3")
        self.assertEqual(r["gaps"], self.OUT["gaps"])
        # Another copy in another paper is not a change.
        self.assertNotIn("papers", named["track"])

    def test_runs_with_no_inputs(self):
        self.assertEqual(neg.NEEDS, ())


class LpscNew(unittest.TestCase):
    """Descriptions copied from the portal, 2026-12-28."""

    def docket(self, i, number, desc, synopsis, companies="LPSC Staff"):
        return {"docket_id": str(i), "docket_number": number, "date": "2026-11-04", "published": "2026-11-06",
                "description": desc, "synopsis": synopsis, "companies_involved": companies, "url": "https://example/%d" % i}

    def run_fetch(self, dockets, cfg=None, gaps=()):
        def run(script, args, **kw):
            self.assertEqual(script, "lpsc-dockets/lpsc_docket.py")
            self.assertEqual(args, ["new", "--since", "2026-11-01", "--until", "2026-12-28", "--json"])
            return {"dockets": dockets, "first_id": "32689", "last_id": "33079", "gaps": list(gaps)}
        with mock.patch.object(lpsc_new.c, "run_json", side_effect=run):
            return lpsc_new.fetch(cfg or {}, dt.date(2026, 11, 1), dt.date(2026, 12, 28))

    def test_utility_dockets_listed_routine_ones_counted(self):
        r = self.run_fetch([
            self.docket(33051, "U-38134", "Southwestern Electric Power Company, ex parte.", "Request for recovery of storm costs."),
            self.docket(33047, "X-38131", "Louisiana Public Service Commission, ex parte.", "Notice of investigation of Louisiana Water Company"),
            self.docket(33043, "S-38127", "Concordia Electric Cooperative, Inc.", "Joint Request for full membership status"),
            self.docket(33025, "T-38112", "LPSC vs. AFI & Logistics, LLC", "Cancellation of Common Carrier Certificate No. 7648-A"),
            self.docket(33031, "S-38116", "BellSouth Telecommunications, LLC d/b/a AT&T Louisiana", "amendment of an Interconnection Agreement pursuant to Sections 251 and 252"),
            self.docket(33066, "S-38144", "Delta Energy Group LLC of Texas, ex parte.", "changes in ownership for Common Carrier Certificate Nos. 8539"),
        ], gaps=["docket number(s) with no readable page: 38138"])
        self.assertEqual([i["key"] for i in r["items"]], ["33051", "33047", "33043"])
        self.assertTrue(any("3 motor-carrier and telecom" in x for x in r["checked"]))
        self.assertEqual(r["gaps"], ["docket number(s) with no readable page: 38138"])

    def test_generator_interconnection_is_not_telecom(self):
        r = self.run_fetch([self.docket(1, "S-1", "Entergy Louisiana, LLC", "Approval of a generator Interconnection Agreement")])
        self.assertEqual(len(r["items"]), 1)

    def test_term_lists_a_routine_docket_and_matches_parties(self):
        d = self.docket(33078, "T-38156", "Lucky Strike Services LLC, ex parte.", "non-hazardous oilfield waste", "Example Energy, LLC")
        r = self.run_fetch([d], {"terms": ["Example Energy"]})
        self.assertEqual(r["items"][0]["match"], ["term 'Example Energy'"])

    def test_item_says_how_to_follow_it(self):
        it = self.run_fetch([self.docket(33051, "U-38134", "SWEPCO", "Costs")], {"dockets": ["33051"]})["items"][0]
        self.assertEqual(it["fields"]["follow"], "already followed")
        it = self.run_fetch([self.docket(33051, "U-38134", "SWEPCO", "Costs")])["items"][0]
        self.assertEqual(it["fields"]["follow"], "watch.py add --docket 33051")
        self.assertEqual(it["date"], "2026-11-04")

    def test_runs_with_no_inputs(self):
        self.assertEqual(lpsc_new.NEEDS, ())


class CorpsPermits(unittest.TestCase):
    SINCE, UNTIL = dt.date(2026, 11, 1), dt.date(2026, 12, 28)

    def permit(self, da, project, parishes, **kw):
        return dict({"da": da, "status": "pending", "type": "Standard Permit", "project": project, "applicant": "Pat Doe-Acme",
                     "parishes": parishes, "received": "2026-11-12", "notice_date": "", "decided": "", "action": "",
                     "lat": 30.1, "lon": -90.9}, **kw)

    def run_fetch(self, pending, issued=(), cfg=None, fail=()):
        def run(script, args, **kw):
            self.assertEqual(script, "usace-408-permits/orm_permits.py")
            if args[0] in fail:
                raise RuntimeError("orm_permits.py exited 1: ORM-Public not read")
            rows = pending if args[0] == "pending" else issued
            rows = list(rows) + [self.permit("MVN-0", "Elsewhere - Cameron", ["Cameron"], applicant="Other Co")]
            return {"total": len(rows), "page": "https://example/orm", "permits": rows}
        with mock.patch.object(corps.c, "run_json", side_effect=run):
            return corps.fetch(cfg or {"parishes": ["Ascension"]}, self.SINCE, self.UNTIL)

    def test_parish_and_term_match_and_notice_flag(self):
        r = self.run_fetch([
            self.permit("MVN-1", "Levee cut - Ascension", ["Ascension"], notice_date="2026-11-23"),
            self.permit("MVN-2", "Pipeline - Beauregard", ["Beauregard"]),
            self.permit("MVN-3", "Texas Gateway - Beauregard", ["Beauregard"]),
        ], cfg={"parishes": ["ascension"], "terms": ["Texas Gateway"]})
        self.assertEqual([i["key"] for i in r["items"]], ["MVN-1", "MVN-3"])
        a, b = r["items"]
        self.assertEqual((a["flag"], a["date"]), ("public notice", "2026-11-23"))
        self.assertIn("not in this source", a["fields"]["comment deadline"])
        self.assertNotIn("deadline", a)
        self.assertEqual((b.get("flag"), b["date"], b["match"]), (None, "2026-11-12", ["term 'Texas Gateway'"]))

    def test_old_notice_does_not_ask_for_its_comment_deadline(self):
        it = self.run_fetch([self.permit("MVN-1", "Ammonia plant - Ascension", ["Ascension"], notice_date="2023-12-25")])["items"][0]
        self.assertEqual(it["flag"], "public notice")
        self.assertNotIn("comment deadline", it["fields"])

    def test_applicant_contact_names_are_matched_but_not_kept(self):
        r = self.run_fetch([self.permit("MVN-1", "Fill - Ascension", ["Ascension"])], cfg={"terms": ["Acme"]})
        self.assertEqual(len(r["items"]), 1)
        self.assertNotIn("Pat Doe", str(r))

    def test_private_home_work_is_counted_not_listed(self):
        r = self.run_fetch([self.permit("MVN-1", "Pat Doe - bulkhead and dock - Ascension", ["Ascension"]),
                            self.permit("MVN-2", "BWB Ventures, LLC - Bulkhead - Ascension", ["Ascension"]),
                            self.permit("MVN-3", "Oak Ridge Residential Subdivision - Ascension", ["Ascension"])])
        self.assertEqual([i["key"] for i in r["items"]], ["MVN-2", "MVN-3"])
        self.assertTrue(any(x.startswith("1 small") for x in r["checked"]))

    def test_issued_permit_replaces_the_pending_one(self):
        p = self.permit("MVN-1", "Fill - Ascension", ["Ascension"], notice_date="2026-11-23")
        i = dict(p, status="issued", decided="2026-12-18", action="Issued With Special Conditions")
        before = self.run_fetch([p])["items"][0]
        after = self.run_fetch([], [i])["items"][0]
        self.assertEqual(before["key"], after["key"])
        self.assertEqual((after["track"]["status"], after["date"], after["flag"]), ("issued", "2026-12-18", "permit issued"))

    def test_new_application_on_an_issued_permit_stays_pending(self):
        p = self.permit("MVN-1", "Fill - Ascension", ["Ascension"])
        r = self.run_fetch([p], [dict(p, status="issued", decided="2026-11-02")])
        self.assertEqual([x["track"]["status"] for x in r["items"]], ["pending"])

    def test_permit_that_left_the_pending_list_undecided_is_reported_once(self):
        first = self.run_fetch([self.permit("MVN-1", "Fill - Ascension", ["Ascension"])])["items"][0]
        cfg = {"parishes": ["Ascension"], "snapshots": {"corps-permits": {"MVN-1": first}}}
        gone = self.run_fetch([], cfg=cfg)["items"]
        self.assertEqual([x["key"] for x in gone], ["MVN-1"])
        self.assertEqual(gone[0]["track"]["status"], "off the pending list, not in the issued list")
        self.assertEqual(gone[0]["flag"], "no longer pending")
        cfg["snapshots"]["corps-permits"]["MVN-1"] = gone[0]
        self.assertEqual(self.run_fetch([], cfg=cfg)["items"], [])

    def test_failed_issued_list_is_a_gap_and_no_permit_is_called_gone(self):
        first = self.run_fetch([self.permit("MVN-1", "Fill - Ascension", ["Ascension"])])["items"][0]
        cfg = {"parishes": ["Ascension"], "snapshots": {"corps-permits": {"MVN-1": first}}}
        r = self.run_fetch([], cfg=cfg, fail=("issued",))
        self.assertEqual(r["items"], [])
        self.assertTrue(r["gaps"])
        with self.assertRaises(RuntimeError):
            self.run_fetch([], fail=("pending",))

    def test_empty_pending_list_is_an_error(self):
        with self.assertRaises(RuntimeError):
            corps.pending_or_raise({"total": 0, "permits": []})


class Lpsc(unittest.TestCase):
    INFO = {"docket_id": "32689", "url": "https://lpscpubvalence.lpsc.louisiana.gov/portal/PSC/DocketDetails?docketId=32689",
            "docket_number": "U-37853", "date_opened": "02/24/2026", "status": "Open",
            "description": "Entergy Louisiana, LLC, ex parte.", "synopsis": "Request for approval to construct ...",
            "companies_involved": "LPSC Staff , Sierra Club , Entergy Louisiana, LLC"}
    DOCS = {"filings": [
        {"id": 1, "date": "2026-02-11", "type": "Filing", "description": "Entergy Louisiana, LLC, ex parte.",
         "files": [{"name": "Application.pdf", "size": 2e6, "sealed": False},
                   {"name": "Exhibit (Confidential Filed Under Seal).pdf", "size": 1e6, "sealed": True}]},
        {"id": 2, "date": "2026-03-18", "type": "Filing", "description": "Notice of Opportunity to Comment Issued by Chief ALJ",
         "files": [{"name": "n.pdf", "size": 3e6, "sealed": False}]},
        {"id": 3, "date": "2026-10-27", "type": "Order", "description": "Utility Order", "files": []}],
        "gaps": ["51 filings reported, 50 returned"]}

    def run_fetch(self, cfg, since, until, side=None):
        def run(script, args, **kw):
            self.assertEqual(script, "lpsc-dockets/lpsc_docket.py")
            return self.INFO if args[0] == "info" else self.DOCS
        with mock.patch.object(lpsc.c, "run_json", side_effect=side or run):
            return lpsc.fetch(cfg, since, until)

    def test_window_flags_parties_and_sealed_count(self):
        r = self.run_fetch({"dockets": ["32689"]}, dt.date(2026, 2, 1), dt.date(2026, 4, 30))
        keys = [i["key"] for i in r["items"]]
        self.assertEqual(keys, ["docket|32689", "filing|32689|1", "filing|32689|2"])
        docket, app, notice = r["items"]
        self.assertEqual(docket["track"]["parties"], ["Entergy Louisiana, LLC", "LPSC Staff", "Sierra Club"])
        self.assertEqual(app["fields"]["sealed files"], 1)
        self.assertEqual(notice["flag"], "comment opportunity")
        self.assertEqual(r["gaps"], ["U-37853: 51 filings reported, 50 returned"])

    def test_replay_before_the_docket_opened_has_no_docket_item(self):
        r = self.run_fetch({"dockets": ["32689"]}, dt.date(2025, 1, 1), dt.date(2025, 12, 31))
        self.assertEqual(r["items"], [])

    def test_one_bad_docket_is_a_gap_all_bad_raises(self):
        def run(script, args, **kw):
            if args[1] == "1":
                raise RuntimeError("lpsc_docket.py exited 1: docketId 1: DocketDetails returned HTTP 500")
            return self.INFO if args[0] == "info" else self.DOCS
        r = self.run_fetch({"dockets": ["1", "32689"]}, dt.date(2026, 2, 1), dt.date(2026, 4, 30), side=run)
        self.assertTrue(any(g.startswith("docketId 1 not read") for g in r["gaps"]))
        with self.assertRaises(RuntimeError):
            self.run_fetch({"dockets": ["1"]}, dt.date(2026, 2, 1), dt.date(2026, 4, 30), side=run)

    def test_flags(self):
        self.assertEqual(lpsc.flag({"description": "Bulletin #1370"}), "official bulletin notice")
        self.assertEqual(lpsc.flag({"description": "Ruling on Motion"}), "order or ruling")
        self.assertEqual(lpsc.flag({"description": "Direct Testimony of X"}), "testimony")
        self.assertEqual(lpsc.flag({"description": "Notice of Intervention for X"}), "")
        self.assertEqual(lpsc.flag({"description": "Ruling on Unopposed Motion to Modify the Procedural Schedule Issued by Chief ALJ X"}), "order or ruling")
        self.assertEqual(lpsc.flag({"description": "Notice Issued by Chief ALJ X"}), "order or ruling")
        self.assertEqual(lpsc.flag({"description": "LPSC Staff's Unopposed Motion to Modify Procedural Schedule Issued by Staff Attorney X"}), "")
        self.assertEqual(lpsc.flag({"description": "Motion for Leave to Accept Pre-Filed Testimony for Y"}), "")


if __name__ == "__main__":
    unittest.main()
