"""Offline tests for screen.py: tiers, footprint distances, handles and the FEDERAL-NEXUS.md render.

Run: python3 -B -m unittest discover -s skills/federal-nexus/tests
No network: the cache is built from invented rows in the federal_projects.py layout, and the one
levee route is written into the route cache so nothing is fetched.
"""
import contextlib
import datetime
import importlib.util
import io
import json
import os
import shutil
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "scripts")
spec = importlib.util.spec_from_file_location("screen", os.path.join(SCRIPTS, "screen.py"))
sc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sc)
fp = sc.fp

TODAY = datetime.date(2026, 12, 8)
FETCHED = "2026-12-08T19:00:00+00:00"
CONTACT_M = 0.25 * sc.MI
LEVEE = [[[-90.40, 29.89], [-90.40, 29.91]]]


def square(lon, lat, half_deg):
    return [[lon - half_deg, lat - half_deg], [lon - half_deg, lat + half_deg],
            [lon + half_deg, lat + half_deg], [lon + half_deg, lat - half_deg],
            [lon - half_deg, lat - half_deg]]


def cims_feature(pid, name, sponsor, program, ring):
    a = {"CPRA_Polys_WGS84.STATE_ID": pid, "CPRA_Polys_WGS84.CUP_STATUS": "Active",
         "CPRA_Polys_WGS84.ACRES": 1.0, "Project_Status_List.Project_ID": pid,
         "Project_Status_List.Project_Name": name, "Project_Status_List.Federal_Sponsor": sponsor,
         "Project_Status_List.CPRA_Program": program, "Project_Status_List.CPRA_Project_Phase": "O&M",
         "Project_Status_List.Basin": "Barataria", "Project_Status_List.PPL": 9999}
    return {"attributes": a, "geometry": {"rings": [ring]}}


PARISHES = {"22089": {"name": "St. Charles Parish", "bbox": [-90.6, 29.6, -90.1, 30.1],
                      "rings": [square(-90.35, 29.85, 0.25)]}}


def row(source, **kw):
    r = {"source": source, "id": "X", "name": "Thing", "agency_or_sponsor": "", "program": "",
         "federal_flag": "yes", "distance_m": "5000", "area_acres": ""}
    r.update(kw)
    return r


class Classify(unittest.TestCase):
    def test_levee_in_contact_is_a_likely_408_handle(self):
        c = sc.classify(row("nld", distance_m="100", agency_or_sponsor="Levee District"), CONTACT_M)
        self.assertEqual((c["tier"], c["status"]), ("a", "likely, unverified"))
        self.assertIn("408", c["authority"])
        self.assertIn("Levee District", c["agency"])

    def test_levee_beyond_contact_is_scope_only(self):
        c = sc.classify(row("nld", distance_m="1000"), CONTACT_M)
        self.assertEqual(c["tier"], "b")
        self.assertIn("333.18(c)(3)(i)", c["authority"])

    def test_channel_overlap(self):
        c = sc.classify(row("ncf", distance_m="0"), CONTACT_M)
        self.assertEqual(c["tier"], "a")
        self.assertIn("Section 10", c["authority"])
        self.assertIn("overlaps", c["note"])

    def test_boem_gomesa_is_leverage_only(self):
        # BOEM is on the federal sponsor list, so the row is flagged federal; disbursing GOMESA
        # shares is still not a federal decision or a federal work.
        c = sc.classify(row("cims_cpra", agency_or_sponsor="BOEM", program="GOMESA", distance_m="0"), CONTACT_M)
        self.assertEqual(c["tier"], "c")

    def test_non_federal_programs(self):
        gomesa = sc.classify(row("cims_cpra", federal_flag="no", program="GOMESA"), CONTACT_M)
        restore = sc.classify(row("cims_cpra", federal_flag="no", program="RESTORE"), CONTACT_M)
        nrda = sc.classify(row("cims_cpra", federal_flag="no", program="NRDA"), CONTACT_M)
        state = sc.classify(row("cims_cpra", federal_flag="no", program="STATE"), CONTACT_M)
        self.assertEqual(gomesa["tier"], "c")
        self.assertEqual(restore["tier"], "b")
        self.assertIn("bucket", restore["note"])
        self.assertIn("990.23", nrda["note"])
        self.assertEqual(state["tier"], "")

    def test_basin_scale_polygon_is_weak(self):
        c = sc.classify(row("cims_cpra", agency_or_sponsor="USACE", program="WRDA", distance_m="0",
                            area_acres="900000"), CONTACT_M)
        self.assertEqual(c["tier"], "b")
        self.assertIn("basin-scale", c["note"])
        self.assertNotIn("408 applies", c["note"])
        near = sc.classify(row("cims_cpra", agency_or_sponsor="USACE", program="WRDA", distance_m="700",
                               area_acres="160000"), CONTACT_M)
        self.assertIn("near a basin-scale", near["note"])

    def test_corps_project_in_contact_flags_408_check(self):
        c = sc.classify(row("cims_cpra", agency_or_sponsor="USACE", program="WRDA", distance_m="50",
                            area_acres="300"), CONTACT_M)
        self.assertEqual(c["tier"], "b")
        self.assertIn("408 applies", c["note"])


