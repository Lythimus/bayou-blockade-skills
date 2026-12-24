"""Offline tests for rmp.py's screening estimate and receptor listing.

Run: python3 -B -m unittest discover -s skills/epa-rmp-lookup/tests
The expected distances are EPA's own worked examples in the 2009 OCA guidance.
"""
import argparse
import importlib.util
import os
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("rmp", os.path.join(HERE, "..", "rmp.py"))
rmp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rmp)


class GuidanceExamples(unittest.TestCase):
    def test_example_13_diborane_neutrally_buoyant_urban(self):
        # 250 lb/min / 0.0011 mg/L = about 230,000 -> Reference Table 3 -> 8.1 miles
        t3 = rmp.oca_data()["tables"]["3"]
        self.assertEqual(rmp.lookup_ratio(t3, 250 / 0.0011), 8.1)

    def test_example_14_ethylene_oxide_dense_rural(self):
        # 10,000 lb over 10 minutes, endpoint 0.09 -> nearest 0.1 on Reference Table 5 -> 3.6 miles
        e = rmp.toxic_estimate("9", 10000)
        dense = [r for r in e["tables"] if r["table"] == "5/7"][0]
        self.assertEqual(e["release_rate_lb_min"], 1000)
        self.assertEqual(dense["rural"], 3.6)

    def test_example_16_propane_vapor_cloud_explosion(self):
        self.assertEqual(round(rmp.flammable_miles(50000, 46333), 1), 0.3)

    def test_example_4_and_5_acrylonitrile_pool(self):
        # 20,000 lb, undiked: ambient 307 lb/min for 65 min; elevated 1,880 lb/min for 11 min
        e = rmp.liquid_estimate("25", 20000)
        self.assertEqual(round(e["release_rate_lb_min"]), 307)
        self.assertEqual(round(e["duration_min"]), 65)
        self.assertEqual(round(e["elevated"]["release_rate_lb_min"], -1), 1880)
        self.assertEqual(round(e["elevated"]["duration_min"]), 11)

    def test_example_15_acrylonitrile_urban_60_minute(self):
        # 307 lb/min, endpoint 0.076 -> Reference Table 8 (dense, 60 min, urban): 0.075 x 250 lb/min = 2.9 miles
        e = rmp.liquid_estimate("25", 20000)
        self.assertEqual(e["tables"][0]["table"], "6/8")
        self.assertEqual(e["urban_mi"], 2.9)

    def test_ethylene_10000_lb(self):
        # Chapter 5 text: 0.2 miles for 10,000 pounds of ethylene
        self.assertEqual(round(rmp.flammable_miles(10000, 47145), 1), 0.2)


