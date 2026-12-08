"""Offline tests for stories.py (no network)."""
import contextlib
import csv
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import stories as s  # noqa: E402


def row(**kw):
    base = {c: "" for c in s.COLUMNS}
    base.update(id="S001", place="Bayou Gauche oyster reefs", parish="St. Charles",
                lat="29.7801", lon="-90.4102", precision="place", theme="fishing",
                period="1960s", narrator="Jane Doe", narrator_role="a Bayou Gauche oysterwoman",
                narrator_status="living-private", source_kind="oral-history",
                source="Example oral history project", citation="Doe interview, 2011, p. 4",
                public_citation="Oral history interview, 2011, p. 4",
                url="https://example.org/item/1", quote="We tonged the reef every winter.",
                rights="narrator-retains", published="no", consent="anonymous 2026-12-01",
                scope="public", burial="no", retrieved="2026-12-07")
    base.update(kw)
    return base


def run(argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = s.main(argv)
    return code, out.getvalue()


SQUARE = {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [[
    [-90.40, 29.95], [-90.39, 29.95], [-90.39, 29.96], [-90.40, 29.96], [-90.40, 29.95]]]}}


class Rules(unittest.TestCase):
    def test_clean_row(self):
        self.assertEqual(s.problems([row()]), ([], []))

    def test_required_and_vocab(self):
        errs, _ = s.problems([row(place="", theme="weather", scope="world")])
        self.assertTrue(any("place is empty" in e for e in errs))
        self.assertTrue(any("theme 'weather'" in e for e in errs))
        self.assertTrue(any("scope 'world'" in e for e in errs))

    def test_hunting_theme(self):
        self.assertEqual(s.problems([row(theme="hunting")]), ([], []))

    def test_deidentified_published_row(self):
        # De-identified archive transcripts (no name anywhere) are published, with no narrator.
        r = row(narrator="", narrator_role="", narrator_status="unknown", published="yes",
                consent="", public_citation="", rights="publisher-copyright")
        self.assertEqual(s.problems([r]), ([], []))
        self.assertIsNone(s.name_shown(r))
        self.assertNotIn("Jane", s.render([r], audience="public"))

    def test_quote_limit(self):
        errs, _ = s.problems([row(quote=" ".join(["word"] * 51))])
        self.assertTrue(any("51 words" in e for e in errs))
        self.assertEqual(s.problems([row(quote=" ".join(["word"] * 50))])[0], [])

    def test_living_narrator_needs_role(self):
        errs, _ = s.problems([row(narrator_role="")])
        self.assertTrue(any("narrator_role" in e for e in errs))
        errs, _ = s.problems([row(narrator_role="", narrator_status="unknown")])
        self.assertTrue(any("narrator_role" in e for e in errs))
        self.assertEqual(s.problems([row(narrator_role="", narrator_status="deceased")])[0], [])

    def test_url_or_locator(self):
        errs, _ = s.problems([row(url="")])
        self.assertTrue(any("url or a locator" in e for e in errs))
        self.assertEqual(s.problems([row(url="", locator="EDMS doc 11823456")])[0], [])

    def test_records_are_public_record(self):
        errs, _ = s.problems([row(source_kind="hearing-transcript", rights="narrator-retains")])
        self.assertTrue(any("public-record" in e for e in errs))

    def test_consent_format(self):
        self.assertTrue(s.problems([row(consent="yes")])[0])
        self.assertEqual(s.problems([row(consent="granted 2026-12-01")])[0], [])

    def test_declined_cannot_be_invited(self):
        errs, _ = s.problems([row(consent="declined 2026-12-01", invite="yes")])
        self.assertTrue(any("declined" in e for e in errs))

    def test_burial_public_coords_warn(self):
        _, warns = s.problems([row(burial="yes", theme="burial")])
        self.assertTrue(any("burial row is public" in w for w in warns))

    def test_duplicate_id(self):
        errs, _ = s.problems([row(), row()])
        self.assertTrue(any("duplicate" in e for e in errs))


