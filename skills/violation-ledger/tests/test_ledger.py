"""Offline tests for ledger.py. Fixtures are cut from real files fetched 2026-11-20: ECHO's effluent chart
for LA0003522 (Norco), the npdes_downloads.zip link/formal/informal tables (cache 2026-10-04), LDEQ's
September 2025 enforcement-actions XLSX and its 2026 settlements page."""
import csv
import datetime as dt
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import ledger as L  # noqa: E402

FX = os.path.join(os.path.dirname(__file__), "fixtures")


def fx_csv(name):
    with open(os.path.join(FX, name), newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


ECHO = fx_csv("effluent.csv")


def rows_for(rows, eid):
    return [r for r in rows if eid in L.echo_ids(r)]


class Dmr(unittest.TestCase):
    def setUp(self):
        self.rows = L.dmr_rows(ECHO, "LA0003522", "Equilon Enterprises LLC", "AI 1406, Norco Refinery")

    def test_non_violation_rows_ignored(self):
        self.assertTrue(any(not r["violation_code"] for r in ECHO))
        ids = {i for r in self.rows for i in L.echo_ids(r)}
        self.assertEqual(ids, {r["npdes_violation_id"] for r in ECHO if r["violation_code"]})

    def test_missed_sample_with_two_limits_is_one_row(self):
        # Ammonia, Nov 2021: daily max (RNC K) and monthly average (RNC N), both NODI E.
        a = rows_for(self.rows, "3663572346")
        self.assertEqual(len(a), 1)
        self.assertEqual(set(L.echo_ids(a[0])), {"3663572346", "3663572342"})
        self.assertEqual(a[0]["standard_type"], "monitoring")
        self.assertEqual(a[0]["date_start"], "2021-11-01")
        self.assertEqual(a[0]["date_end"], "2021-11-30")
        self.assertIn("RNC K", a[0]["notes"])
        self.assertIn("RNC N", a[0]["notes"])

    def test_d80_monitor_only_pair_collapses(self):
        r = [x for x in self.rows if "D80" in x["notes"]]
        self.assertEqual(len(r), 1)
        self.assertEqual(len(L.echo_ids(r[0])), 2)

    def test_exceedance_and_late_report_on_one_filing_stay_two_rows(self):
        num = rows_for(self.rows, "3662244976")
        late = rows_for(self.rows, "3665120606")
        self.assertEqual((len(num), len(late)), (1, 1))
        self.assertIsNot(num[0], late[0])
        self.assertEqual(num[0]["standard_type"], "numeric")
        self.assertEqual(late[0]["standard_type"], "reporting")
        self.assertIn("119 days late", late[0]["activity"])

    def test_numeric_rows_one_per_limit(self):
        e90 = [r for r in ECHO if r["violation_code"].startswith("E")]
        num = [r for r in self.rows if r["standard_type"] == "numeric"]
        self.assertEqual(len(num), len(e90))

    def test_row_count_independent(self):
        # Counted by hand from the fixture: every E90 is a row; the non-numeric rows group by
        # (outfall, parameter, period) and whether a value arrived late.
        e90 = sum(1 for r in ECHO if r["violation_code"].startswith("E"))
        other = {(r["perm_feature_nmbr"], r["parameter_code"], r["monitoring_period_end_date"],
                  r["nodi_code"] == "E") for r in ECHO if r["violation_code"].startswith("D")}
        self.assertEqual(len(self.rows), e90 + len(other))

    def test_days_ceiling(self):
        for r in self.rows:
            if r["standard_type"] != "numeric":
                self.assertEqual(r["days_ceiling"], "1")
            elif "MO AVG" in r["statistical_base"]:
                end = dt.date.fromisoformat(r["date_end"])
                self.assertEqual(int(r["days_ceiling"]), end.day)  # month-end date = days in month
            else:  # maxima, minima and monthly totals (pH excursion minutes) get 1
                self.assertEqual(r["days_ceiling"], "1")
        self.assertTrue(any(r["days_ceiling"] not in ("1",) for r in self.rows))

    def test_standard_cited_names_the_limit(self):
        r = rows_for(self.rows, "3662244976")[0]
        self.assertIn("LA0003522 Outfall 002", r["standard_cited"])
        self.assertIn("MO TOTAL <= 446 min", r["standard_cited"])

    def test_rows_validate(self):
        for r in self.rows:
            self.assertEqual(L.validate(r), [], r)

    def test_merge_skips_known_ids(self):
        first, added = L.merge([], self.rows[:3])
        self.assertEqual([r["row_id"] for r in added], ["V0001", "V0002", "V0003"])
        again, added2 = L.merge(first, L.dmr_rows(ECHO, "LA0003522", "", ""))
        self.assertEqual(len(added2), len(self.rows) - 3)
        self.assertEqual(added2[0]["row_id"], "V0004")

    def test_quarterly_period(self):
        r = dict(ECHO[0], nmbr_of_submission="3", monitoring_period_end_date="06/30/2022")
        s, e = L.period(r)
        self.assertEqual((s.isoformat(), e.isoformat()), ("2022-04-01", "2022-06-30"))


class Ids(unittest.TestCase):
    def test_echo_and_ldeq_forms_match(self):
        self.assertEqual(L.norm_id("LA-WECN2300770"), L.norm_id("WE-CN-23-00770"))
        self.assertEqual(L.norm_id("LA-SAWE210012 Part 2"), L.norm_id("SA-WE-21-0012"))
        self.assertNotEqual(L.norm_id("AE-CN-22-00367A"), L.norm_id("AE-CN-22-00367"))

    def test_types(self):
        self.assertEqual(L.id_type("WE-CN-23-00770"), "CN")
        self.assertEqual(L.id_type("LA-WECN2300770"), "CN")
        self.assertEqual(L.id_type("SA-AE-25-0093"), "SA")
        self.assertEqual(L.id_type("LA-WEAOA1900123"), "AOA")
        self.assertEqual(L.id_type("AE-PP-25-00287"), "PP")
        self.assertEqual(L.id_media("SA-WE-25-0101"), "WE")

    def test_ids_in_settlement_summaries(self):
        cases = {
            "State settlement agreement ... Enforcement No. AE-CN-22-00367A": ["AE-CN-22-00367A"],
            "Enforcement No. AE-CN-19-00011, AE-CN-19-00011A, and AE-CN-19-00011B.":
                ["AE-CN-19-00011", "AE-CN-19-00011A", "AE-CN-19-00011B"],
            "Enforcement No. AE-PP-15-0123;AE-PP-16-0456A;AE-CN-17-00789.":
                ["AE-PP-15-0123", "AE-PP-16-0456A", "AE-CN-17-00789"],
            "Enforcement No. WE-CN-21-00100, HE-PP-21-00200, and MM-PP-21-00300":
                ["WE-CN-21-00100", "HE-PP-21-00200", "MM-PP-21-00300"],
            "Enforcement No. AE-CN-20-00055/A": ["AE-CN-20-00055/A"],
            "Enforcement No. WE-C-24-00012": ["WE-C-24-00012"],
            "AI 194203/SA-AE-25-0093": ["SA-AE-25-0093"],
        }
        for text, want in cases.items():
            self.assertEqual(L.ids_in(text), want, text)
        self.assertEqual(L.norm_id("AE-CN-20-00055/A"), L.norm_id("AE-CN-20-00055A"))


class LdeqSources(unittest.TestCase):
    def test_monthly_xlsx_conopp(self):
        with open(os.path.join(FX, "ldeq-2025-09.xlsx"), "rb") as fh:
            data = fh.read()
        acts = L.ldeq_month_actions(data, ai=1406)
        self.assertEqual(len(acts), 1)
        a = acts[0]
        self.assertEqual(a["id"], "WE-CN-23-00770")
        self.assertEqual(a["date"], "2025-09-03")  # Excel serial 45903
        self.assertIn("CONOPP", a["type"])
        self.assertEqual((a["class"], a["penalty_kind"], a["medium"]), ("order", "potential", "cwa"))
        self.assertGreater(len(L.ldeq_month_actions(data)), 20)

    def test_xlsx_with_doctype_refused(self):
        import io
        import zipfile
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("xl/worksheets/sheet1.xml", '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><x/>')
        with self.assertRaises(L.ET.ParseError):
            L.xlsx_rows(buf.getvalue())

    def test_settlements_backtest(self):
        with open(os.path.join(FX, "settlements-2026.html"), encoding="utf-8") as fh:
            sets = L.parse_settlements(fh.read(), 2026)
        vg = [s for s in sets if "194203" in s["ais"]]
        self.assertEqual(len(vg), 1)
        s = vg[0]
        self.assertEqual(s["settlement"], "SA-AE-25-0093")
        self.assertEqual(s["enforcement_nos"], ["AE-CN-22-00367A"])
        self.assertEqual((s["date_to_ag"], s["comment_by"], s["finalized"]), ("2026-02-06", "2026-03-23", ""))
        self.assertTrue(s["link"].startswith("https://www.deq.louisiana.gov/assets/"))
        multi = [s for s in sets if "209351" in s["ais"]]
        self.assertEqual(multi[0]["settlement"], "SA-MM-26-0003")
        self.assertEqual(multi[0]["date_to_ag"], "2026-03-11")  # written 3/11/2026 on the page
        self.assertTrue(all(x["finalized"] for x in sets if x["settlement"] == "SA-AE-26-0037"))


class Screen(unittest.TestCase):
    def setUp(self):
        self.rows, _ = L.merge([], L.dmr_rows(ECHO, "LA0003522", "Equilon", "AI 1406"))
        links = {}
        for r in fx_csv("violation_enforcements.csv"):
            links.setdefault(r["NPDES_VIOLATION_ID"], []).append(r)
        self.links = links
        self.acts = [L.echo_formal(r, "cwa") for r in fx_csv("npdes_formal.csv")]
        self.acts += [{"id": r["ENF_IDENTIFIER"], "norm": L.norm_id(r["ENF_IDENTIFIER"]), "medium": "cwa",
                       "type": r["ENF_TYPE_DESC"], "class": "informal", "penalty": "", "penalty_kind": "",
                       "date": L.iso(r["ACHIEVED_DATE"]), "judicial": False}
                      for r in fx_csv("npdes_informal.csv")]

    def test_conopp_link_flags_cwa_and_state_not_caa(self):
        L.screen(self.rows, self.acts, self.links, "2026-10-04")
        r = rows_for(self.rows, "3663572346")[0]
        self.assertEqual(r["link_status"], "linked")
        self.assertIn("cwa: possible bar — for counsel: LA-WECN2300770 State CWA Non Penalty AO", r["possible_bar"])
        self.assertIn("V56", r["possible_bar"])
        self.assertIn("state: possible bar — for counsel", r["possible_bar"])
        self.assertNotIn("caa:", r["possible_bar"])
        self.assertNotIn("barred", r["possible_bar"].replace("possible bar", ""))

    def test_informal_only_bars_nothing(self):
        # Every linked Norco violation in the cache includes the CONOPP, so the informal-only case pairs a
        # real informal action ("Phone Call/ EMAIL") with a constructed link.
        r = dict(rows_for(self.rows, "3662244976")[0], source_doc="ECHO:1")
        links = {"1": [{"NPDES_VIOLATION_ID": "1", "ENF_IDENTIFIER": "LA-200207043", "ACTIVITY_TYPE_CODE": "AIF",
                        "ACTIVITY_TYPE_DESC": "Administrative - Informal"}]}
        L.screen([r], self.acts, links, "2026-10-04")
        self.assertEqual(r["link_status"], "linked")
        self.assertIn("cwa: none found", r["possible_bar"])
        self.assertIn("state: none found", r["possible_bar"])

    def test_no_link_after_cache_is_unknown_not_unaddressed(self):
        r = dict(self.rows[0], source_doc="ECHO:999", date_start="2026-10-01", date_end="2026-10-31")
        L.screen([r], self.acts, self.links, "2026-10-04")
        self.assertEqual(r["link_status"], "link unknown (cache 2026-10-04)")
        self.assertIn("weaker", r["possible_bar"])
        r2 = dict(self.rows[0], source_doc="ECHO:999", date_start="2022-01-01", date_end="2022-01-31")
        L.screen([r2], self.acts, self.links, "2026-10-04")
        self.assertEqual(r2["link_status"], "unlinked")

    def test_caa_bar_only_for_court_action(self):
        conopp = {"id": "AE-CN-24-00001", "norm": "AECN2400001", "medium": "caa", "type": "CONOPP",
                  "class": "order", "penalty": "", "penalty_kind": "potential", "date": "2025-01-01", "judicial": False}
        court = dict(conopp, id="HQ-2025-0001", norm="HQ20250001", type="Civil Judicial Action", judicial=True,
                     class_="judicial")
        row = {"statute": "caa", "date_end": "2024-06-30", "source_doc": "EDMS 123", "row_id": "V1"}
        L.screen([row], [conopp], {}, "2026-10-04")
        self.assertIn("caa: none found", row["possible_bar"])
        self.assertIn("state: possible bar", row["possible_bar"])
        L.screen([row], [conopp, court], {}, "2026-10-04")
        self.assertIn("caa: possible bar — for counsel: HQ-2025-0001", row["possible_bar"])

    def test_settlement_shown_beside_its_order_and_dated_from_it(self):
        # Live 2026-11-20: WE-CN-23-00770 is resolved by pending SA-WE-26-0055, Date To AG 2026-10-02.
        sets = [{"ais": ["1406"], "settlement": "SA-WE-26-0055", "enforcement_nos": ["WE-CN-23-00770"],
                 "date_to_ag": "2026-10-02", "comment_by": "2026-11-16", "finalized": "", "cash": "$24,035.63"}]
        acts = self.acts + L.settlement_actions(sets, 1406, self.acts)
        sa = [x for x in acts if x["id"] == "SA-WE-26-0055"][0]
        self.assertEqual(sa["date"], "2025-09-03")  # the order's date, not Date To AG
        self.assertIn("comment by 2026-11-16", sa["type"])
        rows = [dict(rows_for(self.rows, "3663572346")[0])]
        L.screen(rows, acts, self.links, "2026-10-04")
        bar = rows[0]["possible_bar"]
        self.assertIn("resolved by settlement SA-WE-26-0055", bar)
        self.assertIn("penalty $24,035.63", bar)
        self.assertNotIn("$$", bar)
        self.assertNotIn("V56", bar)  # a cash settlement is a penalty action, not just a notice
        later = dict(rows[0], row_id="V9", source_doc="ECHO:1", date_start="2026-07-01", date_end="2026-07-31")
        L.screen([later], acts, {}, "2026-10-04")
        self.assertIn("cwa: none found", later["possible_bar"])  # an order from 2025 can't cover July 2026

    def test_linked_row_after_the_order_gets_caveat(self):
        r = dict(rows_for(self.rows, "3663572346")[0], date_start="2026-06-01", date_end="2026-06-30")
        L.screen([r], self.acts, self.links, "2026-10-04")
        self.assertEqual(r["link_status"], "linked")
        self.assertIn("postdates the linked action (2025-09-03)", r["possible_bar"])

    def test_action_before_violation_does_not_cover_it(self):
        old = {"id": "AE-C-20-00001", "norm": "AEC2000001", "medium": "caa", "type": "compliance order",
               "class": "order", "penalty": "", "penalty_kind": "", "date": "2020-01-01", "judicial": False}
        row = {"statute": "caa", "date_end": "2024-06-30", "source_doc": "EDMS 123", "row_id": "V1"}
        L.screen([row], [old], {}, "2026-10-04")
        self.assertIn("state: none found", row["possible_bar"])


def ledger_row(i, statute, std, end, typ="numeric", dmin="1", dmax="1", point="Outfall 002", param="BOD"):
    return {c: "" for c in L.COLUMNS} | {
        "row_id": "V%04d" % i, "statute": statute, "standard_cited": std, "standard_type": typ, "point": point,
        "parameter": param, "date_start": end, "date_end": end, "activity": "x", "responsible_entity": "E",
        "location": "AI 1", "source_doc": "EDMS %d" % i, "days_min": dmin, "days_ceiling": dmax}


class Summarize(unittest.TestCase):
    def test_window_counted_back_from_filing_date(self):
        rows = [ledger_row(1, "cwa", "A", "2022-01-31"), ledger_row(2, "cwa", "A", "2022-02-28")]
        s = L.summarize(rows, "2027-02-15", today=dt.date(2026, 11, 20))
        self.assertEqual(s["window_start"], "2022-02-15")
        self.assertEqual(s["outside_window"], ["V0001"])
        self.assertEqual(s["in_window"], 1)

    def test_leap_day_filing(self):
        self.assertEqual(L.years_back(dt.date(2028, 2, 29), 5), dt.date(2023, 2, 28))

    def test_caa_fewer_than_two(self):
        rows = [ledger_row(1, "caa", "Permit 2520-1 cond. 5", "2025-01-01"),
                ledger_row(2, "caa", "Permit 2520-1 cond. 5", "2025-03-01"),
                ledger_row(3, "caa", "Permit 2520-1 cond. 9", "2025-03-01")]
        b = L.summarize(rows, "2027-02-01", today=dt.date(2026, 11, 20))["by_statute"]["caa"]
        flags = {x["standard"]: x["fewer_than_two"] for x in b["standards"]}
        self.assertEqual(flags, {"Permit 2520-1 cond. 5": False, "Permit 2520-1 cond. 9": True})

    def test_ceiling_math_and_label(self):
        rows = [ledger_row(1, "cwa", "A", "2026-06-30", dmax="30"), ledger_row(2, "cwa", "B", "2026-07-31")]
        b = L.summarize(rows, "2027-02-01", today=dt.date(2026, 11, 20))["by_statute"]["cwa"]
        self.assertEqual((b["days_min"], b["days_ceiling"]), (2, 31))
        self.assertEqual(b["ceiling_min_usd"], 2 * 68445)
        self.assertEqual(b["ceiling_max_usd"], 31 * 68445)
        self.assertIn("not an expected penalty", b["ceiling_label"])
        self.assertIn("not established here", b["ceiling_label"])

    def test_recurrence(self):
        rows = [ledger_row(1, "cwa", "A", "2026-03-31"), ledger_row(2, "cwa", "A", "2026-09-30"),
                ledger_row(3, "cwa", "A", "2024-01-31")]
        b = L.summarize(rows, "2027-02-01", today=dt.date(2026, 11, 20))["by_statute"]["cwa"]
        rec = b["recurrence"][0]
        self.assertEqual((rec["rows"], rec["most_recent"], rec["periods_last_12_months"]), (3, "2026-09-30", 2))
        self.assertIn("no threshold", b["ongoing_rule"])

    def test_filing_too_soon_warns(self):
        s = L.summarize([ledger_row(1, "cwa", "A", "2026-06-30")], "2026-12-01", today=dt.date(2026, 11, 20))
        self.assertTrue(s["warnings"])
        s = L.summarize([ledger_row(1, "state", "A", "2026-06-30")], "2026-12-25", today=dt.date(2026, 11, 20))
        self.assertFalse(s["warnings"])
        self.assertIn("fee_warning", s["by_statute"]["state"])


class AddAndNotice(unittest.TestCase):
    def test_validate(self):
        r = ledger_row(1, "caa", "A", "2025-01-01")
        self.assertEqual(L.validate(r), [])
        self.assertIn("missing source_doc", L.validate(dict(r, source_doc="")))
        self.assertTrue(L.validate(dict(r, statute="rcra")))
        self.assertTrue(L.validate(dict(r, standard_type="big")))
        self.assertIn("date_end is before date_start", L.validate(dict(r, date_start="2025-02-01")))
        self.assertIn("dates must be YYYY-MM-DD", L.validate(dict(r, date_end="1/2/2025")))

    def test_add_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "l.csv")
            base = ["add", "--ledger", p, "--statute", "caa", "--standard-cited", "Permit 2520 cond 5",
                    "--standard-type", "numeric", "--date-start", "2025-01-01", "--date-end", "2025-01-01",
                    "--activity", "Flare SO2 over limit", "--responsible-entity", "E", "--location", "AI 1"]
            with self.assertRaises(SystemExit) as cm:
                L.main(base)
            self.assertEqual(cm.exception.code, 1)
            L.main(base + ["--source-doc", "EDMS 15418225", "--perceptible", "flaring"])
            rows = L.read_ledger(p)
            self.assertEqual((rows[0]["row_id"], rows[0]["days_ceiling"]), ("V0001", "1"))

    def test_notice_draft(self):
        with open(L.TEMPLATE, encoding="utf-8") as fh:
            tpl = fh.read()
        rows = [ledger_row(1, "cwa", "LA0003522 Outfall 002 BOD5 DAILY MX <= 2496 lb/d", "2026-03-31"),
                ledger_row(2, "cwa", "B", "2020-01-31"), ledger_row(3, "caa", "C", "2026-03-31")]
        s = L.summarize(rows, "2027-02-01", "cwa", today=dt.date(2026, 11, 20))
        out = L.render_notice(rows, "cwa", s, tpl)
        self.assertTrue(out.startswith("# DRAFT — NOT SENT"))
        self.assertIn("| V0001 | LA0003522 Outfall 002", out)
        self.assertNotIn("| V0002 |", out)  # outside the five-year window
        self.assertNotIn("| V0003 |", out)  # other statute
        self.assertIn("120-day race", out)
        self.assertIn("135.2(a)(1)", out)
        self.assertIn("135.3(c)", out)
        self.assertIn("continuing", out)
        self.assertNotIn("{{", out)
        st = L.render_notice([ledger_row(4, "state", "D", "2026-03-31")], "state",
                             L.summarize([ledger_row(4, "state", "D", "2026-03-31")], "2027-02-01", "state",
                                         today=dt.date(2026, 11, 20)), tpl)
        self.assertIn("Fee risk", st)
        self.assertIn("return receipt requested", st)
        self.assertIn("30-day waiting period", st)


if __name__ == "__main__":
    unittest.main()