class Tables(unittest.TestCase):
    def setUp(self):
        self.t = rmp.oca_data()["tables"]

    def test_ratio_tables_contiguous_and_rising(self):
        for n in ("1", "2", "3", "4"):
            rows = self.t[n]["rows"]
            self.assertEqual(len(rows), 49)
            for a, b in zip(rows, rows[1:]):
                self.assertEqual(a[1], b[0])
                self.assertGreaterEqual(b[2], a[2])

    def test_dense_tables_shape(self):
        for n in ("5", "6", "7", "8"):
            tb = self.t[n]
            self.assertEqual(len(tb["endpoints"]), 16)
            self.assertEqual(len(tb["rows"]), 27)
            for row in tb["rows"]:
                self.assertTrue(all(x >= y for x, y in zip(row[1:], row[2:])))

    def test_chemical_table_row_counts(self):
        # rows counted in the PDF; Table 10's first three urban cells are one merged "<0.1" cell
        self.assertEqual([len(self.t[n]["rows"]) for n in ("9", "10", "11", "12")], [50, 50, 44, 44])
        self.assertEqual(self.t["10"]["rows"][0], [1.0, 0.1, 0.1])
        self.assertEqual(self.t["11"]["rows"][-1], [50000.0, 25.0, 25.0])

    def test_halfway_rules(self):
        # endpoint halfway -> smaller endpoint; release rate halfway -> larger rate
        self.assertEqual(rmp.closest([0.05, 0.1], 0.075, tie_high=False), 0)
        self.assertEqual(rmp.closest([100, 150], 125, tie_high=True), 1)

    def test_chlorine_uses_its_own_table(self):
        e = rmp.toxic_estimate("62", 5000)  # 500 lb/min
        self.assertEqual([r["table"] for r in e["tables"]], [11])
        self.assertEqual((e["rural_mi"], e["urban_mi"]), (4.7, 2.1))

    def test_ammonia_takes_larger_of_tables_9_and_10(self):
        e = rmp.toxic_estimate("56", 10000)  # 1,000 lb/min: Table 9 1.8/1.2, Table 10 1.6/0.6
        self.assertEqual((e["rural_mi"], e["urban_mi"]), (1.8, 1.2))

    def test_buoyant_or_dense_gas_takes_both(self):
        e = rmp.toxic_estimate("55", 1000)
        self.assertEqual(sorted(r["table"] for r in e["tables"]), ["1/3", "5/7"])
        self.assertEqual(e["rural_mi"], max(r["rural"] for r in e["tables"]))

    def test_pool_duration_depends_on_chemical_not_quantity(self):
        # t = QS / (QS x 1.4 x LF x DF): the 10- or 60-minute choice is fixed per chemical and temperature case
        a, b = rmp.liquid_estimate("22", 1000), rmp.liquid_estimate("22", 600000)
        self.assertEqual(a["duration_min"], b["duration_min"])
        self.assertEqual(a["elevated"]["duration_min"], b["elevated"]["duration_min"])

    def test_footnote_d_liquid_goes_dense_when_hot(self):
        e = rmp.liquid_estimate("38", 10000)   # hydrazine: buoyant at 25 C, dense if elevated
        self.assertEqual(e["tables"][0]["table"], "2/4")
        self.assertEqual(e["elevated"]["tables"][0]["table"], "6/8")   # 1/(1.4 x 0.069 x 0.48) = 21.6 min

    def test_liquid_data_complete(self):
        liq = rmp.oca_data()["toxic_liquids"]
        self.assertEqual(len(liq), 50)
        self.assertEqual((liq["22"]["lfa"], liq["22"]["lfb"], liq["22"]["df"], liq["22"]["endpoint_mg_l"]),
                         (0.047, 0.12, 0.58, 0.0011))
        self.assertFalse(set(liq) & set(rmp.oca_data()["toxic_gases"]))

    def test_cap_flagged(self):
        self.assertTrue(rmp.toxic_estimate("63", 520000)["capped"])

    def test_mixture_is_a_range(self):
        e = rmp.flammable_estimate("155", 100000, ["99998", "99999"])  # ids with no heat of combustion
        self.assertIsNone(e)
        fl = rmp.oca_data()["flammables"]
        ids = [k for k, v in fl.items() if v["name"].startswith(("Propane", "Hydrogen"))][:2]
        e = rmp.flammable_estimate("155", 100000, ids)
        self.assertIsInstance(e["miles"], list)
        self.assertLessEqual(e["miles"][0], e["miles"][1])


FAKE_SUB = {
    "FacilityLatDecDegs": 30.0, "FacilityLongDecDegs": -90.0, "FacilityState": "LA", "LatLongDescription": None,
    "_processes": [{"AltID": "Unit A", "ProgramLevel": 3, "_chemicals": [
        {"ChemicalID": 62, "Quantity": 90000},
        {"ChemicalID": 25, "Quantity": 20000},           # acrylonitrile: toxic liquid, not estimated
        {"ChemicalID": 156, "Quantity": 5000},           # CBI flammable
        {"ChemicalID": 155, "Quantity": 50000, "_flam_mix_chemicals": []},
        {"ChemicalID": 49, "Quantity": None},            # sulfur dioxide with no quantity
        {"ChemicalID": 57, "Quantity": 30000},           # aqueous ammonia: concentration unknown, not estimated
    ]}],
    "DeRegistrationDate": "2025-03-01 00:00:00", "DeregistrationReasonCode": 1}


