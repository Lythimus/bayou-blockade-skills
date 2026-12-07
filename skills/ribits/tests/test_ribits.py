"""Offline tests for ribits.py (no network)."""
import contextlib
import io
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import ribits as r  # noqa: E402

FAKE_EMAIL = "sponsor.person@example.org"
FAKE_PHONE = "(504) 555-0100"

# Ledger rows as RIBITS Find Credits printed them on 2026-12-03 (public data). The contact section
# is invented, so the test can prove nothing from it reaches the output.
PAGE = f"""Disclaimer: ***ATTENTION***
Sources of Credits for Impact Location
Download Results in Excel (XLSX)
Download (CSV) Available Credits & Contact Information
12/3/2026, 11:50:58 PM
Latitude: 29.5455
Longitude: -92.3104
State: Louisiana
County: Vermilion Parish
8-digit Hydrologic Unit Code: 08080202
USACE District: New Orleans
Search Criteria for banks, ILF sites, NRDA sites, umbrella sites, BLM project/program sites:
ONLY approved and public
with zero or more available credits
excluding single client
Available Credits
Type Name Service Area Credit Type Credit Classification Group Name Available Bank Credits Available ILF Site Credits* ILF Program Advance Credits Jurisdiction Assessment Method
Bank Beacons Gully Mitigation Bank Primary (Bottomland Hardwoods) Wetland Coastal Prairie 260.4 Federal Louisiana Wetland Rapid Assessment Method
Bank Beacons Gully Mitigation Bank Primary (Coastal Prairie) Wetland Coastal Prairie 260.4 Federal Louisiana Wetland Rapid Assessment Method
Bank Black Bayou Mitigation Bank Primary (Coastal Prairie) Wetland Bottomland Hardwoods 17.9 Federal Louisiana Wetland Rapid Assessment Method
Bank Bull Island Mitigation Bank Primary (Bottomland Hardwoods - LDENR) Wetland Cypress/Tupelo Gum Swamp 0 Louisiana Wetland Rapid Assessment Method
Bank Grand Canard Primary Service Area Wetland Fresh Marsh - Non-EFH 71.4 Federal Interim and Long-Term (pending)
Bank Rockefeller Refuge "B" Primary Service Area Wetland Brackish Marsh - DCE - EFH .3 Federal Louisiana Wetland Rapid Assessment Method
Bank Willow Lake Mitigation Bank Primary (Coastal Prairie - LDENR) Wetland Coastal Prairie 2.4 Federal Louisiana Wetland Rapid Assessment Method
Bank Willow Lake Mitigation Bank Primary (Intermediate Marsh) Wetland Coastal Prairie 2.4 Federal Louisiana Wetland Rapid Assessment Method
Bank Willow Lake Mitigation Bank Primary (Intermediate Marsh) Wetland Intermediate Marsh - Non-EFH 0 Federal Louisiana Wetland Rapid Assessment Method
ILF Program Louisiana DNR In-Lieu Fee Program Chenier Plain Wetland Wetland 26.5
ILF Program Louisiana DNR In-Lieu Fee Program Chenier Plain Stream Stream
*ILF site available credits must first be used to satisfy ILF program advance credits if needed.
Contact Information
Type Name Sponsor POC Name Email Cell # Phone # Address
Bank Grand Canard Person, Test {FAKE_EMAIL} {FAKE_PHONE} 1 Example Street
Bank Unknown Bank Primary Service Area Wetland Saline Marsh 9 Federal {FAKE_EMAIL}
"""

NAMES = {"Beacons Gully Mitigation Bank", "Black Bayou Mitigation Bank", "Bull Island Mitigation Bank",
         "Grand Canard", 'Rockefeller Refuge "B"', "Willow Lake Mitigation Bank",
         "Louisiana DNR In-Lieu Fee Program"}
SAS = {"Louisiana DNR In-Lieu Fee Program": {"Chenier Plain"}}


def ledger(text=PAGE, names=NAMES, sas=SAS):
    return r.build_ledger(text, names, sas)


def row(led, name, cls):
    hits = [x for x in led["rows"] if x["name"] == name and x["classification"] == cls]
    assert len(hits) == 1, (name, cls, hits)
    return hits[0]


