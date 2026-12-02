"""Offline tests for finance.py. No network: http() is replaced wherever a command would fetch.

Fixtures are real pages saved 2026-11-21: Venture Global's S-1 EX-10.88 (Amendment No. 1 to the
Plaquemines LNG Common Terms Agreement), one EFTS response, and the EXIM, JBIC and K-SURE lists.

Run: python3 -B -m unittest discover -s skills/financier-map/tests
"""
import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve()
FIX = HERE.parent / "fixtures"
spec = importlib.util.spec_from_file_location("finance", HERE.parents[1] / "finance.py")
finance = importlib.util.module_from_spec(spec)
spec.loader.exec_module(finance)


def fixture(name):
    return (FIX / name).read_bytes()


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        finance.main(argv)
    return out.getvalue(), err.getvalue()


class Parties(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        text = finance.flat(finance.decode(fixture("vg_cta_amend1.htm")))
        cls.text = text
        cls.rows = finance.extract_parties(text)
        cls.pairs = {(r["institution"], r["role"]) for r in cls.rows}
        cls.names = {r["institution"] for r in cls.rows}

    def test_preamble_agents(self):
        self.assertIn(("Natixis, New York Branch", "administrative-agent"), self.pairs)
        self.assertIn(("Royal Bank of Canada", "intercreditor-agent"), self.pairs)
        self.assertIn(("Royal Bank of Canada", "collateral-agent"), self.pairs)

    def test_utf8_names_survive(self):
        self.assertIn("LANDESBANK BADEN-WÜRTTEMBERG, NEW YORK BRANCH", self.names)
        self.assertIn("LANDESBANK HESSEN-THÜRINGEN GIROZENTRALE, NEW YORK BRANCH", self.names)

    def test_long_and_odd_names(self):
        self.assertIn("DZ BANK AG Deutsche Zentral Genossenschaftsbank, New York Branch", self.names)
        self.assertIn("SPT INFRASTRUCTURE FINANCE SUB-4, LLC", self.names)
        # A bare " and " inside a fund's name is not a clause boundary.
        self.assertIn("Federated Hermes Project and Trade Finance Tender Fund", self.names)

    def test_lender_roster_size(self):
        # 34 signers; BBVA, CaixaBank, ICBC Standard and SMBC, lenders at the 2023-03-14 close, did not sign.
        self.assertEqual(sum(r["role"] == "lender" for r in self.rows), 34)

    def test_leading_the(self):
        self.assertIn("THE BANK OF NOVA SCOTIA, HOUSTON BRANCH", self.names)
        rows = finance.extract_parties("between Acme LNG, LLC (the “Borrower”); the Administrative Agent, as "
                                       "Agent; and The Bank of New York Mellon, as Trustee.")
        self.assertEqual([(r["institution"], r["role"]) for r in rows],
                         [("The Bank of New York Mellon", "trustee")])

    def test_no_officer_names_or_fragments(self):
        officers = {"Enrique Castillo", "Arturo Prieto", "Amit Roy", "Christopher P. McGinley",
                    "Mark Williamson", "Vinod Mukani", "Blake Yaralian"}
        for n in self.names:
            for o in officers:
                self.assertNotIn(o, n)
            self.assertNotRegex(n, r"^(?:[A-Z]\.,?|Name|Title|By)\b")
            self.assertGreaterEqual(len(n), 3)

    def test_doc_meta(self):
        title, date = finance.doc_meta(self.text)
        self.assertEqual(title, "AMENDMENT NO. 1 TO THE COMMON TERMS AGREEMENT")
        self.assertEqual(date, "2023-09-29")

    def test_preamble_unit(self):
        t = ("This Agreement is entered into among Acme LNG, LLC (the “Borrower”), First Bank, N.A., as "
             "Administrative Agent, and Second Trust Company, as Collateral Agent.")
        pairs = {(r["institution"], r["role"]) for r in finance.extract_parties(t)}
        self.assertEqual(pairs, {("First Bank, N.A.", "administrative-agent"),
                                 ("Second Trust Company", "collateral-agent")})

    def test_norm_role(self):
        cases = {"Joint Lead Arranger": "arranger", "L/C Issuer": "issuing-bank",
                 "Indenture Trustee": "trustee", "Depositary Bank": "depositary",
                 "Initial Purchasers": "underwriter", "Credit Facility Agent": "administrative-agent",
                 "Lenders": "lender"}
        for raw, want in cases.items():
            self.assertEqual(finance.norm_role(raw), want, raw)

    def test_source_label(self):
        url = "https://www.sec.gov/Archives/edgar/data/2007855/000119312524282957/d146310dex1088.htm"
        self.assertEqual(finance.source_label(url), "EDGAR 0001193125-24-282957 d146310dex1088.htm")

    def test_append_is_idempotent(self):
        rows = [dict(r, document_date="2023-09-29", source="EDGAR x", facility="CTA", borrower="B",
                     retrieved="2026-11-21") for r in self.rows]
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "FINANCIERS.md")
            self.assertEqual(finance.append_financiers(p, rows), (len(rows), 0))
            self.assertEqual(finance.append_financiers(p, rows), (0, len(rows)))
            body = Path(p).read_text(encoding="utf-8")
            self.assertEqual(body.count("| Institution |"), 1)
            self.assertIn("| filing | unknown |", body)


