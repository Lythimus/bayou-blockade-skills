"""Offline tests for parcels.py homes_core: one row per door, distances, and what is left out.

Run: python3 -B -m unittest discover -s skills/parish-assessor-gis/tests

All geometry, addresses and owners are synthetic (local metres, made-up streets), so no resident's
address is in the repository.
"""
import importlib.util
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("parcels", HERE.parent / "parcels.py")
P = importlib.util.module_from_spec(spec)
spec.loader.exec_module(P)


def rect(x0, y0, x1, y1):
    return [[(x0, y0), (x0, y1), (x1, y1), (x1, y0), (x0, y0)]]


def bldg(x, y, res=True, pin=None, owner=None, address=None, w=10):
    return {"geom": rect(x, y, x + w, y + w), "residential": res, "pin": pin, "owner": owner, "address": address}


def pt(x, y, address, pin=None, unit_type=None, unit=None):
    return {"xy": (x, y), "address": address, "pin": pin, "unit_type": unit_type, "unit": unit,
            "city": "TESTVILLE", "zip": "70000", "lonlat": None}


class HomesCore(unittest.TestCase):
    def setUp(self):
        # Site: two parts side by side, west (W) and east (E), 0..1000 m by 0..1000 m in total.
        self.parts = [("W", P.Shape([rect(0, 0, 500, 1000)])), ("E", P.Shape([rect(500, 0, 1000, 1000)]))]
        self.whole = P.Shape([rect(0, 0, 500, 1000), rect(500, 0, 1000, 1000)])
        self.structs = [
            bldg(1100, 100, pin="A1"),                                        # house 100 m east of E
            bldg(1100, 300, res=False, pin="APTS"),                           # apartment block (large)
            bldg(1100, 500, res=False, pin="SHOP"),                           # store
            bldg(1100, 700, pin="APP", owner="APPLICANT LLC"),                # applicant's own building
            bldg(-150, 500, pin="B2", address="20 WEST ST, TESTVILLE LA 70000"),  # house with no address point
            bldg(-150, 600, pin="B3"),                                        # shed with no address
            bldg(1100, 900, pin="C1", address="5 LOT RD"),                    # second home on lot C1
        ]
        self.points = [
            pt(1105, 105, "101 EAST ST", pin="A1"),
            pt(1105, 305, "200 EAST ST", pin="APTS", unit_type="APT", unit="4"),
            pt(1105, 306, "200 EAST ST", pin="APTS", unit_type="APT", unit="5"),
            pt(1105, 505, "300 EAST ST", pin="SHOP", unit_type="STE", unit="1"),
            pt(1105, 705, "400 EAST ST", pin="APP"),
            pt(1105, 106, "101 EAST ST", pin="A1"),                           # duplicate point
            pt(1150, 920, "3 LOT RD", pin="C1"),                              # other door on lot C1, no building of its own
            pt(5000, 5000, "9 FAR RD", pin="F"),                              # beyond radius
        ]
        self.parcels = {"A1": {"owner": "DOE, J", "mail": "DOE, J 101 EAST STREET., TESTVILLE LA 70000"},
                        "APTS": {"owner": "LANDLORD LLC", "mail": "PO BOX 1, ELSEWHERE TX 75000"},
                        "APP": {"owner": "APPLICANT LLC", "mail": "1 MAIN ST"}}

    def run_core(self, **kw):
        return P.homes_core(self.whole, self.parts, self.structs, self.points, self.parcels, 1000, ["APPLICANT"], **kw)

    def test_rows_and_exclusions(self):
        rows, excl = self.run_core()
        by = {(r["address"], r["unit"]): r for r in rows}
        self.assertIn(("101 EAST ST", None), by)
        self.assertEqual(by[("101 EAST ST", None)]["ft"], round(100 * P.FT_PER_M))
        self.assertEqual(by[("101 EAST ST", None)]["nearest_part"], "E")
        self.assertEqual(by[("101 EAST ST", None)]["kind"], "house")
        self.assertEqual(by[("200 EAST ST", "APT 4")]["kind"], "unit in a large building")
        self.assertIn(("200 EAST ST", "APT 5"), by)
        self.assertNotIn(("300 EAST ST", "STE 1"), by)
        self.assertNotIn(("400 EAST ST", None), by)
        self.assertNotIn(("9 FAR RD", None), by)
        self.assertEqual(excl["duplicate address"], 1)
        self.assertEqual(excl["business or utility unit type (STE)"], 1)
        self.assertEqual(excl["owner excluded (APPLICANT)"], 1)

    def test_building_address_parsed_and_shed_counted(self):
        rows, excl = self.run_core()
        west = [r for r in rows if r["address"] == "20 WEST ST"]
        self.assertEqual(len(west), 1)
        self.assertEqual((west[0]["city"], west[0]["zip"]), ("TESTVILLE", "70000"))
        self.assertEqual(west[0]["nearest_part"], "W")
        self.assertEqual(excl["likely dwelling with no address of its own (sheds, garages, second buildings)"], 1)

    def test_same_lot_building_with_its_own_address_not_borrowed(self):
        rows, _ = self.run_core()
        by = {r["address"]: r for r in rows}
        self.assertEqual(by["3 LOT RD"]["kind"], "no building mapped")
        self.assertEqual(by["5 LOT RD"]["kind"], "house (address from the building or parcel layer)")

    def test_require_building_drops_unbuilt(self):
        rows, excl = self.run_core(keep_unbuilt=False)
        self.assertNotIn("3 LOT RD", {r["address"] for r in rows})
        self.assertEqual(excl["no building mapped"], 1)

    def test_owner_occupied_reads_care_of_mail(self):
        rows, _ = self.run_core()
        by = {(r["address"], r["unit"]): r for r in rows}
        self.assertIs(by[("101 EAST ST", None)]["owner_occupied"], True)
        self.assertIs(by[("200 EAST ST", "APT 4")]["owner_occupied"], False)
        self.assertIsNone(by[("3 LOT RD", None)]["owner_occupied"])

    def test_sorted_nearest_first(self):
        rows, _ = self.run_core()
        self.assertEqual([r["ft"] for r in rows], sorted(r["ft"] for r in rows))

    def test_workplaces_set_aside(self):
        # An industrial district over the house at 101 EAST ST (a person owns it) and the apartment
        # block (an LLC owns it), a commercial one over lot C1 (business-owned), and a highway
        # address point with neither building nor parcel.
        self.parcels["C1"] = {"owner": "ACME SUPPLY CO., LLC", "mail": "PO BOX 9"}
        self.points.append(pt(1300, 50, "9 HWY 1"))
        zones = [("M2", rect(1090, 90, 1130, 330)), ("C2", rect(1090, 880, 1200, 960))]
        shapes = [(pin, rect(x, y, x + 60, y + 60)) for pin, x, y in
                  (("A1", 1090, 90), ("APTS", 1090, 290), ("C1", 1090, 890), ("B2", -160, 490))]
        aside = []
        rows, excl = self.run_core(zones=zones, industrial={"M2"}, commercial={"C2"}, parcel_shapes=shapes, aside=aside)
        kept = {r["address"]: r for r in rows}
        self.assertEqual(kept["101 EAST ST"]["zone"], "M2")   # a fenceline home stays
        self.assertNotIn("200 EAST ST", kept)
        self.assertNotIn("3 LOT RD", kept)
        self.assertNotIn("5 LOT RD", kept)
        self.assertNotIn("9 HWY 1", kept)
        self.assertIn("20 WEST ST", kept)            # no zoning mapped there: kept
        self.assertEqual(excl["not person-owned, in an industrial zoning district"], 2)
        self.assertEqual(excl["business owner in a commercial zoning district"], 2)
        self.assertEqual(excl["no building and no parcel (highway, right-of-way or water)"], 1)
        self.assertEqual({r["address"]: r["zone"] for r in aside}["200 EAST ST"], "M2")

    def test_utility_owner_and_pin_from_parcel(self):
        self.parcels["A1"] = {"owner": "ENTERGY LOUISIANA, LLC", "mail": "TAX DEPT"}
        self.points.append(pt(1112, 112, "7 EAST ST"))   # no pin attribute; lies on parcel A1
        shapes = [("A1", rect(1090, 90, 1150, 150))]
        rows, excl = self.run_core(parcel_shapes=shapes)
        self.assertNotIn("101 EAST ST", {r["address"] for r in rows})
        self.assertNotIn("7 EAST ST", {r["address"] for r in rows})
        self.assertEqual(excl["utility, railroad or pipeline owner"], 2)

    def test_landlord_llc_in_residential_district_kept(self):
        zones = [("R1", rect(1090, 290, 1130, 330))]
        rows, _ = self.run_core(zones=zones, industrial={"M2"}, commercial={"C2"})
        self.assertIn(("200 EAST ST", "APT 4"), {(r["address"], r["unit"]) for r in rows})

    def test_workplace_reason(self):
        ind, com = {"M2"}, {"C2"}
        self.assertIsNone(P.workplace_reason("M2", "DOE, JANE", ind, com))
        self.assertEqual(P.workplace_reason("M2", None, ind, com), "not person-owned, in an industrial zoning district")
        self.assertEqual(P.workplace_reason("C2", "ACME, INC.", ind, com), "business owner in a commercial zoning district")
        self.assertIsNone(P.workplace_reason("C2", "DOE, JANE", ind, com))
        self.assertIsNone(P.workplace_reason("R1", "ACME, INC.", ind, com))
        self.assertEqual(P.workplace_reason("R1", "ENTERGY LOUISIANA, LLC", ind, com), "utility, railroad or pipeline owner")
        idx = P.shape_index([("M2", rect(0, 0, 10, 10))])
        self.assertEqual(P.find_in(idx, (5, 5)), "M2")
        self.assertIsNone(P.find_in(idx, (15, 5)))

    def test_helpers(self):
        self.assertTrue(P.person_owner("DOE, JANE & JOHN"))
        self.assertFalse(P.person_owner("RIO MORADO, LLC"))
        self.assertFalse(P.person_owner("ST. CHARLES PARISH; LAW ENFORCEMENT DISTRICT"))
        self.assertFalse(P.person_owner("COVE NET LEASE DISTRIBUTION 69 DST"))
        self.assertFalse(P.person_owner(None))
        self.assertEqual(P.split_tail("14 A ST, SOME TOWN LA 70001"), ("14 A ST", "SOME TOWN", "70001"))
        self.assertEqual(P.split_tail("14 A ST"), ("14 A ST", None, None))
        self.assertTrue(P.same_house("SMITH, JO 14 A STREET.", "14 A ST"))
        self.assertFalse(P.same_house("140 A ST", "14 A ST"))
        self.assertEqual(P.door_key("14 a st.", "apt 2"), "14 A ST#APT 2")


if __name__ == "__main__":
    unittest.main()
