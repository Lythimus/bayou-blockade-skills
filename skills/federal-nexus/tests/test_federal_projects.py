"""Offline tests for federal_projects.py: parsers, geometry, staleness math and the near contract.

Run: python3 -B -m unittest discover -s skills/federal-nexus/tests
No network. Fixture rows copy the field layout of each source as observed on 2026-12-08 (NLD
systems/query and system/<id>/route, CIMS CPRA_Projects, OpenFEMA HmaSubapplications v2);
names, ids and shapes are invented.
"""
import contextlib
import csv
import datetime
import importlib.util
import io
import json
import os
import re
import shutil
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.join(HERE, "..")
spec = importlib.util.spec_from_file_location("fp", os.path.join(SKILL, "scripts", "federal_projects.py"))
fp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fp)

TODAY = datetime.date(2026, 12, 8)
FETCHED = "2026-12-08T19:00:00+00:00"


def square(lon, lat, half_deg):
    return [[lon - half_deg, lat - half_deg], [lon - half_deg, lat + half_deg],
            [lon + half_deg, lat + half_deg], [lon + half_deg, lat - half_deg],
            [lon - half_deg, lat - half_deg]]


class Geometry(unittest.TestCase):
    def test_inside_polygon_is_zero(self):
        self.assertEqual(fp.distance_m(29.9, -90.3, "polygon", [square(-90.3, 29.9, 0.01)]), 0.0)

    def test_distance_to_edge(self):
        # Edge at lat 29.91; the point is 0.01 deg of latitude north of it, about 1105 m.
        d = fp.distance_m(29.92, -90.3, "polygon", [square(-90.3, 29.9, 0.01)])
        self.assertAlmostEqual(d, 1105.4, delta=5)

    def test_line_and_point(self):
        line = [[[-90.31, 29.9], [-90.29, 29.9]]]
        self.assertAlmostEqual(fp.distance_m(29.91, -90.3, "line", line), 1105.4, delta=5)
        self.assertAlmostEqual(fp.distance_m(29.91, -90.3, "point", [[[-90.3, 29.9]]]), 1105.4, delta=5)

    def test_hole_is_outside(self):
        outer, hole = square(-90.3, 29.9, 0.02), square(-90.3, 29.9, 0.005)
        self.assertAlmostEqual(fp.distance_m(29.9, -90.3, "polygon", [outer, hole]), 482.5, delta=3)

    def test_area_acres(self):
        # About 1.93 km x 2.22 km at this latitude.
        acres = fp.area_acres([square(-90.3, 29.9, 0.01)])
        self.assertAlmostEqual(acres, 1.9302 * 2.2108 * 247.105, delta=8)

    def test_topojson_quantized_and_raw(self):
        quant = {"transform": {"scale": [0.5, 0.5], "translate": [100, 200]},
                 "arcs": [[[0, 0], [2, 2], [2, 0]]]}
        self.assertEqual(fp.topojson_lines(quant), [[[100.0, 200.0], [101.0, 201.0], [102.0, 201.0]]])
        self.assertEqual(fp.topojson_lines({"arcs": [[[1, 2, 9, 0], [3, 4, 9, 1]]]}), [[[1, 2], [3, 4]]])

    def test_nld_route_reprojects_and_thins(self):
        # NLD routes come in EPSG:3857 with z and m values; two vertices 1 m apart collapse.
        x0, y0 = -10054430.54, 3494779.25
        payload = {"id": 1, "geometry": {"type": "Topology", "arcs": [[
            [x0, y0, 26.8, 0], [x0 + 1, y0, 26.8, 1], [x0 + 500, y0, 26.8, 500], [x0 + 1000, y0, 26.8, 1000]]]}}
        parts = fp.nld_route_parts(payload)
        self.assertEqual(len(parts[0]), 3)
        lon, lat = parts[0][0]
        self.assertAlmostEqual(lon, -90.321, delta=0.01)
        self.assertAlmostEqual(lat, 29.931, delta=0.01)


class Names(unittest.TestCase):
    def test_norm_parish(self):
        for s in ("St. Charles Parish", "ST. CHARLES PARISH", "Saint Charles", "st charles"):
            self.assertEqual(fp.norm_parish(s), "st charles")
        self.assertEqual(fp.norm_parish("St. John the Baptist"), "st john the baptist")

    def test_parish_list(self):
        self.assertEqual(fp.parish_list("Ascension, St. Charles; St. James"),
                         ["Ascension", "St. Charles", "St. James"])