class PartiesCommand(unittest.TestCase):
    FIXTURE = str(FIX / "vg_cta_amend1.htm")
    URL = "https://www.sec.gov/Archives/edgar/data/2007855/000119312524282957/d146310dex1088.htm"

    def test_local_append_needs_source(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "FINANCIERS.md")
            with self.assertRaises(SystemExit) as cm:
                run(["parties", self.FIXTURE, "--append", p])
            self.assertIn("--source", str(cm.exception))
            self.assertFalse(os.path.exists(p))

    def test_local_append_with_source_cites_edgar(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "FINANCIERS.md")
            run(["parties", self.FIXTURE, "--append", p, "--source", self.URL, "--borrower",
                 "Venture Global Plaquemines LNG, LLC"])
            body = Path(p).read_text(encoding="utf-8")
            self.assertIn("| EDGAR 0001193125-24-282957 d146310dex1088.htm |", body)
            self.assertNotIn(str(FIX), body)


class Edgar(unittest.TestCase):
    def setUp(self):
        self.d = json.loads(fixture("efts_plaquemines.json"))

    def test_merge_keeps_exhibits_only(self):
        rows = finance.merge_hits([("Collateral Agent", self.d["hits"]["hits"])])
        self.assertEqual(len(rows), 32)
        for r in rows:
            self.assertRegex(r["exhibit"] or r["form"], r"^(?:EX-10|EX-4|8-K)")
            self.assertTrue(r["url"].startswith("https://www.sec.gov/Archives/edgar/data/"))
        self.assertEqual(rows[0]["filer"], "Venture Global, Inc. (VG)")
        self.assertEqual([r["file_date"] for r in rows], sorted((r["file_date"] for r in rows), reverse=True))

    def test_merge_dedupes_across_phrases(self):
        h = self.d["hits"]["hits"]
        rows = finance.merge_hits([("Collateral Agent", h), ("Credit Agreement", h[:5])])
        self.assertEqual(len(rows), 32)
        self.assertTrue(any("Collateral Agent; Credit Agreement" == r["phrases"] for r in rows))

    def test_keep_hit_8k_items(self):
        self.assertTrue(finance.keep_hit({"form": "8-K", "file_type": "8-K", "items": ["1.01", "9.01"]}))
        self.assertFalse(finance.keep_hit({"form": "8-K", "file_type": "8-K", "items": ["7.01"]}))
        self.assertFalse(finance.keep_hit({"form": "NPORT-P", "file_type": "NPORT-P"}))

    def test_cmd_queries_each_phrase(self):
        seen = []

        def fake(url, ua=None, body=None, tries=3):
            seen.append(url)
            self.assertEqual(ua, finance.SEC_UA)
            return json.dumps(self.d).encode()

        orig = finance.http
        finance.http = fake
        try:
            out, err = run(["edgar", "Plaquemines LNG", "--from", "2020", "--max", "100"])
        finally:
            finance.http = orig
        self.assertEqual(len(seen), len(finance.EDGAR_PHRASES))
        self.assertNotIn("+OR+", "".join(seen))
        self.assertEqual(out.count("\n"), 33)  # header + 32 merged rows
        self.assertIn("32 exhibits", err)


