"""Offline tests for the SVI and EJI rank intervals: made-up distributions, no network."""
import os
import random
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import rank_intervals as R  # noqa: E402

# 0% ranks 0, then ranks jump, as CDC's do where many tracts share an estimate of zero.
JUMP = R.Steps([(0.0, 0.0)] + [(round(0.4 + 0.006 * i, 4), float(i)) for i in range(1, 101)])


def score(v):
    return {"RPL_X": JUMP(v["X"])}


def one(est, moe, published=None, **kw):
    published = JUMP(est) if published is None else published
    return R.intervals("22089062700", {"X": (est, moe, 1)}, score, {"RPL_X": published}, draws=1000, **kw)["RPL_X"]


class StepsTest(unittest.TestCase):
    def test_exact_between_and_beyond(self):
        s = R.Steps([(0.5, 10.0), (0.0, 0.0), (0.9, 20.0)])
        self.assertEqual([s(0.0), s(10.0), s(10.1), s(20.0), s(20.1)], [0.0, 0.5, 0.9, 0.9, 1.0])

    def test_pages_by_rank_value_not_offset(self):
        pages = [{"features": [{"attributes": {"RPL_X": 0.0, "HIGHEST": 1.0}}], "exceededTransferLimit": True},
                 {"features": [{"attributes": {"RPL_X": 0.5, "HIGHEST": 2.0}}]}]
        with mock.patch.object(R.A, "_request", side_effect=pages) as req:
            self.assertEqual(R.steps("L", "RPL_X", "SPL_X").ranks, [0.0, 0.5])
        sent = [c.args[1] for c in req.call_args_list]
        self.assertEqual([p["where"] for p in sent], ["RPL_X>=0", "RPL_X>0.0"])
        self.assertNotIn("resultOffset", sent[1])

    def test_service_error_is_not_an_empty_distribution(self):
        with mock.patch.object(R.A, "_request", return_value={"error": {"code": 400}}):
            with self.assertRaises(R.A.SourceError):
                R.steps("L", "RPL_X", "SPL_X")


class IntervalTest(unittest.TestCase):
    def test_no_margin_gives_a_point(self):
        r = one(50.0, None)
        self.assertEqual((r["low"], r["high"]), (r["published"], r["published"]))

    def test_interval_matches_the_margin(self):
        # A 90% margin of 10 points spans the 5th-95th percentile, 0.006 rank per point.
        r = one(50.0, 10.0)
        self.assertAlmostEqual(r["low"], JUMP(40), delta=0.01)
        self.assertAlmostEqual(r["high"], JUMP(60), delta=0.01)

    def test_zero_estimate_spans_held_and_varied(self):
        r = one(0.0, 1.0)
        self.assertEqual(r["low"], 0.0)
        self.assertGreater(r["high"], 0.4)

    def test_draws_stay_in_range(self):
        rng = random.Random(1)
        vals = [R.redraw({"X": (99.0, 20.0, 1), "Y": (1.0, 20.0, 1)}, rng, True) for _ in range(500)]
        self.assertTrue(all(0 <= n <= 100 for v in vals for n in v.values()))

    def test_unreproduced_rank_gets_no_interval(self):
        r = one(50.0, 10.0, published=0.10)
        self.assertIsNone(r["low"])
        self.assertIn("no interval", R.text(r))

    def test_same_tract_same_interval(self):
        self.assertEqual(one(50.0, 10.0), one(50.0, 10.0))

    def test_share_is_the_smaller_of_the_runs(self):
        s = R.summarize(0.8, [0.8] * 10, [0.7] * 5 + [0.8] * 5)
        self.assertEqual((s["low"], s["high"], s["share_ge_75"]), (0.7, 0.8, 0.5))