class NameLeaks(unittest.TestCase):
    def test_public_row_needs_public_citation(self):
        errs, _ = s.problems([row(public_citation="")])
        self.assertTrue(any("public_citation" in e for e in errs))
        # Campaign-only rows and nameable narrators don't need one.
        self.assertEqual(s.problems([row(public_citation="", scope="campaign")])[0], [])
        self.assertEqual(s.problems([row(public_citation="", narrator_status="deceased")])[0], [])
        self.assertEqual(s.problems([row(public_citation="", consent="granted 2026-12-01")])[0],
                         [])

    def test_name_in_printed_fields_is_an_error(self):
        for field in ("public_citation", "quote", "source", "place", "narrator_role"):
            errs, _ = s.problems([row(**{field: "Interview with Doe family"})])
            self.assertTrue(any("'Doe'" in e and field in e for e in errs), field)

    def test_name_tokens_skip_stopwords(self):
        self.assertEqual(s.name_tokens("Alfred, Sal, and Salvador Blake Sunseri Jr."),
                         ["Alfred", "Sal", "Salvador", "Blake", "Sunseri"])

    def test_url_with_name_is_allowed(self):
        # Archive narrators agreed to publication; linking their page is fine (user, 2026-12-07).
        self.assertEqual(s.problems([row(url="https://voices.example.org/jane-doe")]), ([], []))

    def test_name_absent_from_public_render_and_geojson(self):
        r = row(narrator="Sam Favaro", narrator_role="a Baton Rouge tackle repairman",
                citation="Sam Favaro and Bill Favaro interviews conducted by D. Manger, 2015",
                public_citation="Occupational Folklife Project interview, Baton Rouge, 2015",
                locator="AFC 2014/023: 01985 Favaro")
        self.assertEqual(s.problems([r])[0], [])
        text = s.render([r], "public")
        self.assertNotIn("Favaro", text)
        self.assertIn("Occupational Folklife Project interview", text)
        self.assertNotIn("Favaro", json.dumps(s.geojson([r])))
        self.assertIn("Favaro", s.render([r], "campaign"))

    def test_burial_public_drops_quote_and_locator(self):
        r = row(burial="yes", theme="burial", narrator_status="deceased",
                quote="the graves behind the Hymel place", locator="tape 2, 14:05",
                public_citation="Oral history interview, 1978")
        v = s.view(r, "public")
        self.assertEqual((v["quote"], v["locator"]), ("", ""))
        self.assertEqual(v["citation"], "Oral history interview, 1978")
        self.assertNotIn("Hymel", s.render([r], "public"))

    def test_burial_citation_repeating_place_warns(self):
        _, warns = s.problems([row(burial="yes", theme="burial", place="Zion cemetery",
                                   citation="Notes on Zion cemetery, 1950")])
        self.assertTrue(any("repeats the place" in w for w in warns))


class PublishedRule(unittest.TestCase):
    """A story told in an intentionally findable public place may name its teller; a personal
    one (zine, diary, family recording, told to us) needs the teller's permission (user,
    2026-12-07)."""

    def test_published_story_names_living_narrator(self):
        r = row(published="yes", consent="", public_citation="")
        self.assertEqual(s.problems([r]), ([], []))
        self.assertEqual(s.view(r, "public")["who"], "Jane Doe")
        self.assertIn("Doe interview, 2011", s.render([r], "public"))

    def test_unpublished_public_needs_permission(self):
        for consent in ("", "none", "asked 2026-12-01", "declined 2026-12-01"):
            errs, _ = s.problems([row(consent=consent)])
            self.assertTrue(any("permission" in e for e in errs), consent)
        self.assertEqual(s.problems([row(consent="", scope="campaign")])[0], [])

    def test_anonymous_consent_hides_name_granted_shows_it(self):
        self.assertEqual(s.view(row(), "public")["who"], "a Bayou Gauche oysterwoman")
        self.assertEqual(s.view(row(consent="granted 2026-12-01"), "public")["who"], "Jane Doe")

    def test_published_required_and_checked(self):
        errs, _ = s.problems([row(published="")])
        self.assertTrue(any("published is empty" in e for e in errs))
        errs, _ = s.problems([row(published="maybe")])
        self.assertTrue(any("published 'maybe'" in e for e in errs))