class Privacy(unittest.TestCase):
    def test_contact_section_never_reaches_output(self):
        led = ledger()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            r.print_ledger(led, None)
        out = buf.getvalue()
        self.assertNotIn(FAKE_EMAIL, out)
        self.assertNotIn(FAKE_PHONE, out)
        self.assertNotIn("Unknown Bank", out)  # a parseable-looking row after the contact heading

    def test_download_link_text_does_not_cut_the_table(self):
        self.assertTrue(ledger()["table_found"])
        self.assertEqual(ledger()["raw_row_count"], 11)

    def run_main(self, text, *extra):
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as f:
            f.write(text)
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                r.main(["ledger", "--no-mirror", "--page-text", f.name, *extra])
        finally:
            os.unlink(f.name)
        return out.getvalue()

    def test_renamed_heading_still_cut_in_text_and_json(self):
        text = PAGE.replace("Contact Information\n", "Sponsor Contacts\n")
        for extra in ((), ("--json",)):
            out = self.run_main(text, *extra)
            self.assertNotIn(FAKE_EMAIL, out)
            self.assertNotIn(FAKE_PHONE, out)
            self.assertNotIn("Unknown Bank", out)

    def test_footnote_alone_ends_the_table(self):
        text = PAGE.replace("Contact Information\n", "").replace("Type Name Sponsor", "Who")
        out = self.run_main(text, "--json")
        self.assertNotIn(FAKE_EMAIL, out)
        self.assertNotIn("Unknown Bank", out)

    def test_unparsed_rows_have_emails_removed(self):
        text = PAGE.replace("Contact Information\n", "").replace("Type Name Sponsor", "x")
        led = r.build_ledger(text, NAMES, SAS)
        for u in led["unparsed"]:
            self.assertNotIn(FAKE_EMAIL, u)


class Parsing(unittest.TestCase):
    def test_header(self):
        h = ledger()["header"]
        self.assertEqual(h["timestamp"], "12/3/2026, 11:50:58 PM")
        self.assertEqual((h["lat"], h["lon"], h["huc8"]), ("29.5455", "-92.3104", "08080202"))
        self.assertIn("excluding single client", h["criteria"])

    def test_leading_dot_and_method_split(self):
        x = row(ledger(), 'Rockefeller Refuge "B"', "Brackish Marsh - DCE - EFH")
        self.assertEqual(x["figure"], 0.3)
        self.assertEqual(x["jurisdiction"], "Federal")
        self.assertEqual(x["method"], "Louisiana Wetland Rapid Assessment Method")

    def test_missing_jurisdiction(self):
        x = row(ledger(), "Bull Island Mitigation Bank", "Cypress/Tupelo Gum Swamp")
        self.assertEqual((x["figure"], x["jurisdiction"]), (0.0, None))

    def test_thousands_separator(self):
        p = r.parse_row("Bank Lacassane Coastal Prairie Primary Service Area Wetland Coastal Prairie 1,285.8 Federal X",
                        {"Lacassane Coastal Prairie"}, {})
        self.assertEqual(p["figures"], [1285.8])
        self.assertEqual(p["classification"], "Coastal Prairie")

    def test_ilf_rows_need_known_names(self):
        x = row(ledger(), "Louisiana DNR In-Lieu Fee Program", "Wetland")
        self.assertEqual(x["figure"], 26.5)
        self.assertIsNone(row(ledger(), "Louisiana DNR In-Lieu Fee Program", "Stream")["figure"])
        bare = r.build_ledger(PAGE, set(), {})
        self.assertEqual(len([u for u in bare["unparsed"] if u.startswith("ILF Program")]), 2)

    def test_bank_rows_parse_without_mirror_names(self):
        bare = r.build_ledger(PAGE, set(), {})
        self.assertEqual(row(bare, "Willow Lake Mitigation Bank", "Coastal Prairie")["figure"], 2.4)
        self.assertEqual(row(bare, "Grand Canard", "Fresh Marsh - Non-EFH")["figure"], 71.4)

    def test_two_numbers_warn(self):
        text = PAGE.replace("Wetland Wetland 26.5", "Wetland Wetland 3 26.5")
        led = r.build_ledger(text, NAMES, SAS)
        self.assertTrue(row(led, "Louisiana DNR In-Lieu Fee Program", "Wetland")["multi_figure"])
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            r.print_ledger(led, None)
        self.assertIn("more than one number", buf.getvalue())

    def test_no_table(self):
        self.assertFalse(r.build_ledger("Find Credits\nLatitude\nLongitude\n", NAMES, SAS)["table_found"])


