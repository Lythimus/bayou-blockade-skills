"""Offline tests for lists.py route: owner grouping, who is mailed, the Clerk-index join, coarse refusal, privacy.

Run: python3 -B -m unittest discover -s skills/canvass-lists/tests

Owners and addresses are synthetic; no landowner's name is in the repository.
"""
import csv
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
LISTS = HERE.parent / "lists.py"
spec = importlib.util.spec_from_file_location("lists", LISTS)
L = importlib.util.module_from_spec(spec)
spec.loader.exec_module(L)


def parcel(pin, owner, cross, kind="person or family", flags=(), mail="1 MAIN ST, TOWN LA 70000", stale=None, dist=0):
    r = {"parish": "test", "pin": pin, "owner": owner, "kind": kind, "flags": list(flags), "crossing_ft": cross,
         "acres_in_corridor": round(cross * 50 / 43560, 2), "dist_ft": dist, "along_ft": 100, "parcel_acres": 10.0,
         "legal": "LOT %s" % pin, "owner_authority": "parish", "mail": mail, "last_transfer": None}
    if stale:
        r["stale"] = stale
    return r


ROUTE = {"route": "line.geojson", "route_mi": 1.2, "route_ft": 6336, "width_ft": 50, "coarse": False,
         "route_source": "traced from the applicant's alignment sheets",
         "coverage": {"Test Parish": {"route_ft": 6336}}, "gaps": [], "on_no_parcel_ft": 120,
         "counts": {"parcels_crossed": 4, "parcels_near": 1, "owners_crossed": 3, "co_owned_crossed": 1,
                    "by_kind": {"person or family": 3, "public body": 1}},
         "unnumbered_polygons": [], "method": "synthetic", "honesty": ["a parcel layer is not a survey"],
         "parcels": [parcel("1", "DOE, JANE ET AL", 900, flags=["ET ALS"]),
                     parcel("2", "DOE, JANE ET AL", 300, flags=["ET ALS"]),
                     parcel("3", "ROE, RICHARD", 1200, stale="owner as of 2016"),
                     parcel("4", "TEST PARISH COUNCIL", 400, kind="public body", mail="PO BOX 1, TOWN LA"),
                     parcel("5", "NEAR, NED", 0, dist=40)]}

INDEX_MD = """| date | instrument | type | party 1 | party 2 | description |
|---|---|---|---|---|---|
| 2026-03-01 | 2026-001 | SERVITUDE | ROE, RICHARD | TEST PIPELINE LLC | SEC 4 T12S R5E |
| 2026-03-02 | 2026-002 | SALE | ROE, RICHARD | SMITH, ANN | LOT 9 |
| 2026-03-03 | 2026-003 | SALE | ROE, RICHARD | TEST PIPELINE LLC | LOT 10 |
"""


def run(*args):
    r = subprocess.run([sys.executable, "-B", str(LISTS)] + list(args), capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


class Route(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.saved = self.dir / "route.json"
        self.saved.write_text(json.dumps(ROUTE))
        self.out = self.dir / "out"

    def tearDown(self):
        self.tmp.cleanup()

    def go(self, *extra, data=None):
        if data is not None:
            self.saved.write_text(json.dumps(data))
        code, msg = run("route", "--saved", str(self.saved), "--out", str(self.out), "--date", "2026-01-01",
                        "--label", "Test Line", *extra)
        self.assertEqual(code, 0, msg)
        return msg

    def rows(self, name):
        with open(self.out / name, newline="") as fh:
            return list(csv.DictReader(fh))

    def test_owners_grouped_and_public_bodies_not_mailed(self):
        self.go()
        rows = {r["owner_of_record"]: r for r in self.rows("landowners-2026-01-01.csv")}
        self.assertEqual(rows["DOE, JANE ET AL"]["parcels"], "test:1 test:2")
        self.assertEqual(rows["DOE, JANE ET AL"]["crossing_ft"], "1200")
        self.assertIn("indivision", rows["DOE, JANE ET AL"]["notes"])
        self.assertEqual(rows["TEST PARISH COUNCIL"]["mail_by_default"], "no")
        self.assertIn("dated copy", rows["ROE, RICHARD"]["notes"])
        self.assertNotIn("NEAR, NED", rows)  # near, not crossed, unless --include-near

    def test_include_near(self):
        self.go("--include-near")
        self.assertIn("NEAR, NED", {r["owner_of_record"] for r in self.rows("landowners-2026-01-01.csv")})

    def test_index_join_reports_leads_not_absence(self):
        idx = self.dir / "index.md"
        idx.write_text(INDEX_MD)
        self.go("--servitudes", str(idx), "--company", "TEST PIPELINE")
        rows = {r["owner_of_record"]: r for r in self.rows("landowners-2026-01-01.csv")}
        self.assertIn("2026-001", rows["ROE, RICHARD"]["clerk_index_rows"])
        self.assertNotIn("2026-002", rows["ROE, RICHARD"]["clerk_index_rows"])  # a sale to someone else
        self.assertNotIn("2026-003", rows["ROE, RICHARD"]["clerk_index_rows"])  # not a servitude act
        self.assertEqual(rows["DOE, JANE ET AL"]["clerk_index_rows"], "none in the rows supplied")

    def test_servitudes_need_company(self):
        idx = self.dir / "index.md"
        idx.write_text(INDEX_MD)
        code, msg = run("route", "--saved", str(self.saved), "--out", str(self.out), "--servitudes", str(idx))
        self.assertNotEqual(code, 0)
        self.assertIn("--company", msg)

    def test_do_not_contact_by_owner_or_parcel(self):
        self.out.mkdir()
        (self.out / "do-not-contact.txt").write_text("roe, richard\ntest:4  # asked by phone\n")
        self.go()
        owners = {r["owner_of_record"] for r in self.rows("landowners-2026-01-01.csv")}
        self.assertEqual(owners, {"DOE, JANE ET AL"})

    def test_summary_has_no_names_or_addresses(self):
        self.go()
        text = (self.out / "summary-2026-01-01.md").read_text()
        for s in ("DOE", "ROE", "MAIN ST", "PO BOX"):
            self.assertNotIn(s, text)
        self.assertIn("Tracts crossed: 4", text)
        letter = (self.out / "letter-draft-2026-01-01.md").read_text()
        self.assertIn("Test Line", letter)
        self.assertIn("19:8(A)(3)", letter)

    def test_coarse_route_writes_no_owner_list(self):
        msg = self.go(data=dict(ROUTE, coarse=True))
        self.assertIn("COARSE", msg)
        self.assertFalse((self.out / "landowners-2026-01-01.csv").exists())
        self.assertFalse((self.out / "letter-draft-2026-01-01.md").exists())
        self.assertIn("COARSE ROUTE", (self.out / "summary-2026-01-01.md").read_text())

    def test_refuses_git_work_tree(self):
        subprocess.run(["git", "init", "-q", str(self.dir)], check=True)
        code, msg = run("route", "--saved", str(self.saved), "--out", str(self.out))
        self.assertNotEqual(code, 0)
        self.assertIn("git work tree", msg)


class Helpers(unittest.TestCase):
    def test_owner_keys(self):
        self.assertEqual(L.owner_keys("DOE, JANE; ROE, RICHARD"), ["DOE", "ROE"])
        self.assertEqual(L.owner_keys("ACME LAND LLC"), ["ACME LAND"])
        self.assertEqual(L.owner_keys(None), [])


if __name__ == "__main__":
    unittest.main()
