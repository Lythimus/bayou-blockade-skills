"""Offline tests for orm_permits.py: parish names, dates, paging, query building. No network.

Run: python3 -B -m unittest discover -s skills/usace-408-permits/tests
"""
import os
import sys
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import orm_permits as o  # noqa: E402

# Shapes copied from permits/search, 2026-12-28 (contact names replaced).
PENDING = {"type": "Feature", "geometry": {"type": "Point", "coordinates": [-90.91626, 30.20331]},
           "properties": {"permitType": "Standard Permit", "vtype": "pending",
                          "applicant": "Pat Doe-John H Carter Company, INC, Tower Capital",
                          "projectName": "Tower Capital - JD Henry, 15.45 acres on and east of La.Hwy 44 Burnside Commercial Lot S-1 - Ascension",
                          "identifier": "MVN-2019-01282-CR", "daNumber": "MVN-2019-01282-CR", "org": "MVN",
                          "dateReceived": "11/30/2026", "publicNoticeDate": "07-DEC-2026", "dtype": "ACTION"}}
ISSUED = {"type": "Feature", "geometry": None,
          "properties": {"permitType": "Letter of Permission", "vtype": "issued", "applicant": "Pat Doe",
                         "projectName": "City Pier - Calcasieu", "daNumber": "MVN-2022-01137-WB", "org": "MVN",
                         "vdate": "20261103", "displayDate": "11/03/2026", "publicNoticeDate": "N/A",
                         "actionTaken": "Issued With Special Conditions"}}


class Parishes(unittest.TestCase):
    def test_names_as_the_corps_types_them(self):
        for name, want in [
            ("Lot S-1 - Ascension", ["Ascension"]),
            ("JD Brown, The 130 ac Tract - St Charles", ["St. Charles"]),
            ("Kangaroo Express, LaPlace- St John", ["St. John the Baptist"]),
            ("LADOTD, H.002424, St. James and Ascension", ["Ascension", "St. James"]),
            ("Barringer Foreman Rd. - EBR", ["East Baton Rouge"]),
            ("Dirt Pit, MS River 221 RDB - WBR", ["West Baton Rouge"]),
            ("Sand Pit - West Feliciana", ["West Feliciana"]),
            ("Barge Fleet MM199- Iberville (Formerly Point Pleasant Harbor)", ["Iberville"]),
            ("Ellender Bridge - Calcasieu", ["Calcasieu"]),
        ]:
            self.assertEqual(o.parishes_in(name), want, name)

    def test_place_names_that_are_not_the_parish(self):
        self.assertEqual(o.parishes_in("Port of New Orleans wharf - Jefferson"), ["Jefferson"])
        self.assertEqual(o.parishes_in("City of Lake Charles pier - Calcasieu"), ["Calcasieu"])
        self.assertEqual(o.parishes_in("Dock repair"), [])

    def test_the_end_of_the_name_outranks_streets_and_towns_earlier_in_it(self):
        self.assertEqual(o.parishes_in("Substation Expansion, 1404 Allen Lane, Clinton - East Feliciana"), ["East Feliciana"])
        self.assertEqual(o.parishes_in("Shipyard Tract, Choctaw-Intracoastal, Port Allen Lock - WBR"), ["West Baton Rouge"])
        self.assertEqual(o.parishes_in("Mainline Pipeline - St. James, St. Charles"), ["St. Charles", "St. James"])
        # Nothing recognizable at the end: fall back to the whole name.
        self.assertEqual(o.parishes_in("Plaquemines dock - Phase 2"), ["Plaquemines"])


class Record(unittest.TestCase):
    def test_pending(self):
        r = o.record(PENDING)
        self.assertEqual((r["da"], r["status"], r["received"], r["notice_date"]),
                         ("MVN-2019-01282-CR", "pending", "2026-11-30", "2026-12-07"))
        self.assertEqual((r["lon"], r["lat"]), (-90.91626, 30.20331))
        self.assertEqual(r["parishes"], ["Ascension"])

    def test_issued_without_notice_or_point(self):
        r = o.record(ISSUED)
        self.assertEqual((r["status"], r["decided"], r["notice_date"], r["lat"]), ("issued", "2026-11-03", "", None))
        self.assertEqual(r["action"], "Issued With Special Conditions")

    def test_unknown_date_format_is_an_error_not_a_blank(self):
        with self.assertRaises(ValueError):
            o.iso("December 7, 2026")


class Search(unittest.TestCase):
    def test_pages_until_the_total(self):
        starts = []

        def get(q, start):
            starts.append(start)
            return {"total": 3, "results": {"features": [PENDING, PENDING] if start == 0 else [ISSUED]}}
        self.assertEqual(len(o.search("q", get=get)), 3)
        self.assertEqual(starts, [0, 2])

    def test_short_read_raises(self):
        def get(q, start):
            return {"total": 3, "results": {"features": [PENDING] if start == 0 else []}}
        with self.assertRaises(o.ShortRead):
            o.search("q", get=get)

    def test_issued_query_bounds_the_decision_date(self):
        self.assertEqual(o.query("issued", "MVN", "2026-10-01", "2026-12-28"),
                         "org:MVN AND vtype:issued AND vdate:[20261001 TO 20261228]")
        self.assertEqual(o.query("pending", "MVN"), "org:MVN AND vtype:pending")


if __name__ == "__main__":
    unittest.main()
