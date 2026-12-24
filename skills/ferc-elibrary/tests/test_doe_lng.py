"""Offline tests for doe_lng.py (no network).

Fixtures are synthetic: company names, people and file names are invented. Each HTML fixture
copies only the table markup of one era of DOE's pages (2013 fossil.energy.gov, 2014-2019
energy.gov, 2020+ energy.gov/hgeo), as observed on 2026-12-08.
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, ".."))
import doe_lng as d  # noqa: E402


def order(oid, num, issue, status="Authorized", otype="Std", suffix="", actions=(), pdf=None):
    return {"id": oid, "orderNum": num, "issueDate": issue, "amendSuffix": suffix, "pdfLink": pdf,
            "status": {"descrip": status} if status else None, "orderType": {"typeValue": otype} if otype else None,
            "companyInfos": [{"name": "Example Bayou LNG, LLC "}], "orderActions": [{"typeValue": "X", "descrip": a} for a in actions]}


def docket_row(orders, did=900, year=2024.0, seq=7.0, **kw):
    row = {"id": did, "docketYear": year, "docketSeq": seq, "gasType": "LNG", "termType": "L", "authActivity": "E",
           "orders": orders}
    row.update(kw)
    return row


class DocketNumbers(unittest.TestCase):
    def test_variants(self):
        self.assertEqual(d.parse_docket("21-131-LNG"), ("21", "131", "LNG"))
        self.assertEqual(d.parse_docket("FE Dkt. No. 21-131-lng"), ("21", "131", "LNG"))
        self.assertEqual(d.parse_docket("2021-131-LNG"), ("21", "131", "LNG"))
        self.assertEqual(d.parse_docket("16-015-LNG"), ("16", "15", "LNG"))
        self.assertEqual(d.parse_docket("Docket No. 26-91-CNG"), ("26", "91", "CNG"))
        self.assertIsNone(d.parse_docket("CP22-21"))

    def test_name(self):
        self.assertEqual(d.docket_name(2021.0, 131.0, "LNG"), "21-131-LNG")


class Orders(unittest.TestCase):
    def test_merge_dedupes_one_row_per_order(self):
        o1 = order(1, 4000.0, "2022-04-22", actions=["Long Term Authorization"])
        o2 = order(2, 5000.0, "2025-03-19", otype="Cnd", actions=["Conditional Authorization", "Non-Free Trade"])
        rows = [docket_row([o2, o1]), docket_row([o1, o2]), docket_row([o2]), docket_row([], did=901, seq=8.0)]
        merged = d.merge_rows(rows)
        self.assertEqual([m["id"] for m in merged], [900, 901])
        self.assertEqual([o["id"] for o in merged[0]["orders"]], [1, 2])

    def test_pending_portion(self):
        rows = d.merge_rows([docket_row([order(1, 5100.0, "2026-01-05"), order(2, 0.0, None, status="Pending", otype=None)])])
        s = d.summarize_docket(rows[0])
        self.assertTrue(s["pending"])
        self.assertEqual(s["orders"][-1]["order"], "no order number")
        self.assertEqual(s["docket"], "24-7-LNG")

    def test_order_label_and_cms_rewrite(self):
        s = d.summarize_docket(docket_row([order(1, 5264.0, "2025-10-21", suffix="A",
                                                 pdf="https://cms.doe.gov/sites/default/files/2025-10/ordX.pdf"),
                                           order(2, 4812.0, "2022-04-22", suffix="#")]))
        self.assertEqual([o["order"] for o in s["orders"]], ["Order 5264-A", "Order 4812"])
        self.assertEqual(s["orders"][0]["pdf"], "https://www.energy.gov/sites/default/files/2025-10/ordX.pdf")


class Parties(unittest.TestCase):
    def test_orgs_only(self):
        def c(role, org, email):
            return {"contactType": {"typeValue": role}, "company": {"name": org},
                    "contact": {"firstName": "Pat", "lastName": "Placeholder", "email": email, "phone": "(000) 555-0100"}}
        dwc = {"docketContacts": [c("AP", "Example Bayou LNG, LLC", "a@example.com"), c("AA", "Example Law LLP", "b@example.com"),
                                  c("IN", "Example Fishers Alliance", "c@example.com"), c("IA", "Example Fishers Alliance", "d@example.com"),
                                  c("IP", "Example Parish", "e@example.com"), c("ZZ", "", "f@example.com")]}
        p = d.parties(dwc)
        self.assertEqual(list(p), ["applicant", "intervenor", "interested party", "other"])
        self.assertEqual(p["intervenor"], [{"organization": "Example Fishers Alliance", "service_contacts": 2}])
        dumped = json.dumps(p)
        for leak in ("example.com", "Placeholder", "555-0100"):
            self.assertNotIn(leak, dumped)


YEAR_2013 = """<table><tr><td><strong>Docket&nbsp; No.</strong></td><td>Date Filed</td><td>Expt</td><td>Country</td><td>Applicant</td><td>Dkt</td></tr>
<tr> <td style="vertical-align:top;"> <p>13-06-LNG</p> <p>&nbsp;</p> </td> <td>01/11/13</td> <td>Expt</td> <td>FTA<br>NFTA</td>
<td><a href="sites/default/files/x/13_06.pdf">Example Delta Export, LLC</a></td>
<td><a href="applications-2013-exampledelta13-06-lng">Dkt.</a><br><a href="applications-2013-exampledelta13-06-lng">Index</a></td></tr></table>"""

YEAR_2016 = """<table><tr><td>16-015-LNG</td><td>1/27/2016</td><td>Export</td><td>FTA/NFTA</td><td>Example Gulf LNG</td>
<td><a href="http://energy.gov/node/1234567/">Dkt. Index</a></td></tr>
<tr><td>16-018-NG</td><td>2/10/2016</td><td>Export</td><td>Canada</td><td>Example Pipeline Co.</td><td><a href="http://energy.gov/node/7654321/">Dkt. Index</a></td></tr></table>"""

YEAR_2026 = """<table><tbody><tr><td><strong>DOCKET NO.</strong></td><td>FILED DATE</td></tr>
<tr><td>26-78-LNG</td><td>07/07/2026</td><td>Export</td><td>FTA/NFTA</td><td>Example Bayou LNG, LLC</td>
<td><a href="/hgeo/articles/example-bayou-lng-docket-no-26-78-lng" title="x">Docket Index</a></td></tr></tbody></table>"""


class YearPages(unittest.TestCase):
    def test_2013_relative_links(self):
        rows = d.parse_year_page(YEAR_2013, "https://hgeo.energy.gov/ng_regulation/applications-2013-index")
        self.assertEqual(rows[0]["docket"], "13-6-LNG")
        self.assertEqual(rows[0]["index_url"], "https://hgeo.energy.gov/ng_regulation/applications-2013-exampledelta13-06-lng")
        self.assertEqual(rows[0]["countries"], "FTA NFTA")

    def test_2016_zero_padded(self):
        rows = d.parse_year_page(YEAR_2016, "https://www.energy.gov/hgeo/2016-x")
        self.assertEqual([r["docket"] for r in rows], ["16-15-LNG", "16-18-NG"])
        self.assertEqual(rows[0]["index_url"], "http://energy.gov/node/1234567/")

    def test_2026(self):
        rows = d.parse_year_page(YEAR_2026, "https://www.energy.gov/hgeo/articles/2026-x")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["index_url"], "https://www.energy.gov/hgeo/articles/example-bayou-lng-docket-no-26-78-lng")
        self.assertEqual(rows[0]["applicant"], "Example Bayou LNG, LLC")

    def test_candidates_normalize_broken_room_links(self):
        c = d.year_page_candidates(2025, ["https://www.energy.gov/fecm/articles/2025-lng-export-x-0"])
        self.assertEqual(c[0], "https://www.energy.gov/hgeo/articles/2025-lng-export-x")
        self.assertIn("https://www.energy.gov/fecm/articles/2025-lng-export-x-0", c)
        c = d.year_page_candidates(2023, ["https://cms.doe.gov/fecm/articles/2023-y"])
        self.assertEqual(c[0], "https://www.energy.gov/hgeo/articles/2023-y")
        self.assertTrue(any("ng_regulation/applications-2011-index" in u for u in d.year_page_candidates(2011)))

    def test_room_first_year_link_is_applications(self):
        room = '<a href="/hgeo/articles/apps-2026">2026</a> <a href="/hgeo/articles/orders-2026">2026</a>'
        self.assertEqual(d.room_year_links(room, 2026), ["https://www.energy.gov/hgeo/articles/apps-2026"])

    def test_timeout_falls_through_but_all_errors_raise(self):
        calls = []

        def fake_page(url, refresh=False):
            calls.append(url)
            if url == d.EDOCKET_ROOM:
                return url, ""
            if "articles/2026" in url:
                raise d.SourceError("timed out")
            return url, YEAR_2026

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(d, "CACHE_DIR", tmp), mock.patch.object(d, "page", fake_page):
            url, rows = d.year_listing(2026)
            self.assertEqual(rows[0]["docket"], "26-78-LNG")
            self.assertIn("applications", url)

        def dead(url, refresh=False):
            if url == d.EDOCKET_ROOM:
                return url, ""
            raise d.SourceError("timed out")

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(d, "CACHE_DIR", tmp), mock.patch.object(d, "page", dead):
            with self.assertRaises(d.SourceError):
                d.year_listing(2026)
            self.assertEqual(os.listdir(tmp), [])


INDEX_2013 = """<h1>Example Delta Export - FE Dkt. No. 13-06-LNG</h1>
<p>The Office of Fossil Energy gives notice of receipt of an Application filed January 11, 2013, by Example Delta Export.</p>
<table><tr><td><strong>NO.</strong></td><td><strong>DATE:</strong></td><td>FILED/ISSUED BY:</td><td>FILING TYPE:</td></tr>
<tr><td>1.</td><td>01/11/13</td><td>Example Delta Export, LLC</td><td><a href="sites/default/files/a.pdf">Application for Long-term Authorization</a><a href="sites/default/files/a.pdf"> to Export LNG</a></td></tr>
<tr><td>2.</td><td>03/07/13</td><td>U.S. Department&nbsp;of Energy</td><td><a href="sites/default/files/ord9999.pdf">DOE/FE Order No. 9999 Granting Long-Term Authority to Export LNG to Free Trade Agreement Nations</a></td></tr></table>"""

INDEX_2026 = """<h1>Example Bayou LNG, LLC | Docket No. 26-78-LNG</h1>
<table><tr><td>NO.</td><td>DATE</td><td>FILED BY</td><td>DESCRIPTION OF DOCUMENT</td></tr>
<tr><td>2.</td><td>08/03/2026</td><td>U.S. Department of Energy</td><td><a href="/sites/default/files/2026-08/fr.pdf">91FR48848 Published Federal Register Notice Application for Long-Term Authorization</a>Comments due no later than 4:30 p.m., Eastern time, October 2, 2026</td></tr>
<tr><td>3.</td><td>10/02/2026</td><td>Example Fishers Alliance</td><td><a href="/sites/default/files/2026-10/mti.pdf">Motion to Intervene and Protest</a><br><a href="https://cms.doe.gov/sites/default/files/2026-10/ex1.pdf">Exhibit 1</a><a href="https://elsewhere.example.org/x.pdf">Outside link</a></td></tr>
<tr><td>4.</td><td>10/17/2026</td><td>Example Bayou LNG, LLC</td><td><a href="/sites/default/files/2026-10/ans.pdf">Answer of Example Bayou LNG, LLC to Motion to Intervene and Protest</a></td></tr>
<tr><td>5.</td><td>11/01/2026</td><td>Example Fishers Alliance</td><td><a href="/sites/default/files/2026-11/reh.pdf">Request for Rehearing of DOE/HGEO Order No. 9999</a></td></tr>
<tr><td>6.</td><td>11/02/2026</td><td>Example Coalition</td><td><a href="/sites/default/files/2026-11/otr.pdf">Off the Record Communication</a></td></tr>
<tr><td>7.</td><td>11/03/2026</td><td>U.S. Department of Energy</td><td><a href="/sites/default/files/2026-11/cx.pdf">Categorical Exclusion Determination</a></td></tr></table>"""


class IndexPages(unittest.TestCase):
    def test_2013_era(self):
        rec = d.parse_index_page(INDEX_2013, "https://hgeo.energy.gov/ng_regulation/example-13-06-lng")
        self.assertEqual([f["item"] for f in rec["filings"]], [1, 2])
        self.assertEqual(len(rec["filings"][0]["files"]), 1, "split anchors to one file count once")
        self.assertEqual(rec["filings"][0]["kinds"], ["application"])
        self.assertEqual(rec["filings"][1]["kinds"], ["order"])
        self.assertIn("gives notice of receipt", rec["intro"])

    def test_2026_era_kinds_deadline_links(self):
        rec = d.parse_index_page(INDEX_2026, "https://www.energy.gov/hgeo/articles/example")
        f = {x["item"]: x for x in rec["filings"]}
        self.assertEqual(f[2]["kinds"], ["notice"])
        self.assertEqual(f[2]["deadline"]["date"], "2026-10-02")
        self.assertEqual(f[2]["deadline"]["time"], "4:30 p.m.")
        self.assertEqual(f[3]["kinds"], ["intervention", "protest"])
        self.assertEqual(f[3]["files"][1]["url"], "https://www.energy.gov/sites/default/files/2026-10/ex1.pdf")
        self.assertEqual(f[4]["kinds"], ["answer"])
        self.assertEqual(f[5]["kinds"], ["rehearing"], "a party's rehearing request is not a DOE order")
        self.assertEqual(f[6]["kinds"], ["off-the-record"])
        self.assertEqual(f[7]["kinds"], ["nepa"])
        self.assertTrue(d.allowed(f[3]["files"][0]["url"]))
        self.assertFalse(d.allowed(f[3]["files"][2]["url"]))

    def test_deadline_without_comma(self):
        dl = d.parse_deadline("Comments are due no later than 4:30 p.m. Eastern time, February 18, 2025")
        self.assertEqual(dl["date"], "2025-02-18")
        self.assertIsNone(d.parse_deadline("Comment"))

    def test_doe_rehearing_denial_is_order_and_rehearing(self):
        self.assertEqual(d.classify("DOE/HGEO Order No. 9999-B, Order Denying Request for Rehearing", "U.S. Department of Energy"),
                         ["rehearing", "order"])


class Commands(unittest.TestCase):
    def run_main(self, argv, api):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(d, "api_post", api), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = d.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_unknown_docket_exit_3(self):
        code, _, err = self.run_main(["docket", "99-999-LNG"], lambda *a, **k: [])
        self.assertEqual(code, 3)
        self.assertIn("docketYear='99'", err)

    def test_bad_docket_exit_2(self):
        with self.assertRaises(SystemExit) as cm:
            self.run_main(["parties", "CP22-21"], lambda *a, **k: None)
        self.assertEqual(cm.exception.code, 2)

    def test_source_error_exit_5(self):
        def boom(*a, **k):
            raise d.SourceError("HTTP 503")
        code, _, err = self.run_main(["search", "Example"], boom)
        self.assertEqual(code, 5)
        self.assertIn("unavailable", err)

    def test_pending_filters_by_year(self):
        rows = [docket_row([order(1, 0.0, None, status="Pending", otype="Pnd")], did=1, year=2026.0, seq=5.0),
                docket_row([order(2, 0.0, None, status="Pending", otype="Pnd")], did=2, year=2013.0, seq=9.0),
                docket_row([order(3, 5000.0, "2026-02-02")], did=3, year=2026.0, seq=6.0)]
        code, out, _ = self.run_main(["pending", "--since", "2020"], lambda *a, **k: rows)
        self.assertEqual(code, 0)
        self.assertIn("26-5-LNG", out)
        self.assertNotIn("13-9-LNG", out)
        self.assertNotIn("26-6-LNG", out)


if __name__ == "__main__":
    unittest.main()
