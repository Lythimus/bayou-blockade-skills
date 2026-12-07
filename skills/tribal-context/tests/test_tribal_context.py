"""Offline tests for tribal_context.py (no network)."""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import tribal_context as tc  # noqa: E402

SQUARE = {"rings": [[[-90.01, 30.01], [-89.99, 30.01], [-89.99, 29.99], [-90.01, 29.99], [-90.01, 30.01]]]}


class Registry(unittest.TestCase):
    def setUp(self):
        self.reg = tc.load_registry()

    def test_fifteen_tribes_four_federal(self):
        rec = [t["recognition"] for t in self.reg["tribes"]]
        self.assertEqual(len(rec), 15)
        self.assertEqual(rec.count("federal"), 4)

    def test_ten_sdtsas_and_one_tribe_without_area(self):
        codes = [t["aiannh"] for t in self.reg["tribes"] if t["aiannh"] and t["aiannh"].startswith("9")]
        self.assertEqual(len(codes), 10)
        none = [t["name"] for t in self.reg["tribes"] if not t["aiannh"]]
        self.assertEqual(none, ["Louisiana Band of Choctaw Indians"])

    def test_parish_match_strips_suffix(self):
        names = {t["name"] for t in tc.registry_in_parish(self.reg, "Terrebonne Parish")}
        self.assertIn("United Houma Nation", names)
        self.assertIn("Pointe-au-Chien Indian Tribe", names)
        self.assertEqual(tc.registry_in_parish(self.reg, "St. Charles Parish"), [])


class Areas(unittest.TestCase):
    def setUp(self):
        self.by_code = tc.registry_by_code(tc.load_registry())

    def test_inside_is_zero_and_edge_distance(self):
        self.assertEqual(tc.distance_mi(30.0, -90.0, SQUARE), 0.0)
        self.assertAlmostEqual(tc.distance_mi(30.02, -90.0, SQUARE), 0.69, places=2)

    def test_reservation_and_trust_land_merge_and_out_of_state_split(self):
        feats = [
            ("reservation", {"attributes": {"AIANNH": "4315", "BASENAME": "Tunica-Biloxi"}, "geometry": SQUARE}),
            ("off-reservation trust land", {"attributes": {"AIANNH": "4315", "BASENAME": "Tunica-Biloxi"},
                                            "geometry": SQUARE}),
            ("reservation", {"attributes": {"AIANNH": "2300", "BASENAME": "Mississippi Choctaw"}, "geometry": SQUARE}),
        ]
        la, other = tc.merge_areas(30.0, -90.0, feats, self.by_code)
        self.assertEqual([r["aiannh"] for r in la], ["4315"])
        self.assertEqual(la[0]["kinds"], ["reservation", "off-reservation trust land"])
        self.assertEqual(la[0]["tribe"], "Tunica-Biloxi Tribe of Louisiana")
        self.assertEqual([r["name"] for r in other], ["Mississippi Choctaw"])


class Tribes(unittest.TestCase):
    def test_tdat_name_matches_registry_and_bases_accumulate(self):
        reg = tc.load_registry()
        near = {"areas": [{"aiannh": "9960", "kinds": ["SDTSA"], "distance_mi": 0.0,
                           "census_name": "United Houma Nation SDTSA"}]}
        tdat = {"tribes": [{"tribe": "Chitimacha Tribe of Louisiana", "contacts": []},
                           {"tribe": "Choctaw Nation of Oklahoma", "contacts": []}]}
        rows = tc.build_tribes(reg, "Terrebonne Parish", near, {"areas": []}, tdat)
        by = {r["tribe"]: r for r in rows}
        self.assertTrue(by["Chitimacha Tribe of Louisiana"]["registry"])
        self.assertFalse(by["Choctaw Nation of Oklahoma"]["registry"])
        uhn = by["United Houma Nation"]["bases"]
        self.assertTrue(any("GOIA" in b for b in uhn))
        self.assertTrue(any("contains the point" in b for b in uhn))
        # Louisiana registry tribes sort ahead of out-of-state TDAT tribes.
        self.assertEqual(rows[-1]["tribe"], "Choctaw Nation of Oklahoma")


class Acs(unittest.TestCase):
    def test_parse_flags_unreliable_and_sentinels(self):
        b02010 = [{"GEO_ID": "1400000US22089060100", "NAME": "Tract 601", "B02010_001E": "121",
                   "B02010_001M": "112"},
                  {"GEO_ID": "1400000US22089062700", "NAME": "Tract 627", "B02010_001E": "500",
                   "B02010_001M": "-555555555"}]
        b02001 = [{"GEO_ID": "1400000US22089060100", "B02001_001E": "2074", "B02001_001M": "286",
                   "B02001_004E": "19", "B02001_004M": "20"}]
        rows = tc.parse_acs(b02010, b02001)
        self.assertEqual(rows[0]["geoid"], "22089060100")
        self.assertFalse(rows[0]["aian_alone_or_combo"]["unreliable"])
        self.assertTrue(rows[0]["aian_alone"]["unreliable"])
        self.assertIsNone(rows[1]["aian_alone_or_combo"]["moe"])
        self.assertIsNone(rows[1]["total_pop"]["estimate"])


