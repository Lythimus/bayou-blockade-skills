"""Offline tests for negotiation_notices.py: classification, grouping, windows, gaps, privacy. No network.

Fixture notices follow the wording of real R.S. 44:22, 44:22.1 and 44:22.2 notices on
louisianapublicnotice.com (2024-2026), with the officials' names, code names and figures made up.

Run: python3 -B -m unittest discover -s skills/led-project-signals/tests
"""
import importlib.util
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("nn", Path(__file__).resolve().parents[1] / "negotiation_notices.py")
nn = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nn)

LED = ("PUBLIC NOTICE - - - NOTICE On November 19, 2026 Jane Roe, Secretary of Louisiana Economic Development, "
       "determined that records pertaining to an active negotiation for the purpose of retaining, expanding, or "
       "attracting economic or business development in the state, referred to as Project Kestrel, shall be "
       "confidential until conclusion of the negotiation, in accordance with La.R.S.44:22. 123456-nov 27-30-3t")
PORT_LATE = ("PUBLIC NOTICE\nIn accordance with La R.S. 44:22.1 - Port Economic Development Negotiations, Public "
             "Notice is hereby given that John Doe, Executive Director of Port of South Louisiana (Port), determined "
             "on September 5, 2025, that the active negotiations by the Port with respect to Project Lantern shall be "
             "confidential and that disclosure of these records would have a detrimental effect on the negotiation.\n"
             "The cost of this notice is $24.57.\n\nLObservateur:\nOct. 22, 2025\nPROJECT LANTERN")
PORT_RENEWAL = ("PUBLIC NOTICE - - - PUBLIC NOTICE is hereby given that A. Person, President and Chief Executive Office r "
                "of the Board of Commissioners of the Port of New Orleans (Board) on August 15, 2025, determined that "
                "active negotiations between the Board and Example Terminals, L.L.C. regarding a proposed lease "
                "remained ongoing and that communications and documents related to such negotiations shall continue "
                "to remain confidential pursuant to La. R.S. 44:22.1 Port Economic Development Negotiations. $10.50")
UNNAMED = ("PUBLIC NOTICE In accordance with La R.S. 44:22.1, Public Notice is hereby given that John Doe, Executive "
           "Director of Port of South Louisiana (Port), determined on December 20, 2024, that the active negotiations "
           "for a potential economic development project impacting the region shall be confidential. "
           "LObservateur: Jan. 8, 2025 CONFIDENTIAL PROJECT")
MINUTES = ("MINUTES OF SPECIAL MEETING OF THE PORT COMMISSION HELD ON JANUARY 3, 2025 ITEM 1-CALL TO ORDER "
           "Chairman called the Meeting to order. ITEM 5B. EXECUTIVE SESSION: TO DISCUSS CONFIDENTIAL PORT ECONOMIC "
           "DEVELOPMENT NEGOTIATIONS AS PROVIDED FOR BY LA. R.S. 44:22.1. A Motion was offered and seconded.")
LOCAL = ("PUBLIC NOTICE NOTICE IS HEREBY GIVEN that the Police Jury of the Parish of Example approved entering into "
         "confidential negotiations for economic development purposes with Widgetco pursuant to La.R.S. 44:22.2")
# Rows the keyword search returns that are about private people or cite another section; never kept.
PRIVATE = "I, A. Person, have been convicted of an offense. My address is: 1 Example St. Parish of Notification: X"
OTHER_CITE = "Notice of confidential negotiation under La. R.S. 44:221 and R.S. 44:4.1; records are confidential."


def row(i, text, date="2026-11-27", paper="Baton Rouge Advocate"):
    return {"id": i, "date": date, "paper": paper, "notice": text, "subcategory": "Miscellaneous Notices",
            "lat": 30.4, "lng": -91.1, "city": "Baton Rouge"}


class Classify(unittest.TestCase):
    def test_led_determination(self):
        kind, r = nn.classify(row(1, LED), terms=["kestrel", "Ascension"])
        self.assertEqual(kind, "determination")
        self.assertEqual((r["statute"], r["body"], r["determined"], r["project"]),
                         ("44:22", "Louisiana Economic Development", "2026-11-19", "Project Kestrel"))
        self.assertEqual(r["match"], ["kestrel"])
        self.assertFalse(r["renewal"])

    def test_port_determination_summary_drops_billing_tail(self):
        kind, r = nn.classify(row(2, PORT_LATE, date="2025-10-22"))
        self.assertEqual((kind, r["statute"], r["body"], r["determined"], r["project"]),
                         ("determination", "44:22.1", "Port of South Louisiana", "2025-09-05", "Project Lantern"))
        self.assertNotIn("cost of this notice", r["summary"])

    def test_counterparty_and_renewal(self):
        _, r = nn.classify(row(3, PORT_RENEWAL))
        self.assertEqual(r["body"], "Board of Commissioners of the Port of New Orleans")
        self.assertEqual(r["counterparty"], "Example Terminals, L.L.C.")
        self.assertTrue(r["renewal"])
        self.assertEqual(r["determined"], "2025-08-15")

    def test_minutes_and_unworded_local_notice_are_mentions(self):
        kind, r = nn.classify(row(4, MINUTES))
        self.assertEqual((kind, r["statute"]), ("mention", "44:22.1"))
        self.assertLessEqual(len(r["excerpt"]), 310)
        kind, r = nn.classify(row(5, LOCAL))
        self.assertEqual((kind, r["statute"]), ("mention", "44:22.2"))

    def test_other_sections_and_private_notices_dropped(self):
        self.assertIsNone(nn.classify(row(6, PRIVATE)))
        self.assertIsNone(nn.classify(row(7, OTHER_CITE)))
        self.assertIsNone(nn.classify(row(8, "")))


