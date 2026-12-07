"""Offline tests for the campaign-watch core: diff, baseline, failure handling, deadlines, state location.

Run: python3 -B -m unittest discover -s skills/campaign-watch/tests
"""
import contextlib
import datetime as dt
import io
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import watch  # noqa: E402

TODAY = dt.date.today()


def item(key, status="a", deadline=None):
    it = {"key": key, "date": "2026-01-01", "title": "item %s" % key, "url": "", "track": {"status": status}}
    if deadline:
        it["deadline"] = {"date": deadline, "what": "due"}
    return it


def source(items=None, complete=False, error=None, gaps=None):
    def fetch(cfg, since, until):
        if error:
            raise error
        return {"items": list(items or []), "gaps": list(gaps or []), "checked": ["ok"]}
    return SimpleNamespace(NAME="fake", NEEDS=(), COMPLETE=complete, REPLAYABLE=True, SUMMARY="", fetch=fetch)


class Diff(unittest.TestCase):
    def test_baseline_marks_nothing_new(self):
        new, changed, gone, snap = watch.diff([item("1"), item("2")], {}, complete=True, baseline=True)
        self.assertEqual((new, changed, gone), ([], [], []))
        self.assertEqual(set(snap), {"1", "2"})

    def test_new_changed_and_gone_on_complete_source(self):
        _, _, _, snap = watch.diff([item("1"), item("2")], {}, True, True)
        new, changed, gone, snap2 = watch.diff([item("1", "b"), item("3")], snap, True, False)
        self.assertEqual([i["key"] for i in new], ["3"])
        self.assertEqual(changed[0][1], {"status": ("a", "b")})
        self.assertEqual([g["key"] for g in gone], ["2"])
        self.assertNotIn("2", snap2)

    def test_windowed_source_keeps_items_that_left_the_window(self):
        _, _, _, snap = watch.diff([item("1")], {}, False, True)
        new, changed, gone, snap2 = watch.diff([], snap, False, False)
        self.assertEqual(gone, [])
        self.assertIn("1", snap2)

    def test_duplicate_keys_count_once(self):
        new, _, _, snap = watch.diff([item("1"), item("1")], {}, False, False)
        self.assertEqual(len(new), 1)


class RunSource(unittest.TestCase):
    def state(self):
        return {"since": "2026-01-01", "snapshots": {}, "last_ok": {}}

    def test_failed_source_keeps_snapshot(self):
        st = self.state()
        watch.run_source(source([item("1")]), st, TODAY, TODAY, False)
        res = watch.run_source(source(error=OSError("down")), st, TODAY, TODAY, False)
        self.assertIn("error", res)
        self.assertIn("1", st["snapshots"]["fake"])

    def test_gaps_suppress_gone_even_for_complete_source(self):
        st = self.state()
        watch.run_source(source([item("1"), item("2")], complete=True), st, TODAY, TODAY, False)
        res = watch.run_source(source([item("1")], complete=True, gaps=["page 2 not read"]), st, TODAY, TODAY, False)
        self.assertEqual(res["gone"], [])
        self.assertIn("2", st["snapshots"]["fake"])

    def test_replay_lists_everything_as_new(self):
        res = watch.run_source(source([item("1"), item("2")]), self.state(), TODAY, TODAY, True)
        self.assertEqual(len(res["new"]), 2)

    def test_rerun_window_overlaps_last_read(self):
        st = self.state()
        st["last_ok"]["fake"] = "2026-06-30"
        since, _ = watch.window(st, source(), dt.date(2026, 7, 7), False)
        self.assertEqual(since, dt.date(2026, 6, 30) - dt.timedelta(days=watch.RERUN_OVERLAP))


class Report(unittest.TestCase):
    def test_deadlines_deduplicated_and_future_only(self):
        soon = (TODAY + dt.timedelta(days=3)).isoformat()
        past = (TODAY - dt.timedelta(days=3)).isoformat()
        results = [{"name": "fake", "items": [item("1", deadline=soon), item("1", deadline=soon), item("2", deadline=past)]}]
        self.assertEqual([d[0] for d in watch.deadlines(results, TODAY)], [soon])


class DeadlinePersistence(unittest.TestCase):
    def test_deadline_listed_after_item_leaves_window(self):
        later = (TODAY + dt.timedelta(days=40)).isoformat()
        st = {"since": "2026-01-01", "snapshots": {}, "last_ok": {}}
        watch.run_source(source([item("1", deadline=later)]), st, TODAY, TODAY, False)
        res = watch.run_source(source([]), st, TODAY, TODAY, False)
        self.assertEqual([d[0] for d in watch.deadlines([res], TODAY, st["snapshots"])], [later])


class StateLocation(unittest.TestCase):
    def test_refuses_folder_inside_plugin(self):
        with self.assertRaises(SystemExit):
            watch.check_dir(str(watch.PLUGIN_ROOT / "skills" / "campaign-watch" / "w"))

    def test_save_is_atomic_and_readable(self):
        with tempfile.TemporaryDirectory() as d:
            watch.save(d, {"since": "2026-01-01"})
            self.assertEqual(watch.load(d)["since"], "2026-01-01")
            self.assertFalse((Path(d) / "watch.tmp").exists())


class DocketKey(unittest.TestCase):
    def test_docket_takes_numeric_id_only(self):
        with tempfile.TemporaryDirectory() as d:
            a = SimpleNamespace(dir=d, name="t", term=None, parish=None, ai=None, bill=None, docket=["U-37853"],
                                source=None, since=None)
            with self.assertRaises(SystemExit) as e:
                watch.cmd_add(a)
            self.assertIn("numeric docketId", str(e.exception))
            with contextlib.redirect_stdout(io.StringIO()):
                watch.cmd_add(SimpleNamespace(**dict(vars(a), docket=["32689"])))
            self.assertEqual(watch.load(d)["dockets"], ["32689"])


if __name__ == "__main__":
    unittest.main()
