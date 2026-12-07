"""Offline tests for lists.py: turfs, do-not-contact, the git guard, and what each file may hold.

Run: python3 -B -m unittest discover -s skills/canvass-lists/tests

The homes are synthetic (made-up streets and owners); no resident's address is in the repository.
"""
import contextlib
import csv
import glob
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
LISTS = HERE.parent / "lists.py"


def home(n, street, ft, unit=None, occ=None, mail=None, part="M1"):
    return {"address": "%d %s" % (n, street), "unit": unit, "city": "TESTVILLE", "zip": "70000", "pin": "P%d" % n,
            "kind": "house", "lonlat": None, "ft": ft, "part_ft": {"M1": ft, "M2": ft + 3000}, "nearest_part": part,
            "owner_occupied": occ, "number": n, "street": street, "owner_mail": mail, "owner": "OWNER %d" % n}


HOMES = {"parish_name": "Test Parish", "origin": "footprint test.geojson", "radius_mi": 1.0, "parts": ["M1", "M2"],
         "sources": [{"label": "t", "source_url": "u", "authority": "parish", "vintage": "v"}], "notes": [],
         "excluded": {"duplicate address": 2}, "method": "synthetic",
         "homes": [home(101, "OAK ST", 200), home(102, "OAK ST", 210, occ=False, mail="PO BOX 9, X TX"),
                   home(103, "OAK ST", 220), home(104, "OAK ST", 230, occ=False, mail="PO BOX 9, X TX"),
                   home(105, "OAK ST", 240, occ=True, mail="105 OAK ST"),
                   home(7, "PINE RD", 1500), home(9, "PINE RD", 1600),
                   home(1, "FAR LN", 4000)]}