class Group(unittest.TestCase):
    def test_copies_merge_and_late_first_appearance(self):
        rows = [row(10, LED, "2026-11-27"), row(11, LED, "2026-11-28", "Lafayette Acadiana Advocate"),
                row(12, LED.replace("Project Kestrel", "Project Osprey"), "2026-11-27"),
                row(13, PORT_LATE, "2025-10-22", "LaPlace L'Observateur")]
        recs = nn.group([nn.classify(r)[1] for r in rows])
        by = {g["project"]: g for g in recs}
        self.assertEqual(len(recs), 3)
        k = by["Project Kestrel"]
        self.assertEqual((k["first_published"], k["last_published"], k["notice_ids"]), ("2026-11-27", "2026-11-28", [10, 11]))
        self.assertEqual(k["papers"], ["Baton Rouge Advocate", "Lafayette Acadiana Advocate"])
        self.assertEqual(k["url"], "https://louisianapublicnotice.com/notices/10")
        self.assertEqual(k["confidential_until_at_most"], "2027-11-19")
        self.assertEqual(by["Project Lantern"]["days_to_first_seen"], 47)
        self.assertEqual(by["Project Lantern"]["notice_days"], 10)

    def test_unnamed_determination_keyed_by_summary(self):
        g = nn.group([nn.classify(row(14, UNNAMED, "2025-01-08"))[1]])[0]
        self.assertTrue(g["key"].startswith("44:22.1|port-of-south-louisiana|2024-12-20|the-active-negotiations"))
        self.assertFalse(g["key"].endswith("-"))

    def test_leap_day_expiry(self):
        self.assertEqual(nn.add_months(nn.dt.date(2024, 2, 29), 12).isoformat(), "2025-02-28")


class Fetch(unittest.TestCase):
    """The site is mocked: `post` gets (url, body) and returns rows."""

    def fake(self, rows_by_endpoint, arc_new="2026-11-01", cur_old="2026-11-03", empty=False):
        calls = []

        def post(url, body):
            calls.append((url, dict(body)))
            ep = "archive" if url.endswith("archived-notices") else "current"
            if "keywords" not in body:
                if empty:
                    return []
                return [{"date": arc_new if ep == "archive" else cur_old}]
            rows = rows_by_endpoint.get(ep, [])
            return rows[body["offset"]:body["offset"] + body["limit"]]
        return post, calls

    def test_both_endpoints_boundary_gap_window_and_privacy(self):
        post, calls = self.fake({"current": [row(1, LED, "2026-11-27"), row(2, PRIVATE, "2026-11-27")],
                                 "archive": [row(3, PORT_LATE, "2025-10-22"), row(4, MINUTES, "2025-02-12"),
                                             row(5, LED, "2024-01-01")]})
        with mock.patch.object(nn, "post", side_effect=post):
            d = nn.search("2025-01-01", "2026-12-06")
        self.assertEqual(sorted(g["project"] for g in d["determinations"]), ["Project Kestrel", "Project Lantern"])
        self.assertEqual([m["notice_id"] for m in d["mentions"]], [4])
        self.assertTrue(any("2026-11-02 to 2026-11-02" in g for g in d["gaps"]))
        searched = {(u.rsplit("/", 1)[-1] or "current", b["keywords"]) for u, b in calls if "keywords" in b}
        self.assertEqual(searched, {(ep, kw) for ep in ("current", "archived-notices") for kw in nn.KEYWORDS})
        # Nothing raw leaves the script: no notice text, coordinates or private rows in the output.
        out = repr(d)
        for leaked in ("convicted", "1 Example St", "'notice'", "'lat'", "Jane Roe"):
            self.assertNotIn(leaked, out)

    def test_recent_window_skips_archive_and_has_no_boundary_gap(self):
        post, calls = self.fake({"current": [row(1, LED, "2026-11-27")]})
        with mock.patch.object(nn, "post", side_effect=post):
            d = nn.search("2026-11-20", "2026-12-06")
        self.assertFalse(any(u.endswith("archived-notices") and "keywords" in b for u, b in calls))
        self.assertEqual(d["gaps"], [])

    def test_pages_until_short_page_and_cap_is_a_gap(self):
        many = [row(i, PRIVATE, "2026-11-27") for i in range(nn.PAGE * 2 + 3)]
        post, calls = self.fake({"current": many})
        with mock.patch.object(nn, "post", side_effect=post):
            nn.search("2026-11-20", "2026-12-06")
        self.assertEqual(sum(1 for u, b in calls if b.get("keywords") == "confidential"), 3)
        post, _ = self.fake({"current": many})
        with mock.patch.object(nn, "post", side_effect=post), mock.patch.object(nn, "MAX_PAGES", 2):
            d = nn.search("2026-11-20", "2026-12-06")
        self.assertTrue(any("stopped at" in g for g in d["gaps"]))

    def test_site_returning_nothing_is_an_error(self):
        post, _ = self.fake({}, empty=True)
        with mock.patch.object(nn, "post", side_effect=post):
            with self.assertRaises(RuntimeError):
                nn.search("2026-11-20", "2026-12-06")


if __name__ == "__main__":
    unittest.main()