class Views(unittest.TestCase):
    def test_public_hides_living_private_name(self):
        v = s.view(row(), "public")
        self.assertEqual(v["who"], "a Bayou Gauche oysterwoman")
        self.assertEqual(v["narrator"], "")
        self.assertEqual((v["lat"], v["lon"]), ("29.78", "-90.41"))

    def test_campaign_shows_name(self):
        self.assertEqual(s.view(row(), "campaign")["who"], "Jane Doe")

    def test_consent_granted_shows_name(self):
        self.assertEqual(s.view(row(consent="granted 2026-12-01"), "public")["who"], "Jane Doe")
        self.assertEqual(s.view(row(consent="asked 2026-12-01"), "public")["narrator"], "")

    def test_deceased_named(self):
        self.assertEqual(s.view(row(narrator_status="deceased"), "public")["who"], "Jane Doe")

    def test_burial_withheld_in_public(self):
        v = s.view(row(burial="yes", theme="burial", place="Family cemetery off River Rd"),
                   "public")
        self.assertEqual(v["place"], "St. Charles Parish (place withheld)")
        self.assertEqual((v["lat"], v["lon"]), ("", ""))
        self.assertNotIn("River Rd", s.render([row(burial="yes", theme="burial",
                                                   place="Family cemetery off River Rd")],
                                              "public"))

    def test_scopes_filter(self):
        rows = [row(id="S001", scope="private"), row(id="S002", scope="campaign"),
                row(id="S003", scope="public")]
        self.assertEqual([r["id"] for r in s.visible(rows, "public")], ["S003"])
        self.assertEqual([r["id"] for r in s.visible(rows, "campaign")], ["S002", "S003"])
        self.assertEqual(len(s.visible(rows, "private")), 3)

    def test_public_drops_consent_and_notes(self):
        v = s.view(row(consent="asked 2026-12-01", note="phone via cousin", invite="yes"),
                   "public")
        self.assertEqual((v["consent"], v["note"], v["invite"]), ("", "", ""))

    def test_render_orders_by_distance(self):
        rows = [row(id="S001", place="Far", lat="30.20", lon="-90.40"),
                row(id="S002", place="Near", lat="29.96", lon="-90.40")]
        fn, how = (lambda la, lo: s.haversine_km(la, lo, 29.955, -90.395)), "from the site point"
        text = s.render(rows, "campaign", fn, how)
        self.assertLess(text.index("## Near"), text.index("## Far"))

    def test_geojson_public_only_and_no_burial_points(self):
        rows = [row(id="S001"), row(id="S002", scope="campaign"),
                row(id="S003", burial="yes", theme="burial")]
        g = s.geojson(rows)
        self.assertEqual([f["properties"]["id"] for f in g["features"]], ["S001"])
        self.assertNotIn("narrator", g["features"][0]["properties"])
        self.assertEqual(g["features"][0]["properties"]["who"], "a Bayou Gauche oysterwoman")