class Age(unittest.TestCase):
    def test_utc_fetch_ahead_of_local_today_is_zero(self):
        self.assertEqual(fp.age_days({"fetched_at": "2026-12-09T02:38:00+00:00"}, TODAY), 0)


class Footprint(unittest.TestCase):
    def test_edge_distance_beats_centroid(self):
        # Footprint spans lon -90.399 to -90.391; the levee runs along lon -90.40, about 97 m west.
        rings = [square(-90.395, 29.90, 0.004)]
        d = sc.edge_distance(sc.densify(rings), rings, "line", LEVEE)
        self.assertAlmostEqual(d, 96.5, delta=5)
        self.assertGreater(fp.distance_m(29.90, -90.395, "line", LEVEE), 450)

    def test_overlaps_are_zero(self):
        rings = [square(-90.30, 29.90, 0.01)]
        big = [square(-90.30, 29.90, 0.1)]
        small = [square(-90.30, 29.90, 0.001)]
        samples = sc.densify(rings)
        self.assertEqual(sc.edge_distance(samples, rings, "polygon", big), 0.0)
        self.assertEqual(sc.edge_distance(samples, rings, "polygon", small), 0.0)

    def test_densify_spacing(self):
        rings = [square(-90.30, 29.90, 0.01)]
        pts = sc.densify(rings, 100.0)
        # Perimeter about 2 x (1931 + 2211) m, so at least 83 samples.
        self.assertGreaterEqual(len(pts), 83)

    def test_read_footprint_multipolygon(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        path = os.path.join(tmp, "site.geojson")
        with open(path, "w") as f:
            json.dump({"type": "FeatureCollection", "features": [
                {"type": "Feature", "geometry": {"type": "MultiPolygon", "coordinates": [
                    [square(-90.3, 29.9, 0.01)], [square(-90.2, 29.9, 0.01)]]}}]}, f)
        self.assertEqual(len(sc.read_footprint(path)), 2)
        with open(path, "w") as f:
            json.dump({"type": "Point", "coordinates": [-90.3, 29.9]}, f)
        with self.assertRaises(ValueError):
            sc.read_footprint(path)


class Handles(unittest.TestCase):
    def write(self, text):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        path = os.path.join(tmp, "handles.csv")
        with open(path, "w") as f:
            f.write(",".join(sc.HANDLE_FIELDS) + "\n" + text)
        return path

    def test_infer_kind(self):
        self.assertEqual(sc.infer_kind("26 USC 45Q carbon oxide sequestration credit"), "tax-credit")
        self.assertEqual(sc.infer_kind("33 USC 408 permission"), "408")
        self.assertEqual(sc.infer_kind("CWA Section 404 permit"), "cwa404")
        self.assertEqual(sc.infer_kind("RHA Section 10"), "rha10")
        self.assertEqual(sc.infer_kind("DOE loan guarantee"), "funding")
        self.assertEqual(sc.infer_kind("FERC certificate"), "licence")
        self.assertEqual(sc.infer_kind("parish rezoning"), "other")

    def test_read_and_tier(self):
        path = self.write('Fill in wetlands,USACE MVN,CWA 404,,confirmed,JD letter,2026-10-01,\n'
                          'Carbon capture,IRS,45Q,,likely,press release,,\n'
                          'DOE grant,DOE,,funding,none,USAspending search,2026-12-08,no award found\n')
        hs = sc.read_handles(path)
        self.assertEqual([h["kind"] for h in hs], ["cwa404", "tax-credit", "funding"])
        entries = [sc.handle_entry(h) for h in hs]
        self.assertEqual([e["tier"] for e in entries], ["a", "c", "none"])
        self.assertEqual(entries[0]["evidence"], "JD letter (2026-10-01)")
        self.assertEqual(sc.handle_status(entries), "confirmed")
        self.assertEqual(sc.handle_status(entries[1:]), "none found")

    def test_bad_status_is_refused(self):
        path = self.write("Fill,USACE,404,cwa404,probable,,,\n")
        with self.assertRaisesRegex(ValueError, "line 2: status"):
            sc.read_handles(path)


class ScreenRun(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.environ["FEDERAL_NEXUS_CACHE"] = self.tmp
        cims = [cims_feature("BA-0001", "Diversion", "USACE", "WRDA", square(-90.30, 29.90, 0.1)),
                cims_feature("BA-0200", "Shares", "BOEM", "GOMESA", square(-90.39, 29.90, 0.002)),
                cims_feature("BA-0050", "State marsh", "N/A", "STATE", square(-90.38, 29.90, 0.002))]
        rows, geoms = fp.cims_rows(cims, FETCHED, PARISHES)
        fp.write_index("cims_cpra", rows, geoms)
        fp.write_index("nld", [fp.nld_row({"systemId": 11, "name": "Federal levee", "coords": "-90.40,29.90",
                                           "lengthInMiles": 2, "sponsors": "Levee District",
                                           "systemAuthorization": "USACE Federally Authorized, USACE Operated & "
                                                                  "Maintained"}, FETCHED)])
        fp.write_index("ncf", [{"source": "ncf", "id": "CEMVN_MR_01", "name": "Sheet 1", "federal_flag": "yes",
                                "fetched_at": FETCHED}],
                       {"CEMVN_MR_01": {"kind": "polygon", "parts": [square(-90.0, 29.5, 0.01)]}})
        route = os.path.join(self.tmp, "routes", "nld", "11.json")
        os.makedirs(os.path.dirname(route))
        with open(route, "w") as f:
            json.dump({"system_id": "11", "fetched_at": FETCHED, "parts": LEVEE}, f)
        self.site = os.path.join(self.tmp, "site.geojson")
        with open(self.site, "w") as f:
            json.dump({"type": "Polygon", "coordinates": [square(-90.395, 29.90, 0.004)]}, f)

    def tearDown(self):
        os.environ.pop("FEDERAL_NEXUS_CACHE")
        shutil.rmtree(self.tmp)

    def run_main(self, *args):
        out = os.path.join(self.tmp, "FEDERAL-NEXUS.md")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = sc.main([*args, "--out", out, "--today", "2026-12-08", "--project", "Test site"])
        text = ""
        if code == 0:
            with open(out) as f:
                text = f.read()
        return code, text, err.getvalue()

    def test_footprint_screen(self):
        code, text, _ = self.run_main("--footprint", self.site)
        self.assertEqual(code, 0)
        self.assertIn("**Handle status: likely, unverified.**", text)
        self.assertIn("pre-application letter", text)
        tier_a = text[text.index("## Tier (a)"):text.index("## Tier (b)")]
        tier_b = text[text.index("## Tier (b)"):text.index("## Tier (c)")]
        tier_c = text[text.index("## Tier (c)"):text.index("## Checked")]
        self.assertIn("Federally authorized levee system: Federal levee", tier_a)
        self.assertIn("BA-0001", tier_b)
        self.assertIn("basin-scale", tier_b)
        self.assertIn("BA-0200", tier_c)
        # Not federal and not asked for with --all.
        self.assertNotIn("BA-0050", text)
        self.assertIn("No ncf row within 3.0 mi", text)

    def test_handles_and_all(self):
        handles = os.path.join(self.tmp, "handles.csv")
        with open(handles, "w") as f:
            f.write(",".join(sc.HANDLE_FIELDS) + "\nFill,USACE MVN,CWA 404,cwa404,confirmed,PN MVN-2026-0001,,\n"
                    "DOE grant,DOE,,funding,none,USAspending,2026-12-08,parent not searched\n")
        code, text, _ = self.run_main("--footprint", self.site, "--handles", handles, "--all")
        self.assertEqual(code, 0)
        self.assertIn("**Handle status: confirmed.**", text)
        self.assertIn("DOE grant (DOE): checked, none. USAspending (2026-12-08). Limits: parent not searched.", text)
        # STATE money is still not a federal row, --all or not.
        self.assertNotIn("BA-0050", text)

    def test_point_screen_and_no_handle(self):
        code, text, _ = self.run_main("--point", "29.5", "-91.5", "--radius-mi", "1",
                                      "--trigger", "a Corps permit for the dock")
        self.assertEqual(code, 0)
        self.assertIn("**Handle status: none found.**", text)
        self.assertIn("Likely future trigger: a Corps permit for the dock.", text)

    def test_point_rows_merge_keeps_nearest(self):
        rows = sc.point_rows([(29.90, -90.30), (29.90, -90.405)], 0.5, ["nld", "ncf"], False, TODAY)
        nld = [r for r in rows if r["source"] == "nld"]
        self.assertEqual(len(nld), 1)
        self.assertEqual(nld[0]["within_radius"], "yes")
        self.assertEqual(len([r for r in rows if r["source"] == "ncf"]), 1)

    def test_bad_input_exit_code(self):
        bad = os.path.join(self.tmp, "bad.geojson")
        with open(bad, "w") as f:
            json.dump({"type": "Point", "coordinates": [0, 0]}, f)
        code, _, err = self.run_main("--footprint", bad)
        self.assertEqual(code, 2)
        self.assertIn("no Polygon", err)


if __name__ == "__main__":
    unittest.main()