def est_args(**kw):
    base = dict(id=None, submission=None, refresh=False, receptors=False, chemical=None, quantity_lb=None,
                label=None, lat=None, lon=None, state="LA", limit=40, radius_mi=None, extra=None)
    base.update(kw)
    return argparse.Namespace(**base)


class Estimate(unittest.TestCase):
    def test_classification_and_frame(self):
        names = {"62": "Chlorine", "25": "Acrylonitrile  [2-Propenenitrile]", "156": "CBI Flammable Substance",
                 "155": "Flammable Mixture", "49": "Sulfur dioxide (anhydrous)", "57": "Ammonia (conc 20% or greater)"}
        args = est_args(id="1")
        with mock.patch.object(rmp, "detail", return_value={"EPAFacilityID": "1", "name": "X",
                                                            "submissions": [{"id": 9, "date_val": "2024-01-01"}]}), \
             mock.patch.object(rmp, "submission", return_value=FAKE_SUB), \
             mock.patch.object(rmp, "decode", side_effect=lambda k, c: names.get(str(c), str(c))):
            r = rmp.cmd_estimate(args)
        self.assertEqual([t["chemical"] for t in r["toxic"]], ["Chlorine", "Acrylonitrile"])
        self.assertTrue(r["toxic"][1]["liquid"])
        why = {x["chemical"]: x["why"] for x in r["not_estimated"]}
        self.assertIn("concentration not reported", why["Ammonia (conc 20% or greater)"])
        self.assertIn("CBI", why["CBI Flammable Substance"])
        self.assertIn("Flammable Mixture", why)
        self.assertIn("NOT the facility's worst-case scenario", r["frame"])
        # a missing quantity is skipped, never screened at the tables' smallest row
        self.assertIn("quantity not reported", why["Sulfur dioxide (anhydrous)"])
        self.assertEqual(r["deregistered"], "2025-03-01")

    def test_manual_mode_by_name_and_id(self):
        names = {"62": "Chlorine", "98": "Propane", "56": "Ammonia (anhydrous)", "57": "Ammonia (conc 20% or greater)"}
        with mock.patch.object(rmp, "lookups", return_value={"ChemicalID": names}), \
             mock.patch.object(rmp, "decode", side_effect=lambda k, c: names.get(str(c), str(c))):
            r = rmp.cmd_estimate(est_args(chemical=["chlorine", "98"], quantity_lb=[5000, 50000]))
            self.assertEqual((r["worst_toxic"]["rural_mi"], r["worst_toxic"]["urban_mi"]), (4.7, 2.1))
            self.assertEqual(r["worst_flammable"]["miles"], round(rmp.flammable_miles(50000, 46333), 2))
            self.assertIsNone(r["EPAFacilityID"])
            # "ammonia" is ambiguous (anhydrous and 20% solution); the exact name resolves
            self.assertEqual(rmp.resolve_chemical("Ammonia (anhydrous)"), "56")
            with self.assertRaises(SystemExit):
                rmp.resolve_chemical("ammonia")
            with self.assertRaises(SystemExit):
                rmp.cmd_estimate(est_args(chemical=["chlorine"], quantity_lb=[]))


class Paging(unittest.TestCase):
    def test_repeated_page_stops(self):
        # a layer that ignores resultOffset keeps returning the same page with exceededTransferLimit
        page = b'{"features": [{"attributes": {"OBJECTID": 1, "NAME": "A"}}], "exceededTransferLimit": true}'
        with mock.patch.object(rmp, "_get_plain", return_value=page) as g:
            out = rmp.nces_near("Public_School_Locations_Current", 30.0, -90.0, 5)
        self.assertEqual(len(out), 1)
        self.assertEqual(g.call_count, 2)