class MarginTest(unittest.TestCase):
    def test_share_moe_and_ratio_fallback(self):
        p, m = R.share_moe(100, 30, 1000, 50)
        self.assertAlmostEqual(p, 10.0)
        self.assertAlmostEqual(m, 100 * (900 - 25) ** 0.5 / 1000)
        self.assertAlmostEqual(R.share_moe(900, 10, 1000, 50)[1], 100 * (100 + 45 ** 2) ** 0.5 / 1000)

    def test_acs_sentinels_are_not_margins(self):
        def county(table, c, cols):
            row = ({"S1701_C01_001E": 1000.0, "S1701_C01_001M": 50.0, "S1701_C01_042E": 100.0, "S1701_C01_042M": 30.0}
                   if table == "S1701" else {"DP04_0047PE": 12.0, "DP04_0047PM": -888888888.0})
            return {"22089062700": row}
        with mock.patch.object(R, "acs_county", side_effect=county):
            got = R.acs_margins(["22089062700"])["22089062700"]
        self.assertIn("POV200", got)
        self.assertNotIn("RENTER", got)

    def test_too_many_tracts_refused(self):
        with self.assertRaises(SystemExit):
            R.svi_intervals([str(i) for i in range(R.MAX_TRACTS + 1)])


class EjiTest(unittest.TestCase):
    G = "22089062700"

    def run_eji(self, svi_minrty=50.0, acs=None):
        names = [n for d in R.EJI_DOMAINS.values() for n in d]
        ident = R.Steps([(i / 1000, i / 10) for i in range(1001)])
        total = {f"EPL_{n}": ident for n in names}
        ranks = [f"RPL_{d}" for d in R.EJI_DOMAINS] + ["RPL_SVM"] + [f"RPL_{c}" for c in R.EJI_COMPOSITES]
        total.update({r: R.Steps([(i / 1000, i * 14 / 1000) for i in range(1001)]) for r in ranks})
        row = {f"E_{n}": 50.0 for n in names}
        row.update(RPL_EBM=0.6, RPL_HVM=0.4, RPL_CBM=0.9)
        row.update({f"RPL_{d}": total[f"RPL_{d}"](0.5 * len(g)) for d, g in R.EJI_DOMAINS.items()})
        row["RPL_SVM"] = total["RPL_SVM"](7.0)
        for c, others in R.EJI_COMPOSITES.items():
            row[f"RPL_{c}"] = total[f"RPL_{c}"](row["RPL_SVM"] + sum(row[f"RPL_{m}"] for m in others))
        svi = {f"{p}_{R.FROM_SVI.get(n, n)}": v for n in names for p, v in (("EP", 50.0), ("MP", 10.0))}
        svi["EP_MINRTY"] = svi_minrty
        acs = {"side_effect": acs} if acs else {"return_value": {self.G: {"POV200": (50.0, 9.0), "RENTER": (50.0, 9.0)}}}
        with mock.patch.object(R, "distributions", return_value=total), \
             mock.patch.object(R, "acs_margins", **acs), \
             mock.patch.object(R, "rows_by_id", side_effect=lambda layer, *a: {self.G: row if layer == R.EJI else svi}):
            return R.eji_intervals([self.G], draws=200)[self.G]

    def test_all_margins_found(self):
        r = self.run_eji()
        self.assertEqual(r["held_fixed"], [])
        self.assertLess(r["ranks"]["RPL_SVM"]["low"], r["ranks"]["RPL_SVM"]["high"])

    def test_margin_of_a_different_estimate_is_not_used(self):
        r = self.run_eji(svi_minrty=20.0)
        self.assertEqual(r["held_fixed"], ["MINRTY"])
        self.assertEqual(r["ranks"]["RPL_SVM_DOM1"]["low"], r["ranks"]["RPL_SVM_DOM1"]["high"])

    def test_acs_outage_is_reported(self):
        r = self.run_eji(acs=R.A.SourceError("down"))
        self.assertEqual(r["held_fixed"], ["POV200", "RENTER"])
        self.assertTrue(any("NOT CHECKED" in n for n in R.notes(r)))


if __name__ == "__main__":
    unittest.main()
