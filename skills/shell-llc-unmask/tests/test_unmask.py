"""Offline tests for unmask.py. Fixtures are synthetic; no name or record in them is real."""
import contextlib
import csv
import io
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
FX = HERE / "fixtures"
sys.path.insert(0, str(HERE.parent))
import unmask  # noqa: E402


def run(argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = unmask.main(argv)
    return code, out.getvalue()


def write_obs(rows):
    f = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, newline="")
    w = csv.DictWriter(f, fieldnames=["entity", "kind", "value", "layer", "source", "date"])
    w.writeheader()
    w.writerows(rows)
    f.close()
    return f.name


class Normalize(unittest.TestCase):
    def test_address_drops_suite_and_abbreviates(self):
        a = unmask.norm("address", "100 Sample Pkwy, Suite 400, Menlo Example CA")
        b = unmask.norm("address", "100 Sample Parkway Ste 200 Menlo Example CA")
        self.assertEqual(a, b)

    def test_mass_agent_is_generic(self):
        self.assertTrue(unmask.is_generic("registered_agent", unmask.norm("registered_agent", "C T Corporation System")))
        self.assertTrue(unmask.is_generic("address", unmask.norm("address", "1209 Orange Street, Wilmington DE")))
        self.assertFalse(unmask.is_generic("registered_agent", unmask.norm("registered_agent", "Smith & Jones LLC")))

    def test_phone_and_domain(self):
        self.assertEqual(unmask.norm("phone", "(225) 555-0100"), "2255550100")
        self.assertEqual(unmask.norm("domain", "https://www.example.org/about"), "example.org")


class Links(unittest.TestCase):
    def test_generic_agent_does_not_link(self):
        groups, _ = unmask.clusters(unmask.read_obs(FX / "observations.csv"))
        self.assertFalse(any("Unrelated Farms LLC" in g for g in groups))

    def test_manager_and_address_link(self):
        groups, _ = unmask.clusters(unmask.read_obs(FX / "observations.csv"))
        self.assertIn(["Bigco Data Centers LLC", "Heron Fields LLC", "Other Project LLC"], groups)

    def test_cli_marks_commercial_agent(self):
        code, out = run(["links", str(FX / "observations.csv")])
        self.assertEqual(code, 0)
        self.assertIn("(commercial agent: no signal)", out)


class Grade(unittest.TestCase):
    def test_two_record_ties_are_strong(self):
        level, reasons = unmask.grade(unmask.read_obs(FX / "observations.csv"), "Heron Fields LLC", "Bigco")
        self.assertEqual(level, "strong")
        self.assertTrue(any("ignored: shared commercial" in r for r in reasons))

    def test_press_alone_is_reported(self):
        p = write_obs([{"entity": "Heron Fields LLC", "kind": "claim", "value": "Bigco Platforms", "layer": "press",
                        "source": "Example Times", "date": "2026-07-27"}])
        self.assertEqual(unmask.grade(unmask.read_obs(p), "Heron Fields LLC", "Bigco Platforms")[0], "reported")

    def test_owner_statement_confirms(self):
        p = write_obs([{"entity": "Heron Fields LLC", "kind": "claim", "value": "Bigco Platforms Inc",
                        "layer": "owner", "source": "Bigco 10-K Exhibit 21", "date": "2027-02-01"}])
        self.assertEqual(unmask.grade(unmask.read_obs(p), "Heron Fields, L.L.C.", "Bigco Platforms")[0], "confirmed")

    def test_only_generic_ties_is_none(self):
        p = write_obs([
            {"entity": "A LLC", "kind": "registered_agent", "value": "Corporation Service Company", "layer": "state"},
            {"entity": "Owner Holdings LLC", "kind": "registered_agent", "value": "Corporation Service Company", "layer": "state"},
        ])
        self.assertEqual(unmask.grade(unmask.read_obs(p), "A LLC", "Owner")[0], "none")

    def test_missing_field_errors(self):
        p = write_obs([{"entity": "", "kind": "officer", "value": "x"}])
        self.assertEqual(unmask.main(["links", p]), 2)


class Timeline(unittest.TestCase):
    def test_days_before_announcement(self):
        code, out = run(["timeline", str(FX / "events.csv"), "--announce", "2026-09-01"])
        self.assertEqual(code, 0)
        first = out.index("2026-01-05")
        self.assertLess(first, out.index("2026-03-15"))
        self.assertIn("| 2026-01-05 | Heron Fields LLC | Registered with the Secretary of State | 239 |", out)
        self.assertIn("239 days before the public announcement", out)


if __name__ == "__main__":
    unittest.main()
