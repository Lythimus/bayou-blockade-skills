"""Offline tests for plumes.py. Every record is invented: Carbon Mapper's licence can be withdrawn,
so none of its data ships here.

Run: python3 -B -m unittest discover -s skills/carbon-mapper-plumes/tests
"""
import contextlib
import csv
import importlib.util
import io
import json
import os
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("plumes", os.path.join(HERE, "..", "plumes.py"))
pm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pm)

LA, LO = 30.0, -90.0
KX, KY = pm.metres_per_degree(LA)


def scene(sid, day="2024-03-01", inst="tan", clear=True, published=0):
    return {"id": sid, "timestamp": f"{day}T17:00:00Z", "instrument": inst, "not_cloudy": clear,
            "published_plume_count": published, "name": f"{inst}-{sid}"}


def plume(pid, sid, day="2024-03-01", inst="tan", gas="CO2", x=100, y=0, rate=5000.0, unc=900.0, hidden=False):
    return {"id": pid, "plume_id": pid, "scene_id": sid, "scene_timestamp": f"{day}T17:00:00Z",
            "instrument": inst, "gas": gas, "emission_auto": rate, "emission_uncertainty_auto": unc,
            "hide_emission": hidden, "sector": "1A1",
            "geometry_json": {"type": "Point", "coordinates": [LO + x / KX, LA + y / KY]}}


def report(scenes, plumes, edge=(), plants=(), radius=1000):
    return pm.build_report(LA, LO, radius, scenes, set(edge), plumes, list(plants))


def text(rep):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        pm.print_report(rep)
    return out.getvalue()


def row(rep, inst, gas):
    return next(r for r in rep["summary"] if (r["instrument"], r["gas"]) == (inst, gas))


class Counting(unittest.TestCase):
    def test_empty_pass_is_judged_near_the_plant_not_by_the_scene_count(self):
        rep = report([scene("a", published=4)], [])
        self.assertEqual(row(rep, "tan", "CO2")["clear_days_no_plume"], 1)

    def test_plume_outside_radius_does_not_fill_the_pass(self):
        rep = report([scene("a", published=1)], [plume("p", "a", x=1001)])
        self.assertEqual(rep["plumes"], [])
        self.assertEqual(row(rep, "tan", "CO2")["clear_days_no_plume"], 1)

    def test_near_misses_are_reported_and_far_ones_are_not(self):
        rep = report([scene("a")], [plume("p", "a", x=1036), plume("q", "a", x=2900), plume("r", "a", x=3100)])
        self.assertEqual((rep["plumes_just_outside"], rep["nearest_outside_m"]), (2, 1036))
        self.assertIn("JUST OUTSIDE THE CIRCLE: 2 more", text(rep))

    def test_plume_just_inside_radius_is_kept(self):
        self.assertEqual(len(report([scene("a")], [plume("p", "a", x=999)])["plumes"]), 1)

    def test_days_and_passes_are_counted_apart(self):
        rep = report([scene("a", inst="GAO"), scene("b", inst="GAO"), scene("c", "2024-03-02", "GAO")],
                     [plume("p", "a", inst="GAO")])
        r = row(rep, "GAO", "CO2")
        self.assertEqual((r["clear_passes"], r["clear_days"], r["days_with_plume"], r["clear_days_no_plume"]),
                         (3, 2, 1, 1))

    def test_gases_stay_apart(self):
        rep = report([scene("a")], [plume("p", "a", gas="CO2")])
        self.assertEqual(row(rep, "tan", "CO2")["clear_days_no_plume"], 0)
        self.assertEqual(row(rep, "tan", "CH4")["clear_days_no_plume"], 1)

    def test_instruments_stay_apart_on_the_same_day(self):
        rep = report([scene("a"), scene("b", inst="emi")], [plume("p", "a")])
        self.assertEqual(row(rep, "emi", "CO2")["clear_days_no_plume"], 1)

    def test_cloudy_and_unknown_cloud_passes_are_not_clear(self):
        rep = report([scene("a", clear=False), scene("b", "2024-03-02", clear=None)], [])
        r = row(rep, "tan", "CO2")
        self.assertEqual((r["passes"], r["clear_passes"], r["clear_days_no_plume"]), (2, 0, 0))

    def test_plume_on_a_cloudy_day_is_reported_but_adds_no_clear_day(self):
        r = row(report([scene("a", clear=False)], [plume("p", "a")]), "tan", "CO2")
        self.assertEqual((r["days_with_plume"], r["clear_days"], r["clear_days_no_plume"]), (1, 0, 0))

    def test_edge_pass_is_not_counted_as_an_empty_look(self):
        rep = report([scene("a"), scene("b", "2024-03-02")], [], edge=["b"])
        r = row(rep, "tan", "CO2")
        self.assertEqual((r["passes"], r["edge_passes"], r["clear_days"], r["clear_days_no_plume"]), (2, 1, 1, 1))

    def test_plume_whose_scene_misses_the_point_is_still_listed(self):
        rep = report([], [plume("p", "zz")])
        self.assertEqual(row(rep, "tan", "CO2")["days_with_plume"], 1)
        self.assertNotIn("NEVER LOOKED AT", text(rep))