class Dedupe(unittest.TestCase):
    def test_one_row_per_bank_and_classification(self):
        led = ledger()
        x = row(led, "Beacons Gully Mitigation Bank", "Coastal Prairie")
        self.assertEqual((x["raw_rows"], x["figure"], x["conflict"]), (2, 260.4, None))
        self.assertEqual(len(x["service_areas"]), 2)

    def test_conflicting_figures_are_flagged_not_merged(self):
        text = PAGE.replace("Primary (Coastal Prairie) Wetland Coastal Prairie 260.4",
                            "Primary (Coastal Prairie) Wetland Coastal Prairie 250.0")
        x = row(r.build_ledger(text, NAMES, SAS), "Beacons Gully Mitigation Bank", "Coastal Prairie")
        self.assertIsNone(x["figure"])
        self.assertEqual(x["conflict"], [250.0, 260.4])


class Coverage(unittest.TestCase):
    def test_flags(self):
        led = ledger()
        self.assertEqual(row(led, 'Rockefeller Refuge "B"', "Brackish Marsh - DCE - EFH")["coverage"], "generic")
        self.assertEqual(row(led, "Beacons Gully Mitigation Bank", "Coastal Prairie")["coverage"], "matched")
        self.assertEqual(row(led, "Black Bayou Mitigation Bank", "Bottomland Hardwoods")["coverage"], "no-match")
        # Willow Lake's covering areas name coastal prairie only on the LDENR side.
        self.assertEqual(row(led, "Willow Lake Mitigation Bank", "Coastal Prairie")["coverage"], "habitat-only")
        self.assertEqual(row(led, "Willow Lake Mitigation Bank", "Intermediate Marsh - Non-EFH")["coverage"], "matched")

    def test_habitat_key(self):
        self.assertEqual(r.habitat_key("Fresh Marsh - DCE - Non-EFH"), ("fresh marsh", True))
        self.assertEqual(r.sa_habitat("Primary (Fresh Marsh - LDENR - Non EFH)"), ("fresh marsh", True))
        self.assertIsNone(r.sa_habitat("Primary Service Area"))

    def test_rollup_counts_banks_once(self):
        agg = r.rollup(ledger())
        cp = agg[("coastal prairie", False)]
        self.assertAlmostEqual(cp["total"], 262.8)
        self.assertEqual(len(cp["banks_with_credits"]), 2)
        self.assertEqual(cp["by_coverage"], {"matched": 260.4, "habitat-only": 2.4})


class Point(unittest.TestCase):
    def fake_query(self, layer, params):
        if layer == r.BANK_SA_LAYER:
            feats = [("Primary Service Area", 1801), ("Secondary Service Area", 320), ("Primary Service Area", 372)]
            return {"features": [{"attributes": {"SRV_ARA_NM": n, "BANK_ID": i}} for n, i in feats]}, "mirror"
        recs = {2: [(1801, 'Rockefeller Refuge "B"', "Approved")], 3: [], 4: [(320, "G.D.E.", "Sold-Out")]}
        if layer in recs:
            return {"features": [{"attributes": {"BANK_ID": i, "BANK_NAME": n, "BANK_STATUS": s, "BANK_TYPE": "t",
                                                 "KIND_OF_BANK": "k", "RIBITS_URL_TO_BANK": "u"}}
                                 for i, n, s in recs[layer]]}, "mirror"
        if layer == 9:
            return {"features": [{"attributes": {"PROGRAM_ID": 2381, "PROGRAM_NAME": "Louisiana DNR In-Lieu Fee Program",
                                                 "SERVICE_AREA_NAME": "Chenier Plain", "PROGRAM_STATUS": "Approved",
                                                 "PROGRAM_TYPE": "x", "RIBITS_URL_TO_PROGRAM": "u"}}]}, "mirror"
        return {"features": []}, "mirror"

    def test_unresolved_and_status_kept_apart(self):
        with mock.patch.object(r, "mirror_query", self.fake_query), mock.patch.object(r, "huc8_at", lambda *a: None):
            rep = r.point_report(29.5, -92.3)
        self.assertEqual(r.approved_names(rep), ['Rockefeller Refuge "B"'])
        self.assertEqual([u["bank_id"] for u in rep["unresolved_bank_ids"]], [372])
        gde = [b for b in rep["banks"] if b["bank_id"] == 320][0]
        self.assertEqual((gde["status"], gde["service_areas"][0]["rank"]), ("Sold-Out", "Secondary"))
        self.assertEqual(len(rep["ilf_programs"]), 1)

    def test_source_failure_exits_2(self):
        def boom(*a, **k):
            raise r.SourceError("down")
        with mock.patch.object(r, "mirror_query", boom), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(r.main(["point", "29.5,-92.3"]), 2)


if __name__ == "__main__":
    unittest.main()