class NativeLand(unittest.TestCase):
    def test_parse_names_and_category_only(self):
        feats = [{"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [[[0, 0]]]},
                  "properties": {"Name": "Chitimacha", "Slug": "chitimacha-2", "ID": 1, "color": "#fff",
                                 "description": "https://native-land.ca/maps/territories/chitimacha-2"}}]
        rows = tc.parse_native_land(feats)
        self.assertEqual(rows, [{"name": "Chitimacha", "category": "territories",
                                 "url": "https://native-land.ca/maps/territories/chitimacha-2"}])

    def test_no_key_is_not_checked(self):
        self.assertEqual(tc.native_land_check(30.0, -90.0, None)["status"], "not_checked")

    def test_credential_reads_file_and_skips_placeholder(self):
        old = os.environ.pop("NATIVE_LAND_API_KEY", None)
        try:
            with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as f:
                f.write("## Native Land\n\nNATIVE_LAND_API_KEY: <key>\n")
            self.assertIsNone(tc.credential("NATIVE_LAND_API_KEY", f.name))
            with open(f.name, "w") as g:
                g.write("NATIVE_LAND_API_KEY: abc123XYZ\n")
            self.assertEqual(tc.credential("NATIVE_LAND_API_KEY", f.name), "abc123XYZ")
        finally:
            os.unlink(f.name)
            if old is not None:
                os.environ["NATIVE_LAND_API_KEY"] = old


class GoiaCheck(unittest.TestCase):
    PAGE = """<html><body><h2>Federally Recognized Tribes</h2>
    <p>Chitimacha Tribe of Louisiana</p><p>Chairwoman Melissa Darden</p><p>(337) 923-4973</p>
    <a href="x">Tribe Website</a>
    <p>Atakapa-Ishak Nation</p><p>Chief Somebody</p>
    <p>Louisiana Office of the Governor</p></body></html>"""

    def test_reports_missing_entries_and_new_lines(self):
        reg = {"tribes": [
            {"name": "Chitimacha Tribe of Louisiana",
             "contact": {"leader": "Chairwoman Melissa Darden", "phone": "(337) 923-4973"}},
            {"name": "United Houma Nation", "contact": {"leader": "Principal Chief Lora Ann Chaisson",
                                                        "phone": "(985) 223-3093"}}]}
        problems = tc.registry_diff(reg, tc.goia_text(self.PAGE))
        self.assertIn("name not on page: United Houma Nation", problems)
        self.assertIn("page line not in registry: Atakapa-Ishak Nation", problems)
        self.assertFalse(any("Chitimacha" in p for p in problems))
        self.assertFalse(any("Tribe Website" in p for p in problems))

    def test_layout_change_raises(self):
        with self.assertRaises(tc.SourceError):
            tc.goia_text("<html><body>nothing here</body></html>")


class ParishLookup(unittest.TestCase):
    # Shape of the Census geocoder's geographies/coordinates answer at Wallace (2026-12-06).
    BODY = {"result": {"geographies": {
        "Counties": [{"GEOID": "22095", "NAME": "St. John the Baptist Parish", "STATE": "22"}],
        "Census Tracts": [{"GEOID": "22095071100", "NAME": "Census Tract 711", "STATE": "22"}]}}}

    def test_parish_tract_state(self):
        with mock.patch.object(tc, "http_json", return_value=self.BODY):
            p = tc.parish_lookup(30.03, -90.67)
        self.assertEqual(p, {"fips": "22095", "name": "St. John the Baptist Parish", "state": "LA",
                             "tract": "22095071100"})

    def test_out_of_state_and_open_water(self):
        body = {"result": {"geographies": {"Counties": [{"GEOID": "28049", "NAME": "Hinds County", "STATE": "28"}]}}}
        with mock.patch.object(tc, "http_json", return_value=body):
            p = tc.parish_lookup(32.3, -90.2)
        self.assertEqual((p["state"], p["tract"]), ("state FIPS 28", None))
        with mock.patch.object(tc, "http_json", return_value={"result": {"geographies": {"Counties": []}}}):
            with self.assertRaises(tc.SourceError):
                tc.parish_lookup(25.0, -89.0)


if __name__ == "__main__":
    unittest.main()