class Output(unittest.TestCase):
    def test_no_scenes_is_never_looked_at(self):
        t = text(report([], []))
        self.assertIn("NEVER LOOKED AT", t)
        self.assertNotIn("no plume", t.lower())

    def test_only_cloudy_says_no_clear_look(self):
        self.assertIn("NO CLEAR LOOK", text(report([scene("a", clear=False)], [])))

    def test_hidden_rate_is_not_printed_even_when_a_number_is_present(self):
        rep = report([scene("a")], [plume("p", "a", rate=77777.0, hidden=True)])
        self.assertIsNone(rep["plumes"][0]["rate_kg_h"])
        t = text(rep)
        self.assertIn("rate not published", t)
        self.assertNotIn("77,777", t)

    def test_missing_rate_is_not_zero(self):
        rep = report([scene("a")], [plume("p", "a", rate=None, unc=None)])
        self.assertIsNone(rep["plumes"][0]["rate_kg_h"])

    def test_empty_satellite_days_are_called_weak_and_aircraft_days_are_not(self):
        self.assertIn("weak evidence", text(report([scene("a", inst="emi")], [])))
        self.assertNotIn("weak evidence", text(report([scene("a", inst="GAO")], [])))

    def test_rate_and_uncertainty_shown(self):
        self.assertIn("5,000 +/- 900 kg/h", text(report([scene("a")], [plume("p", "a")])))

    def test_credit_and_licence_always_printed(self):
        for rep in (report([], []), report([scene("a")], [plume("p", "a")])):
            self.assertIn("Data by Carbon Mapper", text(rep))
            self.assertIn("non-commercial", text(rep))

    def test_neighbours_listed_and_failure_said(self):
        plants = [{"name": "PLANT B", "distance_m": 700.0, "registry_id": "1", "status": "OPERATING"}]
        self.assertIn("PLANT B", text(report([scene("a")], [plume("p", "a")], plants=plants)))
        rep = pm.build_report(LA, LO, 1000, [scene("a")], set(), [plume("p", "a")], None)
        self.assertIn("could not be read", text(rep))

    def test_csv_carries_the_credit(self):
        rep = report([scene("a")], [plume("p", "a", hidden=True)])
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "x.csv")
            pm.write_csv(rep, path)
            with open(path, newline="") as f:
                rows = list(csv.DictReader(f))
        self.assertEqual(rows[0]["rate_kg_h"], "")
        self.assertIn("Data by Carbon Mapper", rows[0]["credit"])


class Fetching(unittest.TestCase):
    def pages(self, items, total=None):
        def fake(url, params):
            part = items[params["offset"]:params["offset"] + params["limit"]]
            return {"items": part, "bbox_count": len(items) if total is None else total}
        return fake

    def test_paging_returns_every_record(self):
        items = [{"id": i} for i in range(25)]
        with mock.patch.object(pm, "PAGE", 10), mock.patch.object(pm, "get_json", self.pages(items)):
            self.assertEqual(pm.fetch_all("plumes/annotated", {}, "bbox_count"), items)

    def test_exact_multiple_of_a_page(self):
        items = [{"id": i} for i in range(20)]
        with mock.patch.object(pm, "PAGE", 10), mock.patch.object(pm, "get_json", self.pages(items)):
            self.assertEqual(len(pm.fetch_all("plumes/annotated", {}, "bbox_count")), 20)

    def test_short_list_is_an_error(self):
        with mock.patch.object(pm, "get_json", self.pages([{"id": 1}], total=3)):
            with self.assertRaises(pm.SourceError):
                pm.fetch_all("plumes/annotated", {}, "bbox_count")

    def test_repeated_record_is_an_error(self):
        with mock.patch.object(pm, "get_json", self.pages([{"id": 1}, {"id": 1}])):
            with self.assertRaises(pm.SourceError):
                pm.fetch_all("plumes/annotated", {}, "bbox_count")

    def test_edge_scenes_are_those_missing_from_any_compass_point(self):
        near = [scene("a"), scene("b")]

        def fake(path, params, key):
            lon = json.loads(params["intersects"])["coordinates"][0]
            return near[:1] if lon > LO + 1e-9 else near
        with mock.patch.object(pm, "fetch_all", fake):
            scenes, edge = pm.fetch_scenes(LA, LO, 1000, None)
        self.assertEqual([s["id"] for s in scenes], ["a", "b"])
        self.assertEqual(edge, {"b"})

    def test_plants_are_one_row_each_and_open_if_any_record_is(self):
        def fake(url, params):
            f = {"attributes": {"REGISTRY_ID": "9", "PRIMARY_NAME": "P", "ACTIVE_STATUS": "PERMANENTLY CLOSED"},
                 "geometry": {"x": LO, "y": LA}}
            g = {"attributes": {**f["attributes"], "ACTIVE_STATUS": "OPERATING"}, "geometry": f["geometry"]}
            return {"features": [f, g]}
        with mock.patch.object(pm, "get_json", fake):
            got = pm.fetch_plants(LA, LO, 1000)
        self.assertEqual([(p["name"], p["status"]) for p in got], [("P", "OPERATING")])


class Arguments(unittest.TestCase):
    def bad(self, *argv):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as e:
            pm.main(list(argv))
        self.assertEqual(e.exception.code, 2)

    def test_bad_input(self):
        self.bad("-90.4", "30")
        self.bad("30", "-90", "--radius-m", "0")
        self.bad("30", "-90", "--start", "2024-02-31")
        self.bad("30", "-90", "--start", "2024-03-01", "--end", "2024-02-01")

    def test_date_window(self):
        self.assertEqual(pm.window("2022-01-01", "2022-12-31"), "2022-01-01T00:00:00Z/2022-12-31T23:59:59Z")
        self.assertIsNone(pm.window(None, None))

    def test_source_failure_exits_5(self):
        with mock.patch.object(pm, "get_json", side_effect=pm.SourceError("down")), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(pm.main(["30", "-90"]), 5)


if __name__ == "__main__":
    unittest.main()