class Receptors(unittest.TestCase):
    def test_merge_filter_and_unplaced(self):
        nces = {"Public_School_Locations_Current": [{"NAME": "Near School", "STREET": "1 A St", "CITY": "Norco",
                                                     "LAT": 30.01, "LON": -90.0, "SCHOOLYEAR": "2024-2025"},
                                                    {"NAME": "Corner School", "STREET": "2 B St", "CITY": "Norco",
                                                     "LAT": 30.2, "LON": -90.2, "SCHOOLYEAR": "2024-2025"}]}
        cms = {rmp.CMS_NURSING: [{"provider_name": "CARE HOME", "provider_address": "3 C ST", "citytown": "NORCO",
                                  "latitude": "30.02", "longitude": "-90.0", "processing_date": "2026-11-01"},
                                 {"provider_name": "NO POINT", "latitude": None, "countyparish": "St. Charles"}],
               rmp.CMS_HOSPITAL: [{"facility_id": "190001", "facility_name": "GENERAL", "address": "4 D ST",
                                   "citytown": "NORCO", "state": "LA", "zip_code": "70079", "countyparish": "ST. CHARLES"},
                                  {"facility_id": "190002", "facility_name": "LOST", "address": "5 E ST",
                                   "citytown": "NORCO", "state": "LA", "zip_code": "70079", "countyparish": "ST. CHARLES"}]}
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(rmp, "CACHE", tmp), \
                mock.patch.object(rmp, "nces_near", side_effect=lambda layer, *a: nces.get(layer, [])), \
                mock.patch.object(rmp, "cms_state", side_effect=lambda ds, st: cms[ds]), \
                mock.patch.object(rmp, "geocode_batch", return_value={"190001": [30.0, -90.01]}) as gb:
            r = rmp.receptors_near(30.0, -90.0, 5, ["LA"])
        self.assertEqual([x["name"] for x in r["results"]], ["GENERAL", "Near School", "CARE HOME"])
        self.assertEqual(r["counts"]["hospital"], 1)
        self.assertEqual(sorted(u["name"] for u in r["unplaced"]), ["LOST", "NO POINT"])
        self.assertIn("child care", r["not_covered"])
        self.assertEqual(gb.call_count, 1)

    def test_extra_csv_merged_and_filtered(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "ldoe.csv")
            with open(path, "w") as fh:
                fh.write("Name,Lat,Lon,Kind,Address\nLittle Steps,30.005,-90.0,child care,9 F St\n"
                         "Far Away,31.0,-91.0,child care,\nNo Point,,,child care,10 G St\n")
            with mock.patch.object(rmp, "CACHE", tmp), \
                    mock.patch.object(rmp, "nces_near", return_value=[]), \
                    mock.patch.object(rmp, "cms_state", return_value=[]):
                r = rmp.receptors_near(30.0, -90.0, 5, ["LA"], extra=path)
        self.assertEqual([x["name"] for x in r["results"]], ["Little Steps"])
        self.assertEqual(r["counts"]["child care"], 1)
        self.assertEqual(r["results"][0]["source"], "ldoe.csv")
        self.assertEqual([u["name"] for u in r["unplaced"]], ["No Point"])

    def test_estimate_radius_override(self):
        with mock.patch.object(rmp, "lookups", return_value={"ChemicalID": {"62": "Chlorine"}}), \
                mock.patch.object(rmp, "decode", side_effect=lambda k, c: "Chlorine"), \
                mock.patch.object(rmp, "receptors_near", return_value={"results": []}) as rn:
            r = rmp.cmd_estimate(est_args(chemical=["62"], quantity_lb=[5000], lat=30.0, lon=-90.0,
                                          receptors=True, radius_mi=1.0, extra=None))
        self.assertAlmostEqual(rn.call_args.args[2], 1.0 / rmp.MI_PER_KM)
        self.assertIn("--radius-mi", r["receptors"]["radius_basis"])

    def test_hospital_geocodes_only_new_ids(self):
        hosp = [{"facility_id": "1", "address": "a"}, {"facility_id": "2", "address": "b"}]
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(rmp, "CACHE", tmp), \
                mock.patch.object(rmp, "geocode_batch", side_effect=[{"1": [30, -90]}, {"3": [31, -91]}]) as gb:
            first = rmp.hospital_geocodes("LA", hosp)
            second = rmp.hospital_geocodes("LA", hosp + [{"facility_id": "3", "address": "c"}])
        self.assertEqual(first, {"1": [30, -90], "2": None})
        self.assertEqual([len(c.args[0]) for c in gb.call_args_list], [2, 1])
        self.assertEqual(second["3"], [31, -91])


if __name__ == "__main__":
    unittest.main()