class Staleness(unittest.TestCase):
    def test_add_months_clamps(self):
        self.assertEqual(fp.add_months(datetime.date(2026, 8, 31), 6), datetime.date(2027, 2, 28))
        self.assertEqual(fp.add_months(datetime.date(2027, 8, 31), 6), datetime.date(2028, 2, 29))
        self.assertEqual(fp.add_months(datetime.date(2026, 12, 8), 12), datetime.date(2027, 12, 8))

    def test_cadence(self):
        self.assertEqual(fp.cadence_months("6m"), 6)
        self.assertEqual(fp.cadence_months("1y"), 12)
        self.assertIsNone(fp.cadence_months("live"))
        self.assertIsNone(fp.cadence_months("-"))

    def test_backdated_cache_is_flagged(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        os.environ["FEDERAL_NEXUS_CACHE"] = tmp
        self.addCleanup(os.environ.pop, "FEDERAL_NEXUS_CACHE")
        fp.write_index("nld", [{"source": "nld", "id": "1", "fetched_at": "2026-01-02T00:00:00+00:00"}])
        sources = {
            "nld": {"source": "nld", "status": "live", "refresh_cadence": "6m", "last_verified": "2026-12-08"},
            "ncf": {"source": "ncf", "status": "live", "refresh_cadence": "6m", "last_verified": "2026-05-01"},
            "usaspending": {"source": "usaspending", "status": "live-query", "refresh_cadence": "live",
                            "last_verified": "2026-12-08"},
        }
        rep = {r["source"]: r for r in fp.stale_report(TODAY, sources)}
        self.assertIn("cache stale (due 2026-07-02)", rep["nld"]["flags"])
        self.assertNotIn("re-verify", rep["nld"]["flags"])
        self.assertEqual(rep["nld"]["age_days"], 340)
        self.assertIn("re-verify endpoint (due 2026-11-01)", rep["ncf"]["flags"])
        self.assertIn("no cache", rep["ncf"]["flags"])
        self.assertEqual(rep["usaspending"]["flags"], "ok")

    def test_sources_csv_is_complete(self):
        rows = fp.read_sources()
        for name in fp.REFRESHERS:
            self.assertEqual(rows[name]["status"], "live", name)
        for r in rows.values():
            self.assertIn(r["status"], {"live", "live-query", "covered", "hand-run", "dead"}, r["source"])
            if r["status"] in ("live", "covered"):
                self.assertIsNotNone(fp.cadence_months(r["refresh_cadence"]), r["source"])
                self.assertRegex(r["last_verified"], r"^\d{4}-\d{2}-\d{2}$", r["source"])


def cims_feature(pid, name, sponsor, program, basin, ring):
    a = {"CPRA_Polys_WGS84.STATE_ID": pid, "CPRA_Polys_WGS84.CUP_STATUS": "Active",
         "CPRA_Polys_WGS84.ACRES": 1.0, "Project_Status_List.Project_ID": pid,
         "Project_Status_List.Project_Name": name, "Project_Status_List.Federal_Sponsor": sponsor,
         "Project_Status_List.CPRA_Program": program, "Project_Status_List.CPRA_Project_Phase": "O&M",
         "Project_Status_List.Basin": basin, "Project_Status_List.PPL": 9999}
    return {"attributes": a, "geometry": {"rings": [ring]}}


PARISHES = {"22089": {"name": "St. Charles Parish", "bbox": [-90.6, 29.6, -90.1, 30.1],
                      "rings": [square(-90.35, 29.85, 0.25)]},
            "22051": {"name": "Jefferson Parish", "bbox": [-90.1, 29.6, -89.9, 30.1],
                      "rings": [[[-90.1, 29.6], [-90.1, 30.1], [-89.9, 30.1], [-89.9, 29.6], [-90.1, 29.6]]]}}


class Parsers(unittest.TestCase):
    def test_cims_merges_polygons_and_flags_by_sponsor(self):
        feats = [cims_feature("BA-0001", "Diversion", "USACE", "WRDA", "Barataria", square(-90.3, 29.9, 0.01)),
                 cims_feature("BA-0001", "Diversion", "USACE", "WRDA", "Barataria", square(-90.0, 29.9, 0.01)),
                 cims_feature("BA-0099", "Marsh", "N/A", "RESTORE", "Barataria", square(-90.4, 29.8, 0.01))]
        rows, geoms = fp.cims_rows(feats, FETCHED, PARISHES)
        by = {r["id"]: r for r in rows}
        self.assertEqual(len(rows), 2)
        self.assertEqual(len(geoms["BA-0001"]["parts"]), 2)
        self.assertEqual(by["BA-0001"]["federal_flag"], "yes")
        self.assertEqual(by["BA-0001"]["parish"], "Jefferson Parish; St. Charles Parish")
        self.assertEqual(by["BA-0099"]["federal_flag"], "no")
        self.assertEqual(by["BA-0099"]["program"], "RESTORE")
        self.assertTrue(by["BA-0001"]["source_url"].endswith("projID=BA-0001"))

    def test_coastwide(self):
        feats = [cims_feature("LA-0030", "Monitoring", "USGS", "CWPPRA", "Coastwide", square(-90.3, 29.9, 0.2))]
        rows, _ = fp.cims_rows(feats, FETCHED, PARISHES)
        self.assertTrue(fp.is_coastwide(rows[0]))
        self.assertFalse(fp.is_coastwide({"source": "ncf", "extra": '{"Basin":"Coastwide"}'}))

    def test_nld_row(self):
        r = fp.nld_row({"systemId": 4405000526, "name": "River West Bank", "coords": "-90.35,29.95",
                        "counties": "Ascension, St. Charles", "sponsors": "Levee District",
                        "systemAuthorization": "USACE Federally Authorized, USACE Operated & Maintained",
                        "lengthInMiles": 58.39, "ripStatus": "NA"}, FETCHED)
        self.assertEqual((r["federal_flag"], r["parish"], r["lat"]), ("yes", "Ascension; St. Charles", "29.950000"))
        local = fp.nld_row({"systemId": 3, "name": "Guide", "coords": "-90.3,29.9",
                            "systemAuthorization": "Locally Constructed, Locally Operated and Maintained"}, FETCHED)
        self.assertEqual(local["federal_flag"], "no")

    def test_hma_row(self):
        r = fp.hma_row({"subapplicationIdentifier": "DR-1786-0071-R", "program": "Hazard Mitigation Grant Program",
                        "subapplicantName": "St. Charles (Parish)", "benefitingCounties": "St. Charles",
                        "status": "Closed", "primaryActivity": "Retrofit", "totalObligatedAmount": None,
                        "federalShareAmount": 1000.5}, FETCHED)
        self.assertEqual((r["amount"], r["geometry_basis"], r["name"]),
                         ("1000.50", "parish-only", "Retrofit - St. Charles (Parish)"))

    def test_usaspending_sub_rows(self):
        sent = []

        def fake(url, body=None, **kw):
            sent.append(body)
            return {"results": [{"Sub-Award ID": " ", "Sub-Awardee Name": "ST CHARLES PARISH",
                                 "Sub-Award Amount": 5648301, "Sub-Award Date": "2016-12-21",
                                 "Sub-Award Description": "4080-089-0002 \nMAGNOLIA PUMP STATION",
                                 "Prime Award ID": "4080DRLAP0000005",
                                 "Prime Recipient Name": "HOMELAND SECURITY AND EMERGENCY PRE",
                                 "Awarding Sub Agency": "Federal Emergency Management Agency",
                                 "prime_award_generated_internal_id": "ASST_NON_4080DRLAP0000005_070"}] * 2}
        orig = fp.get_json
        fp.get_json = fake
        try:
            rows = fp.usaspending_sub_rows("22089", TODAY, listings=["97.039"])
        finally:
            fp.get_json = orig
        self.assertTrue(sent[0]["subawards"])
        self.assertEqual(sent[0]["filters"]["place_of_performance_locations"][0]["county"], "089")
        self.assertEqual(len(rows), 1, "an exact repeat of a subaward report is dropped")
        r = rows[0]
        self.assertEqual((r["source"], r["id"], r["amount"], r["name"]),
                         ("usaspending_sub", "4080DRLAP0000005", "5648301.00",
                          "4080-089-0002 MAGNOLIA PUMP STATION"))
        self.assertEqual(r["authorization"], "ST CHARLES PARISH via HOMELAND SECURITY AND EMERGENCY PRE")
        self.assertTrue(r["source_url"].endswith("ASST_NON_4080DRLAP0000005_070"))


class NearContract(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.environ["FEDERAL_NEXUS_CACHE"] = self.tmp
        cims = [cims_feature("BA-0001", "Diversion", "USACE", "WRDA", "Barataria", square(-90.30, 29.90, 0.01)),
                cims_feature("BA-0050", "State marsh", "N/A", "STATE", "Barataria", square(-90.30, 29.95, 0.005)),
                cims_feature("LA-0030", "Monitoring", "USGS", "CWPPRA", "Coastwide", square(-90.3, 29.9, 0.3))]
        rows, geoms = fp.cims_rows(cims, FETCHED, PARISHES)
        fp.write_index("cims_cpra", rows, geoms)
        nld = [fp.nld_row({"systemId": 11, "name": "Federal levee", "coords": "-90.40,29.90", "lengthInMiles": 2,
                           "systemAuthorization": "USACE Federally Authorized, USACE Operated & Maintained"}, FETCHED),
               fp.nld_row({"systemId": 12, "name": "Far levee", "coords": "-91.50,30.50", "lengthInMiles": 1,
                           "systemAuthorization": "USACE Federally Authorized, USACE Operated & Maintained"}, FETCHED)]
        fp.write_index("nld", nld)
        fp.write_index("ncf", [{"source": "ncf", "id": "CEMVN_MR_01", "name": "Sheet 1", "federal_flag": "yes",
                                "fetched_at": FETCHED}],
                       {"CEMVN_MR_01": {"kind": "polygon", "parts": [square(-90.0, 29.5, 0.01)]}})
        hma = [fp.hma_row({"subapplicationIdentifier": "A", "benefitingCounties": "ST. CHARLES PARISH",
                           "program": "FMA"}, FETCHED),
               fp.hma_row({"subapplicationIdentifier": "B", "benefitingCounties": "Statewide",
                           "program": "HMGP"}, FETCHED),
               fp.hma_row({"subapplicationIdentifier": "C", "benefitingCounties": "St. Charles, Jefferson",
                           "program": "HMGP"}, FETCHED)]
        fp.write_index("openfema_hma", hma)
        fp.write_index("parishes", [{"source": "parishes", "id": k, "fetched_at": FETCHED} for k in PARISHES],
                       PARISHES)
        self.fetched_routes = []

    def tearDown(self):
        os.environ.pop("FEDERAL_NEXUS_CACHE")
        shutil.rmtree(self.tmp)

    def route(self, system_id):
        self.fetched_routes.append(system_id)
        return {"11": [[[-90.40, 29.89], [-90.40, 29.91]]]}.get(system_id)

    def test_near_contract(self):
        out = fp.near(29.90, -90.30, 1.0, list(fp.GEOM_SOURCES), False, TODAY, route_fetch=self.route)
        self.assertEqual(list(out[0]), fp.OUT_FIELDS)
        ids = [(o["source"], o["id"], o["within_radius"]) for o in out]
        self.assertEqual(ids[0], ("cims_cpra", "BA-0001", "yes"))
        self.assertEqual(out[0]["distance_m"], "0")
        # Not federal, and coastwide: both left out by default.
        self.assertNotIn("BA-0050", [o["id"] for o in out])
        self.assertNotIn("LA-0030", [o["id"] for o in out])
        # Nothing within a mile for nld or ncf, so the nearest of each is reported as a negative.
        nld = [o for o in out if o["source"] == "nld"]
        self.assertEqual((nld[0]["id"], nld[0]["within_radius"], nld[0]["geometry_basis"]), ("11", "no", "line"))
        self.assertAlmostEqual(float(nld[0]["distance_m"]), 9650, delta=60)
        ncf = [o for o in out if o["source"] == "ncf"]
        self.assertEqual(ncf[0]["within_radius"], "no")
        # The far system is ruled out by its length bound without fetching its route.
        self.assertEqual(self.fetched_routes, ["11"])
        self.assertEqual(out[0]["age_days"], 0)

    def test_near_all_and_coastwide(self):
        out = fp.near(29.95, -90.30, 0.5, ["cims_cpra"], True, TODAY, route_fetch=self.route, coastwide=True)
        self.assertEqual({o["id"] for o in out if o["within_radius"] == "yes"}, {"BA-0050", "LA-0030"})

    def test_in_parish_matches_free_text(self):
        p, out = fp.in_parish("st charles", ["openfema_hma", "nld", "cims_cpra"], False, False, TODAY)
        self.assertEqual(p["name"], "St. Charles Parish")
        hma = sorted(o["id"] for o in out if o["source"] == "openfema_hma")
        self.assertEqual(hma, ["A", "C"])
        self.assertIn("BA-0001", [o["id"] for o in out])

    def test_print_header_matches_skill_contract(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            fp.main(["--print-header"])
        cols = buf.getvalue().strip().split(",")
        self.assertEqual(cols, fp.OUT_FIELDS)
        with open(os.path.join(SKILL, "SKILL.md")) as f:
            text = f.read()
        block = text[text.index("<!-- near-contract -->"):text.index("<!-- /near-contract -->")]
        self.assertEqual(re.findall(r"^\| `([a-z_]+)` \|", block, re.M), fp.OUT_FIELDS)


if __name__ == "__main__":
    unittest.main()
