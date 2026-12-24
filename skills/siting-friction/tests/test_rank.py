import csv
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import corps_near  # noqa: E402
import rank  # noqa: E402

COLS = ["site", "archetype", "track", "gate", "need", "kind", "months_low", "months_high", "after", "contest", "public_hook", "evidence"]


def write(rows):
    f = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, newline="")
    w = csv.writer(f)
    w.writerow(COLS)
    w.writerows(rows)
    f.close()
    return f.name


class RankTest(unittest.TestCase):
    def test_sequence_beats_parallel(self):
        # A: rezoning then PSD in sequence (5 + 18). B: Corps permit alongside PSD (max 18).
        p = write([
            ["A", "gen", "parish", "rezone", "required", "discretionary", 2, 5, "", "none", "yes", ""],
            ["A", "gen", "state", "psd", "required", "discretionary", 10, 18, "rezone", "none", "yes", ""],
            ["B", "gen", "federal", "ip", "required", "discretionary", 6, 12, "", "none", "yes", ""],
            ["B", "gen", "state", "psd", "required", "discretionary", 10, 18, "", "none", "yes", ""],
        ])
        res, _, _ = rank.score(rank.load(p))
        by = {r["site"]: r for r in res}
        self.assertEqual(by["A"]["high"], 23)
        self.assertEqual(by["B"]["high"], 18)
        self.assertEqual(by["B"]["rank"], 1)
        self.assertEqual(by["A"]["chain"], ["rezone", "psd"])

    def test_conditional_and_common_not_counted(self):
        p = write([
            ["*", "*", "state", "lpsc", "required", "discretionary", 8, 30, "", "high", "yes", ""],
            ["A", "*", "federal", "s408", "conditional", "discretionary", 4, 40, "", "low", "no", ""],
            ["A", "*", "state", "cup", "required", "discretionary", 2, 4, "", "high", "yes", ""],
        ])
        res, common, _ = rank.score(rank.load(p))
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]["high"], 4)
        self.assertEqual(res[0]["contested"], 6)  # 4 x 1.5 for a high-contest discretionary gate
        self.assertEqual([g["gate"] for g in common], ["lpsc"])
        self.assertEqual([g["gate"] for g in res[0]["conditional"]], ["s408"])

    def test_dependency_on_excluded_gate_does_not_wait(self):
        p = write([
            ["A", "x", "parish", "zba", "conditional", "discretionary", 1, 3, "", "high", "yes", ""],
            ["A", "x", "state", "psd", "required", "discretionary", 10, 18, "zba", "none", "yes", ""],
        ])
        res, _, _ = rank.score(rank.load(p))
        self.assertEqual(res[0]["high"], 18)

    def test_archetype_star_expands(self):
        p = write([
            ["A", "*", "federal", "jd", "required", "ministerial", 1, 3, "", "none", "no", ""],
            ["A", "grid", "state", "cup", "required", "discretionary", 2, 4, "jd", "low", "yes", ""],
            ["A", "gen", "state", "psd", "required", "discretionary", 10, 18, "", "med", "yes", ""],
        ])
        res, _, arches = rank.score(rank.load(p))
        self.assertEqual(arches, ["gen", "grid"])
        by = {r["archetype"]: r for r in res}
        self.assertEqual(by["grid"]["high"], 7)
        self.assertEqual(by["gen"]["contested"], 22.5)

    def test_bad_values_rejected(self):
        for row in (
            ["A", "x", "space", "g", "required", "discretionary", 1, 2, "", "none", "no", ""],
            ["A", "x", "state", "g", "required", "discretionary", 3, 2, "", "none", "no", ""],
            ["A", "x", "state", "g", "required", "discretionary", 1, 2, "missing", "none", "no", ""],
        ):
            with self.assertRaises(rank.GateError):
                rank.score(rank.load(write([row])))

    def test_cycle_rejected(self):
        p = write([
            ["A", "x", "state", "a", "required", "discretionary", 1, 2, "b", "none", "no", ""],
            ["A", "x", "state", "b", "required", "discretionary", 1, 2, "a", "none", "no", ""],
        ])
        with self.assertRaises(rank.GateError):
            rank.score(rank.load(p))


class CorpsNearTest(unittest.TestCase):
    SQUARE = [[[[-90.0, 30.0], [-89.99, 30.0], [-89.99, 30.01], [-90.0, 30.01], [-90.0, 30.0]]]]

    def test_inside_is_zero(self):
        self.assertEqual(corps_near.distance_m(-89.995, 30.005, self.SQUARE), 0.0)

    def test_outside_distance(self):
        d = corps_near.distance_m(-89.995, 30.02, self.SQUARE)  # 0.01 deg north of the edge
        self.assertAlmostEqual(d, 1105.4, delta=5)

    def test_hole_counts_as_outside(self):
        holed = [[self.SQUARE[0][0], [[-89.996, 30.004], [-89.994, 30.004], [-89.994, 30.006], [-89.996, 30.006], [-89.996, 30.004]]]]
        self.assertGreater(corps_near.distance_m(-89.995, 30.005, holed), 0)


if __name__ == "__main__":
    unittest.main()
