"""Offline tests for baseline.py and the frozen archive. Expected values were read by hand from LTR
Vol. 9 Appendix A1/A4 and Appendix B (March 2026), the Census 2020-2010 Louisiana tract relationship
file (January 2022), and IARC's list of classifications by cancer site (last update 18 May 2026)."""
import csv
import os
import sys
import tempfile
import unittest
from argparse import Namespace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import baseline as B  # noqa: E402

LTR = B.load_ltr()
REL = B.load_rel()
IARC = B.read_csv("iarc-sites.csv")


class Archive(unittest.TestCase):
    def test_ltr_counts(self):
        tract_rows = [r for r in LTR.values() if r["geoid10"] != "22"]
        self.assertEqual(len(tract_rows), 4448)
        self.assertEqual(len([r for r in LTR.values() if r["geoid10"] == "22"]), 17)
        self.assertEqual(sum(1 for r in tract_rows if r["site"] == "all"), 931)

    def test_ltr_spot_values(self):
        r = LTR[("all", "22089062200")]
        self.assertEqual((r["rate"], r["rr"], r["p"], r["cases_per_yr"]), ("526.0", "1.03", "0.7468", "16.5"))
        self.assertEqual(LTR[("all", "22")]["rate"], "510.9")
        self.assertEqual(LTR[("lung", "22")]["rate"], "67.0")
        self.assertNotIn(("all", "22089062400"), LTR)

    def test_military_from_appendix_b(self):
        # Its '#' is printed on a line of its own in A1, so only Appendix B marks it.
        self.assertIn("Barksdale", LTR[("all", "22015011001")]["military"])
        self.assertEqual(LTR[("all", "22015010500")]["military"], "")

    def test_iarc_sites(self):
        got = {(r["site"], r["evidence"]) for r in IARC if r["agent"] == "Benzene"}
        self.assertIn(("Acute myeloid leukaemia", "sufficient"), got)
        self.assertIn(("Lung", "limited"), got)
        self.assertIn(("Chronic lymphocytic leukaemia", "limited"),
                      {(r["site"], r["evidence"]) for r in IARC if r["agent"] == "Ethylene oxide"})
        self.assertFalse(any("Tony Garnier" in r["site"] or r["agent"] in ("c",) for r in IARC))


class Sites(unittest.TestCase):
    def test_match_and_aliases(self):
        hits, unmatched = B.match_chemicals(["benzene", "hexavalent chromium", "chloroprene"], IARC)
        self.assertEqual(unmatched, ["chloroprene"])
        self.assertIn(("Chromium(VI) compounds", "Lung", "lung"),
                      {(h["agent"], h["iarc_site"], h["ltr_site"]) for h in hits})
        self.assertFalse(any(h["agent"].lower().startswith("ethylbenzene") for h in hits))

    def test_ltr_mapping(self):
        self.assertEqual(B.ltr_site_for("Acute myeloid leukaemia")[0], "leukemia")
        self.assertEqual(B.ltr_site_for("Pharynx: nasopharynx")[0], "oral")
        self.assertIsNone(B.ltr_site_for("Nasal cavity and paranasal sinus")[0])


class Overlaps(unittest.TestCase):
    def test_sliver_and_main(self):
        o = B.overlaps("22089062400", REL)
        self.assertEqual(o[0]["geoid10"], "22089062400")
        self.assertFalse(o[0]["sliver"])
        self.assertTrue(next(x for x in o if x["geoid10"] == "22089062301")["sliver"])

    def test_unknown_tract_is_an_error(self):
        with self.assertRaises(SystemExit):
            B.overlaps("22089999999", REL)


def places(t, m, v, lo="1", hi="2", cat="HLTHOUT"):
    return dict(locationname=t, measureid=m, measure=m.lower(), categoryid=cat, year="2023", data_value=v,
                low_confidence_limit=lo, high_confidence_limit=hi)


LIVE = dict(
    places_tract=[places("22089062200", "CASTHMA", "10.8", "9.5", "12.1"),
                  places("22089062200", "CANCER", None)],
    places_county=[dict(locationid="22089", locationname="St. Charles", measureid="CASTHMA", data_value="9.9")],
    places_state=[dict(locationname=f"t{i}", measureid="CASTHMA", data_value=str(v))
                  for i, v in enumerate([8, 9, 10, 11, 12])],
    eji=[dict(GEOID="22089062200", RPL_HVM=0.8, EPL_ASTHMA=0.7278, EPL_CANCER=0.3218, EPL_CHD=0.7008,
              EPL_MHLTH=0.8, EPL_DIABETES=0.92, EPL_TOTCR=0.9248, EPL_DSLPM=0.9206)],
    retrieved="2026-11-21")


class Report(unittest.TestCase):
    def test_assemble(self):
        d = B.assemble(["22089062200"], ["leukemia"], LIVE, LTR, REL)
        self.assertEqual(d["sites"], ["all", "leukemia"])
        c = next(m for m in d["places"] if m["measure"] == "CASTHMA")["tracts"]["22089062200"]
        self.assertEqual((c["pct"], c["parish"]), (60, 9.9))
        self.assertIn(("22089062200", "CANCER"), d["suppressed"])
        e = d["cancer"][0]
        self.assertIsNone(e["sites"]["leukemia"])
        self.assertEqual(B.ltr_call(e["sites"]["all"]), "not significantly different")

    def test_render_and_csv(self):
        out = tempfile.mkdtemp()
        fx = os.path.join(out, "live.json")
        import json
        with open(fx, "w", encoding="utf-8") as f:
            json.dump(LIVE, f)
        B.cmd_report(Namespace(tracts="22089062200,22089062400", sites="lung", measures="default",
                               fixture=fx, out=out))
        with open(os.path.join(out, "BASELINE.md"), encoding="utf-8") as f:
            md = f.read()
        self.assertIn("ascertain the cause of cancer", md)
        self.assertIn("not published", md)
        self.assertIn("| 22089062200 | 4 |", md)
        self.assertIn("not in EJI", md)
        with open(os.path.join(out, "baseline.csv"), encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        self.assertTrue(any(r["comparison"] == "not published" for r in rows))

    def test_bad_inputs(self):
        for kw in (dict(tracts="2208906220", sites="lung"), dict(tracts="22089062200", sites="lungs")):
            with self.assertRaises(SystemExit):
                B.cmd_report(Namespace(measures="default", fixture=None, out=tempfile.mkdtemp(), **kw))


if __name__ == "__main__":
    unittest.main()
