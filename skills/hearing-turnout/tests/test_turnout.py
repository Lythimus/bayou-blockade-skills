"""Offline tests for turnout.py (no network)."""
import argparse
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import turnout as t  # noqa: E402


def rec(geo, name, pop, eng, cells):
    """A C16001 record: cells maps variable number to (estimate, moe)."""
    r = {"GEO_ID": geo, "NAME": name, "C16001_001E": str(pop), "C16001_001M": "50",
         "C16001_002E": str(eng), "C16001_002M": "50"}
    for n in range(3, 39):
        e, m = cells.get(n, (0, 26))
        r[f"C16001_{n:03d}E"], r[f"C16001_{n:03d}M"] = str(e), str(m)
    return r


PARISHES = [
    rec("0500000US22089", "St. Charles Parish, Louisiana", 48730, 44367,
        {3: (3296, 388), 5: (1461, 327), 12: (205, 216), 14: (112, 132)}),
    rec("0500000US22075", "Plaquemines Parish, Louisiana", 21389, 19134,
        {24: (272, 90), 26: (87, 64), 30: (282, 167), 32: (202, 113)}),
]
TRACTS = [
    rec("1400000US22089062100", "Census Tract 621", 5400, 4500, {3: (900, 250), 5: (711, 235)}),
    rec("1400000US22089062200", "Census Tract 622", 4000, 3900, {3: (80, 70), 5: (60, 70)}),
]


def fake_fetch(table, geo, key=None):
    assert table == "C16001"
    if geo.startswith("0400000US22"):
        return PARISHES
    return TRACTS if "22089" in geo else []


def args(**kw):
    base = {"parish": None, "lat": None, "lon": None, "min_count": 100, "min_share": 0.03}
    base.update(kw)
    return argparse.Namespace(**base)


class Parse(unittest.TestCase):
    def test_groups_cover_variables_3_to_38(self):
        nums = sorted(n for _l, *vs in t.GROUPS for n in vs)
        self.assertEqual(nums, list(range(3, 39)))

    def test_parse_row(self):
        r = t.parse_row(PARISHES[0])
        self.assertEqual(r["geoid"], "22089")
        self.assertEqual(r["pop_5plus"]["estimate"], 48730)
        spanish = r["languages"][0]
        self.assertEqual(spanish["language"], "Spanish")
        self.assertEqual(spanish["speakers"]["estimate"], 3296)
        self.assertEqual(spanish["less_than_very_well"]["estimate"], 1461)
        self.assertFalse(spanish["less_than_very_well"]["unreliable"])
        slavic = r["languages"][3]["less_than_very_well"]
        self.assertTrue(slavic["unreliable"])


class Pick(unittest.TestCase):
    def setUp(self):
        self.rows = [t.parse_row(r) for r in PARISHES]

    def test_name_variants(self):
        for name in ("St. Charles", "st charles", "Saint Charles Parish", "St. Charles Parish, Louisiana"):
            self.assertEqual(t.pick_parish(self.rows, name=name)["geoid"], "22089", name)

    def test_fips_and_miss(self):
        self.assertEqual(t.pick_parish(self.rows, fips="22075")["geoid"], "22075")
        self.assertIsNone(t.pick_parish(self.rows, name="Orleans"))


class Flag(unittest.TestCase):
    def test_parish_count_needs_reliable_estimate(self):
        r = t.languages(args(parish="St. Charles"), fetch=fake_fetch)
        langs = [f["language"] for f in r["flags"]]
        self.assertEqual(langs, ["Spanish"])
        sp = r["flags"][0]
        self.assertTrue(sp["parish_hit"])
        self.assertEqual([h["tract"] for h in sp["tracts"]], ["22089062100"])
        self.assertAlmostEqual(sp["tracts"][0]["share"], 711 / 5400, places=4)

    def test_unreliable_tract_never_flags(self):
        r = t.languages(args(parish="St. Charles", min_count=10**6, min_share=0.01), fetch=fake_fetch)
        tracts = [h["tract"] for f in r["flags"] for h in f["tracts"]]
        self.assertNotIn("22089062200", tracts)

    def test_both_asian_lines_flag_in_plaquemines(self):
        r = t.languages(args(parish="Plaquemines", min_count=80), fetch=fake_fetch)
        self.assertEqual([f["language"] for f in r["flags"]],
                         ["Other Asian and Pacific Island", "Vietnamese"])

    def test_report_carries_limits_and_heuristic_label(self):
        r = t.languages(args(parish="St. Charles"), fetch=fake_fetch)
        self.assertTrue(any("Haitian" in x for x in r["limits"]))
        self.assertEqual(r["heuristic"], {"min_count": 100, "min_share": 0.03})


class ApiGeo(unittest.TestCase):
    def test_ucgid_translation(self):
        tc = t.tc
        self.assertEqual(tc.api_ucgid("050XX00US22089"), "0500000US22089")
        self.assertEqual(tc.api_ucgid("050XX00US22089$1400000"), "pseudo(0500000US22089$1400000)")
        self.assertEqual(tc.api_ucgid("0400000US22$0500000"), "pseudo(0400000US22$0500000)")
        self.assertEqual(tc.api_ucgid("pseudo(0400000US22$0500000)"), "pseudo(0400000US22$0500000)")


class Templates(unittest.TestCase):
    HERE = os.path.join(os.path.dirname(__file__), "..", "templates")

    def read(self, name):
        with open(os.path.join(self.HERE, name), encoding="utf-8") as fh:
            return fh.read()

    def test_every_template_is_marked_draft(self):
        for name in os.listdir(self.HERE):
            self.assertIn("DRAFT ONLY — NOT SENT", self.read(name), name)

    def test_extension_template_says_file_on_time(self):
        self.assertIn("A request is not an extension", self.read("extension-request.md"))

    def test_notice_list_names_both_routes(self):
        s = self.read("notice-list-request.md")
        self.assertIn("30:2022(A)", s)
        self.assertIn("internet.deq.louisiana.gov/portal/subscribes/public-notification", s)


if __name__ == "__main__":
    unittest.main()
