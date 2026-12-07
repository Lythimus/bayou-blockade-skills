"""Offline tests for damages.py, it_ledger.py and the frozen archive. Expected archive values were read
by hand from EPA's workbooks (2024 BPT release, 2023 incidence release) and the 2023 SC-GHG report,
fetched 2026-11-20/21; the 2025 SOCMI figure is also TSD Table 8."""
import csv
import os
import sys
import tempfile
import unittest
from argparse import Namespace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import damages as D  # noqa: E402
import it_ledger as IL  # noqa: E402

IX = D.index(D.load_bpt())
SC = D.load_scghg()
HDR = "chemical,cas,amount,unit,basis,source_doc,page,ocr_verified\n"


def write(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def usd(year, metric, scope, sector, pol, dr, est):
    return IX[("usd", year, metric, scope, sector, pol, "", dr, est)][0]


class Archive(unittest.TestCase):
    def test_bpt_spot_values(self):
        self.assertEqual(usd(2025, "pm", "national", "synthetic-organic-chemical", "PM2.5", "0.02", "lo"), 141000)
        self.assertEqual(usd(2030, "pm", "SOUTH", "refineries", "PM2.5", "0.03", "lo"), 179000)
        self.assertEqual(usd(2030, "pm", "national", "refineries", "PM2.5", "0.03", "lo"), 395000)
        self.assertEqual(usd(2030, "pm", "LA", "industrial-boilers", "PM2.5", "0.03", "lo"), 124000)
        self.assertEqual(usd(2030, "pm", "LA", "electricity-generating-units", "PM2.5", "0.03", "lo"), 74800)
        self.assertEqual(usd(2030, "o3", "LA", "electricity-generating-units", "NOx", "0.03", "long"), 99300)
        self.assertEqual(usd(2030, "o3", "LA", "industrial-boilers", "NOx", "0.03", "long"), 67800)
        self.assertEqual(usd(2030, "pm", "SOUTH", "eaf-iis-combined", "NOx", "0.03", "lo"), 15300)

    def test_incidence_spot_values(self):
        k = ("incidence", 2030, "o3", "SOUTH", "synthetic-organic-chemical", "NOx", "Mortality Respiratory", "", "long")
        self.assertEqual(IX[k][0], 0.00817)
        k = ("incidence", 2030, "o3", "LA", "electricity-generating-units", "NOx", "Mortality Respiratory", "", "long")
        self.assertEqual(IX[k][0], 0.00867)
        k = ("incidence", 2030, "pm", "national", "synthetic-organic-chemical", "PM2.5", "Mortality All Cause", "", "hi")
        self.assertEqual(IX[k][0], 0.029)

    def test_egu_endpoint_suffix_normalized(self):
        self.assertFalse(any(k[6].endswith("per short ton") for k in IX if k[0] == "incidence"))

    def test_scghg(self):
        self.assertEqual([SC[(2024, "CO2", r)] for r in D.GHG_RATES], [128, 208, 356])
        self.assertEqual(SC[(2030, "CH4", "0.02")], 2403)
        self.assertEqual(len(SC), 61 * 3 * 3)

    def test_every_row_traceable_to_a_sheet(self):
        self.assertTrue(all("!" in src for _, src in IX.values()))


class Inputs(unittest.TestCase):
    def test_classify(self):
        self.assertEqual(D.classify("PM2.5", ""), "PM2.5")
        self.assertEqual(D.classify("Nitrogen Oxides", ""), "NOx")
        self.assertEqual(D.classify("Ammonia", ""), "NH3")
        self.assertEqual(D.classify("whatever", "74-82-8"), "CH4")
        self.assertIsNone(D.classify("PM10", ""))
        self.assertIsNone(D.classify("CO2e", ""))
        self.assertIsNone(D.classify("Benzene", "71-43-2"))

    def test_units(self):
        self.assertEqual(D.to_short_tpy(10, "tpy", None), 10)
        self.assertEqual(D.to_short_tpy(4000, "lb/yr", None), 2)
        self.assertAlmostEqual(D.to_short_tpy(1, "tonnes/yr", None), 1 / 0.90718474)
        self.assertEqual(D.to_short_tpy(1, "lb/hr", 8760), 4.38)
        with self.assertRaises(SystemExit):
            D.to_short_tpy(1, "lb/hr", None)
        with self.assertRaises(SystemExit):
            D.to_short_tpy(1, "kg/day", None)

    def test_mixed_bases_refused(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "e.csv")
            write(p, HDR + "NOx,,10,tpy,PTE,a,1,yes\nNOx,,5,tpy,actual,b,2,yes\n")
            with self.assertRaises(SystemExit):
                D.read_emissions(p, None)

    def test_rows_of_one_basis_add_and_pm10_reported(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "e.csv")
            write(p, HDR + "NOx,,10,tpy,PTE,a,1,yes\nNOx,,2000,lb/yr,PTE,b,2,no\nPM10,,9,tpy,PTE,c,3,no\n")
            used, skipped = D.read_emissions(p, None)
            self.assertEqual(used["NOx"]["tpy"], 11)
            self.assertEqual(used["NOx"]["unverified"], 1)
            self.assertEqual([c for c, _ in skipped], ["PM10"])


class Scope(unittest.TestCase):
    def test_precedence(self):
        self.assertEqual(D.pick_usd(IX, 2030, "industrial-boilers", "pm", "PM2.5")[0], "LA")
        self.assertEqual(D.pick_usd(IX, 2030, "refineries", "pm", "PM2.5")[0], "SOUTH")
        self.assertEqual(D.pick_usd(IX, 2030, "taconite-mining", "pm", "PM2.5")[0], "national")
        self.assertIsNone(D.pick_usd(IX, 2030, "electric-arc-furnaces", "pm", "PM2.5")[0])

    def test_corrupt_egu_2025_pm_has_no_value(self):
        self.assertIsNone(D.pick_usd(IX, 2025, "electricity-generating-units", "pm", "PM2.5")[0])


class Estimate(unittest.TestCase):
    def run_est(self, csv_text, **kw):
        d = tempfile.mkdtemp()
        p = os.path.join(d, "e.csv")
        write(p, HDR + csv_text)
        a = Namespace(emissions=p, sector=kw.get("sector", "refineries"), year=kw.get("year", 2030),
                      ghg_year=kw.get("ghg_year"), hours=None, ledger=kw.get("ledger"), out=os.path.join(d, "out"))
        D.cmd_estimate(a)
        rows = IL.read(os.path.join(a.out, "ledger-rows.csv"))
        with open(os.path.join(a.out, "DAMAGES.md"), encoding="utf-8") as f:
            md = f.read()
        return rows, md, d

    def test_bpt_rows(self):
        rows, md, _ = self.run_est("PM2.5,,100,tpy,PTE,app,12,yes\n")
        self.assertEqual(IL.check_all(rows), [])
        usd_rows = [r for r in rows if r["unit"] == "USD/yr"]
        self.assertEqual(len(usd_rows), 3)
        r3 = next(r for r in usd_rows if r["discount_rate"] == "0.03")
        self.assertEqual(float(r3["low"]), 100 * usd(2030, "pm", "SOUTH", "refineries", "PM2.5", "0.03", "lo"))
        self.assertEqual(float(r3["high"]), 100 * usd(2030, "pm", "SOUTH", "refineries", "PM2.5", "0.03", "hi"))
        self.assertEqual(r3["dollar_year"], "2019")
        self.assertEqual(r3["party"], "national-public")
        self.assertIn("SOUTH", r3["method"])
        self.assertTrue(any(r["unit"] == "deaths/yr" for r in rows))
        self.assertIn("no longer monetizing", md)
        self.assertNotIn("residents-near-site", {r["party"] for r in rows})

    def test_scghg_rows(self):
        rows, md, _ = self.run_est("CO2,124-38-9,1000,tpy,PTE,app,3,yes\n", ghg_year=2030)
        sc_rows = [r for r in rows if r["category"] == "environment"]
        self.assertEqual([r["discount_rate"] for r in sc_rows], list(D.GHG_RATES))
        r2 = next(r for r in sc_rows if r["discount_rate"] == "0.02")
        self.assertEqual(float(r2["low"]), round(1000 * 0.90718474 * 230))
        self.assertEqual(r2["party"], "global-public")
        self.assertEqual(r2["dollar_year"], "2020")
        self.assertIn("EO 14154", r2["limit"])
        self.assertIn("EO 14154", md)

    def test_missing_value_is_unquantified_row(self):
        rows, md, _ = self.run_est("PM2.5,,50,tpy,PTE,app,1,yes\n", sector="electric-arc-furnaces")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["low"], "")
        self.assertIn("not zero", md)

    def test_ledger_append(self):
        d = tempfile.mkdtemp()
        led = os.path.join(d, "it-ledger.csv")
        self.run_est("NOx,,100,tpy,PTE,app,1,yes\n", ledger=led)
        rows = IL.read(led)
        self.assertEqual(rows[0]["id"], "L001")
        self.assertEqual(IL.check_all(rows), [])


