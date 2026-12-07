"""Offline tests for clipcore.py: timeline mapping, the mute filter, spec checks, pycaps placement.

Standard library only; run with
    python3 -B -m unittest discover -s skills/meeting-clips/tests
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import clipcore as cc  # noqa: E402


def W(w, s, e, src="main"):
    return {"w": w, "s": s, "e": e, "src": src}


class TimelineTest(unittest.TestCase):
    def setUp(self):
        self.tl = cc.Timeline([[10, 15], [20, 22.5], [30, 40]])

    def test_offsets_and_total(self):
        self.assertEqual(self.tl.offsets, [0.0, 5.0, 7.5])
        self.assertAlmostEqual(self.tl.total, 17.5)

    def test_to_out(self):
        self.assertEqual(self.tl.to_out(12), (2.0, 0))
        self.assertEqual(self.tl.to_out(21), (6.0, 1))
        self.assertEqual(self.tl.to_out(17), (None, None))  # cut away

    def test_clamp_out_snaps_forward(self):
        self.assertAlmostEqual(self.tl.clamp_out(17), 5.0)  # gap -> start of next cut
        self.assertAlmostEqual(self.tl.clamp_out(5), 0.0)
        self.assertAlmostEqual(self.tl.clamp_out(99), 17.5)

    def test_clamp_out_with_cuts_out_of_source_order(self):
        tl = cc.Timeline([[50, 55], [10, 15]])
        self.assertAlmostEqual(tl.clamp_out(12), 7.0)
        self.assertAlmostEqual(tl.clamp_out(5), 5.0)  # before both: the earliest source cut

    def test_spans_out_crosses_cuts(self):
        self.assertEqual(self.tl.spans_out(14, 21), [(4.0, 5.0), (5.0, 6.0)])

    def test_multi_source(self):
        tl = cc.Timeline([[10, 15], [10, 12, "plat"]], "rz")
        self.assertEqual(tl.to_out(11, "plat"), (6.0, 1))
        self.assertEqual(tl.to_out(11, "rz"), (1.0, 0))
        self.assertEqual(tl.to_out(11), (1.0, 0))

    def test_show_time(self):
        tl = cc.Timeline([[10, 15]])
        self.assertEqual(tl.show_time(0, {"main": {"show_offset": 1000}}), 1010)


class MuteFilterTest(unittest.TestCase):
    def setUp(self):
        self.tl = cc.Timeline([[0, 10]])
        self.words = [W("My", 1.0, 1.2), W("name", 1.2, 1.5), W("is", 1.5, 1.6), W("Jane", 1.6, 2.0),
                      W("Doe", 2.0, 2.4), W("and", 2.5, 2.7)]

    def kept(self, mutes):
        return [w["word"].strip() for w in cc.output_words(self.words, self.tl, mutes)]

    def test_inside_span_dropped(self):
        self.assertEqual(self.kept([[1.6, 2.4]]), ["My", "name", "is", "and"])

    def test_straddling_word_dropped(self):
        # "Doe" runs 2.0-2.4; a span ending at 2.1 still covers part of it, so it must go.
        self.assertNotIn("Doe", self.kept([[1.65, 2.1]]))
        self.assertNotIn("Jane", self.kept([[1.65, 2.1]]))

    def test_touching_edges_kept(self):
        self.assertEqual(self.kept([[2.4, 2.5]]), ["My", "name", "is", "Jane", "Doe", "and"])

    def test_mute_on_other_source_ignored(self):
        self.assertEqual(len(self.kept([[0, 10, "plat"]])), 6)

    def test_cut_away_words_dropped_and_times_shifted(self):
        tl = cc.Timeline([[0, 1.55], [2.45, 3]])
        out = cc.output_words(self.words, tl, [])
        self.assertEqual([w["word"].strip() for w in out], ["My", "name", "is", "and"])
        self.assertAlmostEqual(out[-1]["start"], 1.55 + 0.05)

    def test_pycaps_transcript_has_no_muted_words(self):
        out = cc.output_words(self.words, self.tl, [[1.6, 2.4]])
        t = cc.pycaps_transcript(out)
        text = " ".join(s["text"] for s in t["segments"])
        self.assertNotIn("Jane", text)
        self.assertEqual(t["language"], "en")
        self.assertIn("id", t["segments"][0])


class GroupingTest(unittest.TestCase):
    def test_pause_splits(self):
        ws = [dict(word=" a", start=0, end=0.2), dict(word=" b", start=0.3, end=0.5),
              dict(word=" c", start=1.2, end=1.4)]
        self.assertEqual([len(g) for g in cc.group_by_pause(ws)], [2, 1])


class PycapsLayoutTest(unittest.TestCase):
    def test_916_band(self):
        lay = cc.pycaps_layout(cc.LAYOUTS["916"])
        self.assertAlmostEqual(lay["max_width_ratio"], 0.741, places=3)
        self.assertAlmostEqual(lay["vertical_align"]["offset"], -0.058, places=3)
        self.assertEqual(lay["vertical_align"]["align"], "center")

    def test_45_band(self):
        lay = cc.pycaps_layout(cc.LAYOUTS["45"])
        self.assertAlmostEqual(lay["max_width_ratio"], 0.889, places=3)
        self.assertAlmostEqual(lay["vertical_align"]["offset"], -0.06, places=2)

    def test_formula_puts_line_centre_on_band_centre(self):
        L = cc.LAYOUTS["916"]
        off = cc.pycaps_layout(L)["vertical_align"]["offset"]
        H, h = L["H"], 0.052 * L["H"]
        top = (H - h) * (off + 0.5)
        self.assertAlmostEqual(top + h / 2, (L["cap_y0"] + L["cap_y1"]) / 2, delta=1)


class BrandAndVenueTest(unittest.TestCase):
    def test_parse_brand_md(self):
        text = "# Brand\n\nNotes.\n\n```json\n{\"video\": {\"accent\": \"#FF0000\"}}\n```\n"
        self.assertEqual(cc.parse_brand_md(text), {"video": {"accent": "#FF0000"}})
        self.assertEqual(cc.parse_brand_md("no block"), {})

    def test_load_brand_merges_over_defaults(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "b.md"
            p.write_text("```json\n{\"palette\": {\"bayou\": \"#000000\"}, \"video\": {\"accent\": \"#FF0000\"}}\n```")
            brand, origin = cc.load_brand(p, {"brand": {"site": "x.org"}})
        self.assertEqual(cc.brand_color(brand, "accent"), "#FF0000")
        self.assertEqual(cc.brand_color(brand, "background"), "#000000")  # palette name, overridden hex
        self.assertEqual(cc.brand_color(brand, "muted"), "#C9D1CC")
        self.assertIsNone(cc.brand_color(brand, "caption_highlight"))
        self.assertEqual(brand["site"], "x.org")
        self.assertIn("spec", origin)

    def test_missing_brand_uses_defaults(self):
        brand, origin = cc.load_brand(Path("/nonexistent/brand.md"))
        self.assertEqual(brand, cc.DEFAULT_BRAND)
        self.assertIn("defaults", origin)

    def test_unknown_palette_name(self):
        brand = cc.merge(cc.DEFAULT_BRAND, {"video": {"accent": "magenta"}})
        with self.assertRaises(cc.SpecError):
            cc.brand_color(brand, "accent")

    def test_hex(self):
        self.assertEqual(cc.hex_rgb("#12343B"), (18, 52, 59))
        with self.assertRaises(cc.SpecError):
            cc.hex_rgb("red")

    def test_venue_found_up_the_tree(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "venues.json").write_text(json.dumps(
                {"venues": {"hall": {"presets": {"wide": [0, 0, 1920]}}}}))
            sub = Path(d) / "clips"
            sub.mkdir()
            self.assertEqual(cc.venue_presets({}, sub), {"wide": [0, 0, 1920]})  # one venue: implied
            self.assertEqual(cc.venue_presets({"venue": "hall", "presets": {"x": [1, 2, 3]}}, sub),
                             {"wide": [0, 0, 1920], "x": [1, 2, 3]})
            with self.assertRaises(cc.SpecError):
                cc.venue_presets({"venue": "other"}, sub)

    def test_named_venue_without_file_is_an_error(self):
        with tempfile.TemporaryDirectory() as d:
            sub = Path(d) / "a" / "b" / "c" / "d" / "e"
            sub.mkdir(parents=True)
            with self.assertRaises(cc.SpecError):
                cc.venue_presets({"venue": "hall"}, sub)


class ValidateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "src.mp4").write_bytes(b"")
        (self.root / "words.json").write_text("[]")
        self.spec = {"source": "src.mp4", "words": "words.json", "cuts": [[10, 20], [30, 40]],
                     "labels": [{"from": 10, "to": 14, "text": "Parish staff"}],
                     "panels": [{"from": 10, "label": "a"}, {"from": 31, "label": "b"}],
                     "hook": {"text": "h", "dur": 2}, "end": {"title": ["t"]}, "source_line": "s"}

    def tearDown(self):
        self.tmp.cleanup()

    def test_good_spec(self):
        errors, warns = cc.validate(self.spec, self.root, [], {"wide": [0, 0, 1]})
        self.assertEqual(errors, [])

    def test_panels_out_of_order(self):
        self.spec["panels"].reverse()
        errors, _ = cc.validate(self.spec, self.root)
        self.assertTrue(any("out of order" in e for e in errors))

    def test_missing_files(self):
        self.spec["source"] = "nope.mp4"
        self.spec["panels"][0]["image"] = "nope.png"
        errors, _ = cc.validate(self.spec, self.root)
        self.assertTrue(any("source" in e for e in errors))
        self.assertTrue(any("image not found" in e for e in errors))

    def test_overlapping_cuts(self):
        self.spec["cuts"] = [[10, 20], [15, 25]]
        errors, _ = cc.validate(self.spec, self.root)
        self.assertTrue(any("overlap" in e for e in errors))

    def test_label_outside_cuts(self):
        self.spec["labels"] = [{"from": 21, "to": 29, "text": "x"}]
        errors, _ = cc.validate(self.spec, self.root)
        self.assertTrue(any("outside every cut" in e for e in errors))

    def test_unknown_preset(self):
        self.spec["shots"] = [{"from": 10, "box": "podium"}]
        errors, _ = cc.validate(self.spec, self.root, [], {"wide": [0, 0, 1]})
        self.assertTrue(any("not a preset" in e for e in errors))

    def test_cut_inside_word_warns(self):
        words = [W("everything", 19.8, 20.3)]
        _, warns = cc.validate(self.spec, self.root, words)
        self.assertTrue(any("ends at 20.0 inside 'everything'" in w for w in warns))

    def test_straddling_mute_is_an_error(self):
        self.spec["mute"] = [[12.0, 12.3]]
        words = [W("Jane", 12.2, 12.6)]
        errors, _ = cc.validate(self.spec, self.root, words)
        self.assertTrue(any("straddle" in e and "Jane" in e for e in errors))
        self.spec["mute"] = [[12.0, 12.6]]
        errors, _ = cc.validate(self.spec, self.root, words)
        self.assertEqual(errors, [])

    def test_mute_outside_cuts_warns(self):
        self.spec["mute"] = [[22, 25]]
        _, warns = cc.validate(self.spec, self.root, [])
        self.assertTrue(any("outside every cut" in w for w in warns))

    def test_no_cuts(self):
        self.spec["cuts"] = []
        errors, _ = cc.validate(self.spec, self.root)
        self.assertTrue(errors)

    def test_unknown_source_key(self):
        self.spec["cuts"] = [[10, 20, "plat"]]
        errors, _ = cc.validate(self.spec, self.root)
        self.assertTrue(any("unknown source" in e for e in errors))


class DescribeTest(unittest.TestCase):
    def test_links_in_show_time(self):
        spec = {"source": "x.mp4", "show_offset": 1000, "cuts": [[10, 12]],
                "official_url": "https://example.org/show/1?t={t}",
                "labels": [{"from": 10, "to": 12, "text": "Parish staff"}],
                "end": {"title": ["Council decides next."], "url": "example.org/c"}}
        text = cc.describe(spec, [W("Hello", 10.1, 10.5), W("there.", 10.5, 11)])
        self.assertIn("[16:50] https://example.org/show/1?t=1010 Parish staff: “Hello there.”", text)
        self.assertIn("https://example.org/c", text)
        self.assertIn("Full meeting: https://example.org/show/1", text)

    def test_clock(self):
        self.assertEqual(cc.clock(65), "1:05")
        self.assertEqual(cc.clock(3725), "1:02:05")


if __name__ == "__main__":
    unittest.main()