class Usaspending(unittest.TestCase):
    # Shapes copied from live responses on 2026-11-21.
    RESULTS = {
        "loans": [{"Award ID": "7463908303", "Recipient Name": "CLECO CORPORATION", "Recipient UEI": None,
                   "Loan Value": 1000000.0, "Awarding Agency": "Small Business Administration",
                   "Issued Date": "2021-01-28", "pop_state_code": "VA", "generated_internal_id": "ASST_X"}],
        "contracts": [
            {"Award ID": "SP060010C8260", "Recipient Name": "ENTERGY LOUISIANA, LLC", "Recipient UEI": "MVC2RFGT41N3",
             "Award Amount": 58040806.23, "Awarding Agency": "Department of Defense", "Start Date": "2010-09-30",
             "Place of Performance State Code": "LA", "generated_internal_id": "CONT_AWD_SP060010C8260"},
            {"Award ID": "DAKF2480C0045", "Recipient Name": "ENTERGY LOUISIANA (INC)", "Recipient UEI": "Y67ANCH1HHQ3",
             "Award Amount": 106392697.0, "Start Date": "1999-12-31", "generated_internal_id": "CONT_AWD_DAKF"}],
        "direct": [{"Award ID": "EIDLGT:3309804505", "Recipient Name": "SCENTERGY", "Recipient UEI": None,
                    "Award Amount": 10000.0, "generated_internal_id": "ASST_NON"}],
    }

    def test_norm_name(self):
        self.assertEqual(finance.norm_name("Entergy Louisiana, L.L.C."), "ENTERGY LOUISIANA")
        self.assertEqual(finance.norm_name("ENTERGY LOUISIANA (INC)"), "ENTERGY LOUISIANA")

    def test_exact_filter_drops_loose_matches(self):
        keep, dropped = finance.usas_rows("direct", self.RESULTS["direct"], ["Entergy Louisiana, LLC"], set())
        self.assertEqual((keep, dropped), ([], 1))
        keep, dropped = finance.usas_rows("contracts", self.RESULTS["contracts"], ["Entergy Louisiana, LLC"], set())
        self.assertEqual(len(keep), 2)
        self.assertEqual(keep[0]["url"], "https://www.usaspending.gov/award/CONT_AWD_SP060010C8260")

    def test_uei_pin(self):
        keep, _ = finance.usas_rows("contracts", self.RESULTS["contracts"], ["nobody"], {"MVC2RFGT41N3"})
        self.assertEqual([k["award_id"] for k in keep], ["SP060010C8260"])

    def test_cmd_uses_group_sort_and_state(self):
        bodies = []

        def fake(url, ua=None, body=None, tries=3):
            bodies.append(body)
            grp = {"Loan Value": "loans"}.get(body["sort"])
            codes = body["filters"]["award_type_codes"]
            grp = grp or ("contracts" if codes[0] == "A" else "direct" if codes[0] == "06" else "grants")
            return json.dumps({"results": self.RESULTS.get(grp, []), "page_metadata": {"hasNext": False}}).encode()

        orig = finance.http
        finance.http = fake
        try:
            out, err = run(["usaspending", "Entergy", "--exact", "ENTERGY LOUISIANA, LLC", "--state", "LA"])
        finally:
            finance.http = orig
        self.assertEqual(len(bodies), 4)
        for b in bodies:
            self.assertEqual(b["filters"]["place_of_performance_locations"], [{"country": "USA", "state": "LA"}])
            self.assertIn("Recipient UEI", b["fields"])
        self.assertEqual(sum(b["sort"] == "Loan Value" for b in bodies), 1)
        self.assertEqual(out.count("\n"), 3)  # header + 2 Entergy contracts
        self.assertIn("direct: 1 loose matches, 0 kept", err)


class Eca(unittest.TestCase):
    def test_exim(self):
        rows = finance.parse_exim(finance.decode(fixture("exim_pending.html")))
        by_ref = {r["reference"]: r for r in rows}
        self.assertEqual(len(rows), 13)
        papua = by_ref["AP089509XX"]
        self.assertEqual((papua["category"], papua["date"], papua["esia_date"], papua["not_before"]),
                         ("A", "2023-06-09", "2026-10-08", "2026-11-07"))
        self.assertEqual(by_ref["AP300184XX"]["esia_date"], "links, no date")
        self.assertEqual(by_ref["AP766818XX"]["esia_date"], "not yet available")
        # Category B rows get no 30-day clock.
        self.assertEqual(by_ref["AP300126XX"]["not_before"], "")

    def test_jbic_sections(self):
        rows = finance.parse_jbic(finance.decode(fixture("jbic_projects.html")))
        secs = {r["section"] for r in rows}
        self.assertEqual(secs, {"EIA already acquired", "documents not available at decision-making"})
        us = finance.eca_filter(rows, [], False)
        self.assertTrue(any("Tennessee" in r["location"] and r["date"] == "2026-10-23" for r in us))
        self.assertTrue(any("Alabama" in r["location"] for r in us))

    def test_ksure(self):
        rows = finance.parse_ksure(finance.decode(fixture("ksure_list.html")))
        self.assertEqual(len(rows), 10)
        self.assertEqual((rows[0]["date"], rows[0]["reference"]), ("2026-11-03", "PJ2026070003"))

    def test_us_filter_catches_bare_state(self):
        rows = finance.parse_exim(finance.decode(fixture("exim_pending.html")))
        kept = {r["reference"] for r in finance.eca_filter(rows, [], False)}
        self.assertIn("AP300003XX", kept)   # "Waller, Texas"
        self.assertIn("AP756637XX", kept)   # "Near Elk Creek, NE, USA"
        self.assertNotIn("AP089509XX", kept)  # Papua New Guinea

    def test_grep_and_all(self):
        rows = finance.parse_ksure(finance.decode(fixture("ksure_list.html")))
        self.assertEqual(len(finance.eca_filter(rows, ["rovuma"], False)), 2)
        self.assertEqual(len(finance.eca_filter(rows, [], True)), 10)

    def test_layout_change_fails_loudly(self):
        orig = finance.http
        finance.http = lambda url, ua=None, body=None, tries=3: b"<html><body>maintenance</body></html>"
        try:
            with self.assertRaises(SystemExit) as cm:
                run(["eca", "--only", "exim"])
        finally:
            finance.http = orig
        self.assertIn("layout changed", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