class Geometry(unittest.TestCase):
    def test_haversine(self):
        # One degree of latitude is about 111 km.
        self.assertAlmostEqual(s.haversine_km(29.0, -90.0, 30.0, -90.0), 111.2, delta=0.3)

    def test_footprint_inside_zero(self):
        polys = [SQUARE["geometry"]["coordinates"]]
        self.assertEqual(s.footprint_km(29.955, -90.395, polys), 0.0)

    def test_footprint_edge_distance(self):
        polys = [SQUARE["geometry"]["coordinates"]]
        # 0.01 degree north of the north edge: about 1.1 km.
        self.assertAlmostEqual(s.footprint_km(29.97, -90.395, polys), 1.106, delta=0.02)

    def test_load_rings_feature_collection(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "f.geojson"
            p.write_text(json.dumps({"type": "FeatureCollection", "features": [SQUARE]}))
            self.assertEqual(len(s.load_rings(p)), 1)


class Commands(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve() / "home" / "proj"
        self.root.mkdir(parents=True)
        (self.root / "PROJECT.md").write_text("# p\n")
        self.idx = self.root / "stories" / "stories.csv"

    def tearDown(self):
        self.tmp.cleanup()

    def add(self, *extra):
        base = ["add", "--file", str(self.idx), "--place", "Good Hope", "--parish", "St. Charles",
                "--theme", "community", "--narrator-status", "deceased", "--source-kind",
                "newspaper", "--source", "Chronicling America", "--citation",
                "St. Charles Herald, 1921-01-08, p. 1", "--url", "https://www.loc.gov/x",
                "--rights", "public-domain", "--scope", "public", "--retrieved", "2026-12-07"]
        return run(base + list(extra))

    def test_root_default(self):
        with mock.patch.object(Path, "home", return_value=Path(self.tmp.name).resolve() / "home"):
            self.assertEqual(s.index_path(None, cwd=self.root / "stories"), self.idx)

    def test_refuses_plugin_path(self):
        with self.assertRaises(SystemExit):
            s.index_path(str(s.PLUGIN_ROOT / "stories.csv"))

    def test_add_defaults_published_by_kind(self):
        self.add()
        self.assertEqual(s.read_rows(self.idx)[0]["published"], "yes")
        with self.assertRaises(SystemExit):  # kind "other" must say
            run(["add", "--file", str(self.idx), "--place", "P", "--parish", "St. James",
                 "--theme", "faith", "--narrator-status", "deceased", "--source-kind", "other",
                 "--source", "family papers", "--citation", "C", "--locator", "box 1",
                 "--rights", "unknown", "--scope", "campaign", "--retrieved", "2026-12-07"])

    def test_add_assigns_ids_and_defaults(self):
        self.assertEqual(self.add()[0], 0)
        self.assertEqual(self.add("--lat", "29.99", "--lon", "-90.40")[0], 0)
        rows = s.read_rows(self.idx)
        self.assertEqual([r["id"] for r in rows], ["S001", "S002"])
        self.assertEqual((rows[0]["precision"], rows[0]["burial"]), ("parish", "no"))
        self.assertEqual(rows[1]["precision"], "place")

    def test_add_refuses_bad_row(self):
        self.add()
        with self.assertRaises(SystemExit):
            self.add("--quote", " ".join(["w"] * 60))
        self.assertEqual(len(s.read_rows(self.idx)), 1)

    def test_set_widening_needs_note(self):
        run(["add", "--file", str(self.idx), "--place", "P", "--parish", "St. James",
             "--theme", "faith", "--narrator-status", "deceased", "--source-kind", "book",
             "--source", "B", "--citation", "C", "--url", "https://x", "--rights",
             "publisher-copyright", "--scope", "private", "--retrieved", "2026-12-07"])
        with self.assertRaises(SystemExit):
            run(["set", "S001", "--file", str(self.idx), "--scope", "public"])
        self.assertEqual(run(["set", "S001", "--file", str(self.idx), "--scope", "public",
                              "--note", "published book, brief quote"])[0], 0)

    def test_render_and_geojson_write_files(self):
        self.add("--lat", "29.99", "--lon", "-90.40")
        fp = self.root / "site.geojson"
        fp.write_text(json.dumps(SQUARE))
        self.assertEqual(run(["render", "--file", str(self.idx), "--audience", "public",
                              "--footprint", str(fp)])[0], 0)
        text = (self.root / "stories" / "STORIES-public.md").read_text()
        self.assertIn("km from the site boundary", text)
        self.assertEqual(run(["geojson", "--file", str(self.idx), "--site", "29.955,-90.395"])[0],
                         0)
        g = json.loads((self.root / "stories" / "stories-public.geojson").read_text())
        self.assertIn("km_site", g["features"][0]["properties"])

    def test_invite_refuses_git_tree(self):
        self.add("--invite", "yes")
        with mock.patch.object(s, "in_git", return_value=True):
            with self.assertRaises(SystemExit):
                run(["invite", "--file", str(self.idx)])

    def test_invite_writes_private_list(self):
        self.add("--invite", "yes")
        self.add()
        out = Path(self.tmp.name) / "private"
        with mock.patch.object(s, "in_git", return_value=False):
            self.assertEqual(run(["invite", "--file", str(self.idx), "--out", str(out)])[0], 0)
        with open(out / "invite.csv", newline="") as f:
            self.assertEqual([r["id"] for r in csv.DictReader(f)], ["S001"])

    def test_check_exit_codes(self):
        self.add()
        self.assertEqual(run(["check", "--file", str(self.idx)])[0], 0)
        rows = s.read_rows(self.idx)
        rows[0]["theme"] = "nope"
        s.write_rows(self.idx, rows)
        self.assertEqual(run(["check", "--file", str(self.idx)])[0], 1)


if __name__ == "__main__":
    unittest.main()
