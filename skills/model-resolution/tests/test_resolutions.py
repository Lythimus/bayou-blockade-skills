"""Offline tests for resolutions.py (no network)."""
import contextlib
import io
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import resolutions as r  # noqa: E402

TEMPLATE = HERE.parent / "templates" / "resolution.md"


def row(**kw):
    base = {c: "" for c in r.COLUMNS}
    base.update(id="R001", body="Test Parish Police Jury", parish="Test", body_type="police_jury",
                instrument="resolution", date="2025-12-08", status="passed",
                source_url="https://example.org/minutes.pdf", source_kind="minutes")
    base.update(kw)
    return base


def run(argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = r.main(argv)
    return code, out.getvalue()


class Validation(unittest.TestCase):
    def test_clean_row(self):
        errs, warns = r.problems([row()])
        self.assertEqual((errs, warns), ([], []))

    def test_passed_without_source_is_error(self):
        errs, _ = r.problems([row(source_url="", source_kind="")])
        self.assertTrue(any("needs a source" in m for _, m in errs))

    def test_press_only_is_warning_not_error(self):
        errs, warns = r.problems([row(source_kind="press")])
        self.assertEqual(errs, [])
        self.assertTrue(any("press only" in m for _, m in warns))

    def test_agenda_does_not_prove_passage(self):
        _, warns = r.problems([row(source_kind="agenda")])
        self.assertTrue(any("scheduled" in m for _, m in warns))

    def test_invalid_status_and_date(self):
        errs, _ = r.problems([row(status="adopted", date="12/8/2025")])
        msgs = " ".join(m for _, m in errs)
        self.assertIn("status 'adopted'", msgs)
        self.assertIn("date '12/8/2025'", msgs)

    def test_month_precision_date_ok(self):
        self.assertEqual(r.problems([row(date="2025-05")])[0], [])

    def test_duplicate_id(self):
        errs, _ = r.problems([row(), row()])
        self.assertTrue(any("duplicate" in m for _, m in errs))

    def test_binding_passed_warns(self):
        _, warns = r.problems([row(instrument="ordinance")])
        self.assertTrue(any("binding" in m for _, m in warns))

    def test_asked_needs_no_source(self):
        self.assertEqual(r.problems([row(status="asked", source_url="", source_kind="")])[0], [])


class Render(unittest.TestCase):
    def test_binding_and_press_never_models(self):
        rows = [row(id="R001"), row(id="R002", instrument="moratorium", status="enjoined",
                                     source_kind="court_ruling"),
                row(id="R003", source_kind="press"), row(id="R004", instrument="ordinance")]
        self.assertEqual([x["id"] for x in rows if r.is_model(x)], ["R001"])
        out = r.render(rows)
        models = out.split("## Binding")[0]
        self.assertIn("Test Parish Police Jury", models)
        self.assertEqual(models.count("| 2025-12-08 |"), 1)
        binding = out.split("## Binding")[1].split("## Everything")[0]
        self.assertEqual(binding.count("| 2025-12-08 |"), 2)

    def test_pipe_in_title_escaped(self):
        self.assertIn("a \\| b", r.render([row(title="a | b")]))


class Seed(unittest.TestCase):
    def test_known_csv_has_no_errors(self):
        errs, _ = r.problems(r.read_rows(r.KNOWN))
        self.assertEqual(errs, [])

    def test_known_csv_models_are_primary_resolutions(self):
        rows = r.read_rows(r.KNOWN)
        for x in rows:
            if r.is_model(x):
                self.assertEqual(x["instrument"], "resolution")
                self.assertIn(x["source_kind"], r.PRIMARY)
        self.assertTrue(any(x["instrument"] in r.BINDING for x in rows))
        self.assertFalse(any(r.is_model(x) for x in rows if x["instrument"] in r.BINDING))

    def test_rapides_clauses_map_to_menu(self):
        """Backtest: every resolved clause of Rapides 12/8/2025 has a menu item."""
        menu = TEMPLATE.read_text(encoding="utf-8")
        rapides = {"expropriation": "R5", "local-option": "R6", "task force": "R7"}
        for phrase, code in rapides.items():
            line = next((ln for ln in menu.splitlines() if ln.startswith("| %s |" % code)), "")
            self.assertIn("Rapides", line, "%s (%s) lacks the Rapides precedent" % (code, phrase))

    def test_template_has_no_binding_clause_in_menu(self):
        menu = TEMPLATE.read_text(encoding="utf-8").split("## Out of bounds")[0]
        for word in ("prohibit", "moratorium", "setback", "ban "):
            self.assertNotRegex(menu.lower(), re.escape(word), word)


class Files(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.f = str(self.d / "resolutions.csv")

    def tearDown(self):
        self.tmp.cleanup()

    def test_init_add_set_check(self):
        self.assertEqual(run(["init", "--file", self.f, "--seed"])[0], 0)
        n = len(r.read_rows(self.f))
        code, out = run(["add", "--file", self.f, "--body", "Town of X Board of Aldermen",
                         "--parish", "X", "--body-type", "municipal", "--date", "2026-12-01",
                         "--title", "Opposing the terminal", "--position", "oppose"])
        self.assertEqual(code, 0)
        rid = out.strip()
        self.assertEqual(rid, "R%03d" % (n + 1))
        self.assertEqual(r.read_rows(self.f)[-1]["status"], "asked")
        with self.assertRaises(SystemExit):  # passed with no source is refused
            run(["set", "--file", self.f, rid, "--status", "passed"])
        run(["set", "--file", self.f, rid, "--status", "passed", "--source-kind", "minutes",
             "--source-url", "https://example.org/m.pdf"])
        self.assertEqual(r.read_rows(self.f)[-1]["status"], "passed")
        self.assertEqual(run(["check", "--file", self.f])[0], 0)

    def test_check_fails_on_error(self):
        r.write_rows(Path(self.f), [row(status="passed", source_url="")])
        code, out = run(["check", "--file", self.f])
        self.assertEqual(code, 1)
        self.assertIn("ERROR", out)

    def test_refuses_to_write_inside_plugin(self):
        with self.assertRaises(SystemExit):
            r.tracker_path(str(r.PLUGIN_ROOT / "resolutions.csv"))

    def test_finds_project_root(self):
        home = self.d / "home"
        root = home / "campaign"
        sub = root / "a" / "b"
        sub.mkdir(parents=True)
        (root / "PROJECT.md").write_text("---\n---\n")
        with mock.patch.object(r.Path, "home", return_value=home):
            self.assertEqual(r.find_project_root(sub), root.resolve())
            self.assertEqual(r.tracker_path(None, cwd=sub),
                             root.resolve() / "resolution" / "resolutions.csv")
            # PROJECT.md at $HOME itself doesn't make $HOME a project
            (root / "PROJECT.md").unlink()
            (home / "PROJECT.md").write_text("")
            self.assertIsNone(r.find_project_root(sub))

    def test_no_project_root_outside_home(self):
        self.assertIsNone(r.find_project_root(Path(os.sep)))


if __name__ == "__main__":
    unittest.main()