def run(*args):
    r = subprocess.run([sys.executable, "-B", str(LISTS)] + list(args), capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


class Build(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.homes = self.dir / "homes.json"
        self.homes.write_text(json.dumps(HOMES))
        self.out = self.dir / "out"

    def tearDown(self):
        self.tmp.cleanup()

    def build(self, *extra):
        code, msg = run("build", "--homes", str(self.homes), "--out", str(self.out), "--walk-mi", "0.5",
                        "--turf-size", "3", "--date", "2026-01-01", *extra)
        self.assertEqual(code, 0, msg)
        return msg

    def rows(self, name):
        with open(self.out / name, newline="") as fh:
            return list(csv.DictReader(fh))

    def test_walk_turfs_and_order(self):
        self.build()
        walk = self.rows("walk-2026-01-01.csv")
        self.assertNotIn("1 FAR LN", {r["address"] for r in walk})   # beyond --walk-mi
        t1 = [r["address"] for r in walk if r["turf"] == "T01"]
        self.assertEqual(t1, ["101 OAK ST", "103 OAK ST", "102 OAK ST"])  # odd up, even back
        self.assertEqual([r["address"] for r in walk if r["turf"] == "T02"], ["105 OAK ST", "104 OAK ST"])
        self.assertEqual(walk[0]["ft_to_M2"], "3200")

    def test_mail_resident_has_no_names(self):
        self.build()
        mail = self.rows("mail-resident-2026-01-01.csv")
        self.assertEqual(len(mail), 8)
        self.assertEqual({r["name"] for r in mail}, {"Current Resident"})

    def test_owner_mail_only_with_flag(self):
        self.build()                                                 # snapshot has owner_mail, flag not given
        self.assertFalse((self.out / "mail-owners-2026-01-01.csv").exists())

    def test_owner_mail_dedup_and_name_gate(self):
        self.build("--owner-mail")
        own = self.rows("mail-owners-2026-01-01.csv")
        self.assertEqual(len(own), 1)                                # two parcels, one mailing address
        self.assertEqual(own[0]["name"], "Property Owner")
        self.build("--owner-mail", "--owner-names")
        self.assertEqual(self.rows("mail-owners-2026-01-01.csv")[0]["name"], "OWNER 102")

    def test_set_aside_file_and_count(self):
        data = dict(HOMES, set_aside=[{"address": "50 MILL RD", "unit": None, "pin": "M9", "ft": 300, "zone": "M2",
                                       "reason": "not person-owned, in an industrial zoning district"}])
        self.homes.write_text(json.dumps(data))
        self.build()
        aside = self.rows("set-aside-2026-01-01.csv")
        self.assertEqual([(r["address"], r["zoning"]) for r in aside], [("50 MILL RD", "M2")])
        self.assertNotIn("50 MILL RD", {r["address_line1"] for r in self.rows("mail-resident-2026-01-01.csv")})
        summary = (self.out / "summary-2026-01-01.md").read_text()
        self.assertIn("Set aside as workplaces or non-addresses (not mailed or walked; see the private set-aside file): 1", summary)
        self.assertNotIn("MILL RD", summary)

    def test_summary_has_no_addresses(self):
        self.build()
        text = (self.out / "summary-2026-01-01.md").read_text()
        for h in HOMES["homes"]:
            self.assertNotIn(h["address"], text)
        self.assertIn("0-0.25 mi: 5", text)

    def test_do_not_contact_round_trip(self):
        self.build()
        walk = self.rows("walk-2026-01-01.csv")
        for r in walk:
            r["result"] = "NS" if r["address"] == "103 OAK ST" else "NH"
        edited = self.out / "walk-edited.csv"
        with open(edited, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(walk[0].keys()))
            w.writeheader()
            w.writerows(walk)
        dnc = self.out / "do-not-contact.txt"
        code, msg = run("dnc", "--from", str(edited), "--file", str(dnc))
        self.assertEqual(code, 0, msg)
        self.assertIn("103 OAK ST", dnc.read_text())
        self.build()
        self.assertNotIn("103 OAK ST", {r["address"] for r in self.rows("walk-2026-01-01.csv")})
        self.assertNotIn("103 OAK ST", {r["address_line1"] for r in self.rows("mail-resident-2026-01-01.csv")})

    def test_refuses_git_work_tree(self):
        subprocess.run(["git", "init", "-q", str(self.dir)], check=True)
        code, msg = run("build", "--homes", str(self.homes), "--out", str(self.out))
        self.assertNotEqual(code, 0)
        self.assertIn("git work tree", msg)
        self.assertFalse(glob.glob(str(self.out / "walk-*.csv")))


class AddressFile(unittest.TestCase):
    """The general route for a place with no registered parish layer: an address file, fully offline."""

    def test_end_to_end_from_address_file(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            (t / "site.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": [
                {"type": "Feature", "properties": {"zone": "A"}, "geometry": {"type": "Polygon", "coordinates": [
                    [[-91.0, 30.0], [-91.0, 30.01], [-90.99, 30.01], [-90.99, 30.0], [-91.0, 30.0]]]}}]}))
            (t / "addr.csv").write_text("lat,lon,address,city,state,zip\n"
                                        "30.005,-90.995,11 ELM ST,TESTVILLE,MS,39000\n"
                                        "30.005,-90.985,12 ELM ST,TESTVILLE,MS,39000\n"
                                        "30.5,-90.5,1 FAR LN,TESTVILLE,MS,39000\n")
            code, msg = run("build", "--footprint", str(t / "site.geojson"), "--addresses", str(t / "addr.csv"),
                            "--part-field", "zone", "--radius-mi", "1", "--out", str(t / "out"), "--date", "2026-01-01")
            self.assertEqual(code, 0, msg)
            with open(t / "out" / "mail-resident-2026-01-01.csv", newline="") as fh:
                mail = list(csv.DictReader(fh))
            self.assertEqual([r["address_line1"] for r in mail], ["11 ELM ST", "12 ELM ST"])
            self.assertEqual({r["state"] for r in mail}, {"MS"})
            self.assertEqual(mail[0]["ft_to_site"], "0")     # 11 ELM ST lies inside the site polygon
            self.assertEqual(mail[0]["band"], "inside")
            self.assertAlmostEqual(int(mail[1]["ft_to_site"]), 1583, delta=10)  # 0.005 deg east of the edge


if __name__ == "__main__":
    unittest.main()