def lrow(**kw):
    base = dict(side="cost", category="health", item="x", party="national-public", low="1", high="2",
                unit="USD/yr", dollar_year="2019", discount_rate="0.03", period="annual",
                basis="published-value", source="s", pin="p", method="m", limit="l", written_by="t",
                date="2026-11-21")
    base.update(kw)
    return {c: base.get(c, "") for c in IL.COLUMNS}


class Ledger(unittest.TestCase):
    def test_validation(self):
        self.assertEqual(IL.validate(lrow(), 1), [])
        self.assertEqual(IL.validate(lrow(party="global-public"), 1), [])
        self.assertEqual(IL.validate(lrow(party="regional-public:St. James"), 1), [])
        self.assertTrue(IL.validate(lrow(side="net"), 1))
        self.assertTrue(IL.validate(lrow(low="5", high="2"), 1))
        self.assertTrue(IL.validate(lrow(low="5", high=""), 1))
        self.assertTrue(IL.validate(lrow(dollar_year=""), 1))
        self.assertTrue(IL.validate(lrow(discount_rate="3"), 1))
        self.assertTrue(IL.validate(lrow(period="30 years"), 1))
        self.assertEqual(IL.validate(lrow(low="", high="", dollar_year=""), 1), [])

    def test_add_assigns_ids_and_refuses_duplicates(self):
        d = tempfile.mkdtemp()
        led, new = os.path.join(d, "l.csv"), os.path.join(d, "n.csv")
        IL.write(led, [])
        IL.write(new, [lrow(), lrow()])
        IL.cmd_add(Namespace(ledger=led, rows=new))
        self.assertEqual([r["id"] for r in IL.read(led)], ["L001", "L002"])
        IL.write(new, [lrow(id="L001")])
        with self.assertRaises(SystemExit):
            IL.cmd_add(Namespace(ledger=led, rows=new))

    def test_render_groups_never_nets(self):
        rows = [lrow(id="L001"), lrow(id="L002", low="10", high="20"),
                lrow(id="L003", discount_rate="0.07"),
                lrow(id="L004", side="benefit", category="jobs", unit="jobs", dollar_year="", discount_rate="",
                     basis="applicant-claim", low="400", high="400"),
                lrow(id="L005", side="benefit", category="jobs", unit="jobs", dollar_year="", discount_rate="",
                     basis="reported-actual", low="210", high="210"),
                lrow(id="L006", item="drainage", low="", high="", dollar_year="", discount_rate="")]
        out = IL.render(rows)
        self.assertIn("11–22", out)            # L001 + L002 share a group
        self.assertNotIn("12–24", out)         # the 7% row is not added to them
        self.assertIn("with no number", out)
        self.assertIn("Claimed against reported", out)
        self.assertNotIn("net", out.lower().replace("never netted", "").replace("netted", ""))


    def test_render_keeps_category_and_party_apart(self):
        common = dict(side="cost", unit="USD/yr", dollar_year="2025", discount_rate="", period="annual",
                      basis="reported-actual")
        rows = [lrow(id="L001", category="tourism-recreation", party="regional-public:St. Charles",
                     low="24000000", high="24000000", **common),
                lrow(id="L002", category="tourism-recreation", party="regional-public:River Parishes",
                     low="967151", high="967151", **common),
                lrow(id="L003", category="fisheries", party="state-public", low="50000000", high="50000000",
                     **common)]
        out = IL.render(rows)
        self.assertNotIn("group total", out)  # three groups of one row each

if __name__ == "__main__":
    unittest.main()
