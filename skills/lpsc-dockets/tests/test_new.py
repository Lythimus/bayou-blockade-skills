"""Offline tests for finding new dockets by stepping through docketIds. No network.

Run: python3 -B -m unittest discover -s skills/lpsc-dockets/tests
"""
import datetime as dt
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import lpsc_docket as L  # noqa: E402

D0 = dt.date(2026, 3, 1)


def us(d):
    return d.strftime("%m/%d/%Y")


def page(number, opened, published=None):
    return {"Docket Number": number, "Date Opened": us(opened), "Status": "Open",
            "Date Published": us(published or opened + dt.timedelta(days=5)),
            "Description": "Utility %s, ex parte." % number, "Synopsis": "s", "Companies Involved": "LPSC Staff"}


def portal(n=300, first=32690, missing=()):
    """One docket a day from D0, ids and numbers in step; `missing` ids don't answer."""
    return {first + i: page("U-%05d" % (38000 + i), D0 + dt.timedelta(days=i))
            for i in range(n) if first + i not in missing}


class Walk(unittest.TestCase):
    ANCHOR = 32690

    def walk(self, pages, since, until=dt.date(2027, 12, 31), known=None):
        self.reads = []

        def read(i):
            self.reads.append(i)
            return pages.get(i)
        self.known = {} if known is None else known
        return L.new_dockets(since, until, self.known, read=read, anchor=self.ANCHOR)

    def numbers(self, r):
        return [d["docket_number"] for d in r["dockets"]]

    def test_lists_the_dockets_opened_in_the_window(self):
        r = self.walk(portal(), D0 + dt.timedelta(days=100), D0 + dt.timedelta(days=102))
        self.assertEqual(self.numbers(r), ["U-38100", "U-38101", "U-38102"])
        self.assertEqual(r["dockets"][0]["docket_id"], str(32690 + 100))
        self.assertEqual(r["dockets"][0]["date"], (D0 + dt.timedelta(days=100)).isoformat())
        self.assertEqual(r["last_id"], str(32690 + 299))

    def test_rerun_reads_only_the_empty_slots_and_past_the_newest(self):
        pages = portal(missing=(32700, 32701))
        self.walk(pages, D0)
        self.walk(pages, D0, known=self.known)
        past = list(range(32990, 32990 + L.LOOKAHEAD))
        self.assertEqual(self.reads, [32700, 32701] + past + [self.ANCHOR])

    def test_skipped_slot_filled_months_later_is_found(self):
        # S-38032 (docketId 32905) was opened 2026-10-30 among dockets opened 2026-06-30.
        self.walk(portal(missing=(32704, 32705)), D0)
        pages = portal(missing=(32704,))
        pages[32705] = page("S-38015", D0 + dt.timedelta(days=298))
        r = self.walk(pages, D0 + dt.timedelta(days=297), known=self.known)
        self.assertEqual(self.numbers(r), ["U-38297", "S-38015", "U-38298", "U-38299"])
        self.assertEqual(r["missing_numbers"], [])  # 38014 is an old gap, not one of this window's

    def test_run_of_missing_ids_does_not_end_the_walk(self):
        r = self.walk(portal(missing=range(32970, 32982)), D0 + dt.timedelta(days=275))
        self.assertEqual(self.numbers(r)[-1], "U-38299")

    def test_skipped_numbers_among_the_windows_dockets_are_reported(self):
        r = self.walk(portal(missing=(32700, 32970, 32971)), D0 + dt.timedelta(days=275))
        self.assertEqual(r["missing_numbers"], ["38280", "38281"])

    def test_placeholder_pages_are_not_dockets_and_are_reread(self):
        p = portal()
        p[32985] = dict(page("x", dt.date(1901, 1, 25)), **{"Docket Number": "1 (Railroad Commission)"})
        r = self.walk(p, D0 + dt.timedelta(days=290))
        self.assertEqual(self.numbers(r), ["U-%05d" % n for n in range(38290, 38300) if n != 38295])
        self.assertEqual(r["missing_numbers"], ["38295"])
        self.assertNotIn("32985", self.known)

    def test_window_before_the_anchor_is_said(self):
        self.assertFalse(self.walk(portal(), D0)["starts_late"])
        self.assertTrue(self.walk(portal(), D0 - dt.timedelta(days=30))["starts_late"])

    def test_outage_is_not_taken_for_the_newest_docket(self):
        pages = portal()
        n = []

        def read(i):
            n.append(i)
            return pages.get(i) if len(n) < 40 else None
        known = {}
        with self.assertRaises(L.PortalDown):
            L.new_dockets(D0, dt.date(2027, 12, 31), known, read=read, anchor=self.ANCHOR)
        self.assertEqual(len(known), 39)  # what was read before the outage is kept

    def test_nothing_new_is_an_empty_list(self):
        self.assertEqual(self.walk(portal(), dt.date(2027, 6, 1))["dockets"], [])


class Read(unittest.TestCase):
    def fail(self, code):
        return L.urllib.error.HTTPError("u", code, "x", {}, None)

    def test_500_is_an_empty_slot_and_anything_else_is_an_error(self):
        with mock.patch.object(L, "http", side_effect=self.fail(500)):
            self.assertIsNone(L.read_docket(33060))
        with mock.patch.object(L, "http", side_effect=self.fail(403)):
            with self.assertRaises(L.urllib.error.HTTPError):
                L.read_docket(33060)


class Info(unittest.TestCase):
    def test_blank_field_does_not_take_the_next_label(self):
        html = b"<b>Docket Number</b><i>U-1</i><b>Date Published</b><i></i><b>Description</b><i>Text</i>"
        with mock.patch.object(L, "http", return_value=html):
            d = L.info("1")
        self.assertEqual(d["Date Published"], "")
        self.assertEqual(d["Description"], "Text")


if __name__ == "__main__":
    unittest.main()
