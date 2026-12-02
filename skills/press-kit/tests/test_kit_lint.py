"""Offline tests for kit_lint.py."""
import argparse
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import kit_lint as k  # noqa: E402

CAMPAIGN = {
    "headline": "399 acres in Luling",
    "notice": {"rows": [["Request", "C-3 to M-1 (689 ac) and M-2 (399 ac)"]]},
    "action": {"type": "hearing", "deadline": "2026-12-03T18:00", "date_confirmed": True,
               "where": "Council Chambers, St. Charles Parish Courthouse, 15045 River Road, Hahnville, LA",
               "ask": "Ask the Commission to recommend denial, or at the least to strike the 399 acres of M-2."},
}
SITE = {"name": "Bayou Blockade",
        "footer_html": '<p>Write to us: <a href="mailto:joseph@bayoublockade.com">x</a></p>'}
FACT_BASE = """# Facts
## 5. Don't say (accuracy guardrails)
- **"It’s a data center."** Nothing names one.
- **"The State denied the permit," "the Corps denied it"** Withdrawn, not denied.
- **Burial ground.** Outside the rezoning.
## 6. Next
- **"not a guardrail"** ignored
"""
GOOD_FLYER = """---
piece: flyer
---
# 399 acres of heavy industry in Luling?

**Thursday, Dec. 3, 6 p.m.** Council Chambers, 15045 River Road, Hahnville.
Ask the Commission to recommend denial, or strike the M-2.

From Bayou Blockade, neighbors in Destrehan. Not from St. Charles Parish.

## Facts used
- 399 acres — Ordinance 2026-0340
- Thursday, Dec. 3, 6 p.m., 15045 River Road — Herald Guide legal notice
"""


def opts(**kw):
    base = {"allow": k.allowlist(), "dont_say": [], "allow_donations": False}
    base.update(kw)
    return argparse.Namespace(**base)


def lint(text, kind=None, campaign=CAMPAIGN, **kw):
    meta, body, facts, has = k.split_piece(text)
    ev = k.Event(campaign, SITE)
    return k.lint_piece("x.md", kind or meta.get("piece"), body, facts, has, ev, opts(**kw), meta)


class Event(unittest.TestCase):
    def test_where_is_split(self):
        ev = k.Event(CAMPAIGN, SITE)
        self.assertEqual(ev.address, "15045 River Road")
        self.assertEqual(ev.town, "Hahnville")
        self.assertEqual(ev.venues, ["Council Chambers", "St. Charles Parish Courthouse"])
        self.assertEqual(ev.contact, "joseph@bayoublockade.com")
        self.assertEqual(set(ev.ask_terms), {"deny", "strike"})
        self.assertTrue({"M-2", "C-3"} <= ev.local_acronyms)


class Good(unittest.TestCase):
    def test_good_flyer_passes(self):
        errs, warns = lint(GOOD_FLYER)
        self.assertEqual(errs, [])

    def test_radio_spelled_date_and_time(self):
        text = ("---\npiece: radio-15\n---\nThree hundred ninety-nine acres could go heavy industrial. "
                "Thursday, December third, six p.m., the Courthouse in Hahnville. From Bayou Blockade.\n"
                "## Facts used\n- December 3, 6 p.m. — legal notice\n")
        errs, warns = lint(text)
        self.assertEqual(errs, [])


class Bad(unittest.TestCase):
    def test_wrong_weekday(self):
        errs, _ = lint(GOOD_FLYER.replace("Thursday, Dec. 3, 6", "Wednesday, Dec. 3, 6", 1))
        self.assertTrue(any("is a Thursday" in e for e in errs), errs)

    def test_missing_time_and_address(self):
        errs, _ = lint(GOOD_FLYER.replace("6 p.m.", "").replace("15045 River Road, ", ""))
        self.assertTrue(any("event time" in e for e in errs))
        self.assertTrue(any("street address" in e for e in errs))

    def test_group_name_is_not_a_blockade(self):
        errs, _ = lint(GOOD_FLYER)
        self.assertFalse(any("threat" in e for e in errs))
        errs, _ = lint(GOOD_FLYER.replace("Ask the Commission", "Block the road, then ask the Commission"))
        self.assertTrue(any("threat" in e for e in errs))

    def test_drone_invitation_is_an_error_mention_a_warning(self):
        errs, _ = lint(GOOD_FLYER.replace("Ask the", "Fly a drone over the site. Ask the"))
        self.assertTrue(any("drone" in e for e in errs))
        errs, warns = lint(GOOD_FLYER.replace("Ask the", "No drones needed. Ask the"))
        self.assertFalse(any("drone" in e for e in errs))
        self.assertTrue(any("drone" in w for w in warns))

    def test_official_look_and_identity_line(self):
        errs, _ = lint(GOOD_FLYER.replace("# 399", "# PUBLIC NOTICE 399").replace("Not from", "Also from"))
        self.assertTrue(any("official material" in e for e in errs))
        self.assertTrue(any("not from the parish" in e for e in errs))

    def test_donation_and_acronym(self):
        errs, _ = lint(GOOD_FLYER.replace("Ask the Commission", "Donate today. Ask the P&Z"))
        self.assertTrue(any("money" in e for e in errs))
        self.assertTrue(any("'P&Z'" in e for e in errs))
        self.assertFalse(any("'M-2'" in e for e in errs))

    def test_number_needs_a_source_line(self):
        errs, _ = lint(GOOD_FLYER.replace("Ask the", "About 515 acres are studied. Ask the"))
        self.assertTrue(any("515" in e for e in errs), errs)
        errs, _ = lint(GOOD_FLYER.replace("- 399 acres — Ordinance 2026-0340", "- 399 acres"))
        self.assertTrue(any("no source" in e for e in errs))

    def test_budget(self):
        errs, _ = lint(GOOD_FLYER.replace("Ask the", "word " * 200 + "Ask the"))
        self.assertTrue(any("budget" in e for e in errs))

    def test_unconfirmed_date_needs_expected(self):
        c = json.loads(json.dumps(CAMPAIGN))
        c["action"]["date_confirmed"] = False
        errs, _ = lint(GOOD_FLYER, campaign=c)
        self.assertTrue(any("expected" in e for e in errs))
        errs, _ = lint(GOOD_FLYER.replace("**Thursday", "Expected: **Thursday"), campaign=c)
        self.assertFalse(any("expected" in e for e in errs))

    def test_church_bulletin_endorsement(self):
        text = ("---\npiece: church-bulletin\n---\nOur church opposes the rezoning. Bayou Blockade invites you "
                "Thursday, Dec. 3, 6 p.m., Hahnville.\n## Facts used\n- Dec. 3, 6 p.m. — notice\n")
        errs, _ = lint(text)
        self.assertTrue(any("congregation" in e for e in errs))


class DontSay(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8")
        self.tmp.write(FACT_BASE)
        self.tmp.close()

    def tearDown(self):
        os.unlink(self.tmp.name)

    def test_parse_section_only(self):
        phrases, reminders = k.dont_say(self.tmp.name)
        self.assertEqual(phrases, ["It’s a data center", "The State denied the permit", "the Corps denied it"])
        self.assertEqual(reminders, ["Burial ground"])

    def test_curly_and_straight_apostrophes_match(self):
        phrases, _ = k.dont_say(self.tmp.name)
        errs, _ = lint(GOOD_FLYER.replace("Ask the", "It's a data center. Ask the"), dont_say=phrases)
        self.assertTrue(any("Don't say" in e for e in errs))


class Translation(unittest.TestCase):
    def test_separators_normalize_and_missing_numbers_flag(self):
        en = {"name": "flyer.md", "kind": "flyer", "lang": "en", "body": "1,088 acres, 399 of them. Dec. 3, 6 p.m."}
        es_ok = {"name": "flyer.es.md", "kind": "flyer", "lang": "es",
                 "body": "1.088 acres, 399 de ellos. 3 de dic., 6 p.m."}
        es_bad = dict(es_ok, name="flyer.es2.md", body="1.088 acres. 3 de dic., 6 p.m.")
        errs = k.lint_translations([en, es_ok, es_bad])
        self.assertNotIn("flyer.es.md", errs)
        self.assertIn("399", errs["flyer.es2.md"][0])

    def test_radio_translation_spells_numbers_like_the_english(self):
        en = {"name": "radio-15.md", "kind": "radio-15", "lang": "en",
              "body": "Thursday, December third, six p.m., the Courthouse in Hahnville."}
        vi_words = {"name": "radio-15.vi.md", "kind": "radio-15", "lang": "vi",
                    "body": "Thứ Năm, ngày mùng ba tháng mười hai, sáu giờ chiều, Hahnville."}
        vi_digits = dict(vi_words, name="radio-15.vi2.md", body="Thứ Năm, ngày 3 tháng 12, 6 giờ chiều.")
        errs = k.lint_translations([en, vi_words, vi_digits])
        self.assertNotIn("radio-15.vi.md", errs)
        self.assertIn("extra ['3', '6']", errs["radio-15.vi2.md"][0])

    def test_unreviewed_translation_warns(self):
        text = "---\npiece: flyer\nlang: es\n---\n399 acres, 15045 River Road\n## Facts used\n- 399 — x\n"
        errs, warns = lint(text)
        self.assertEqual(errs, [])
        self.assertTrue(any("reviewed_by" in w for w in warns))


    def test_translation_keeps_address_and_flags_church_parish(self):
        vi = ("---\npiece: flyer\nlang: vi\nreviewed_by: X\n---\n399 mẫu. Thứ Năm, ngày 3 tháng 12, 6 giờ chiều. "
              "Tòa án Giáo xứ St. Charles, Hahnville.\n## Facts used\n- 399 — x\n")
        errs, warns = lint(vi)
        self.assertTrue(any("street address" in e for e in errs), errs)
        self.assertTrue(any("giáo xứ" in w for w in warns), warns)
        fr = vi.replace("lang: vi", "lang: fr").replace("Giáo xứ", "paroisse") + "15045 River Road"
        fr = fr.replace("Hahnville.", "15045 River Road, Hahnville.")
        errs, warns = lint(fr)
        self.assertEqual(errs, [])
        self.assertFalse(any("church parish" in w for w in warns))


class Nextdoor(unittest.TestCase):
    POSTS = """# Campaign

**Post 1 — Friday, October 30** (posted 10/30)

The hearing is Thursday, Dec. 3, at 6 p.m.

**Post 2 — Monday, November 10**

Come on Wednesday, Dec. 3.
"""

    def test_split_and_heading_weekday(self):
        posts = k.split_nextdoor(self.POSTS)
        self.assertEqual([p[0] for p in posts], ["Post 1", "Post 2"])
        ev = k.Event(CAMPAIGN, SITE)
        e1, _ = k.lint_piece("p1", "nextdoor-post", posts[0][1], [], True, ev, opts(), posted=posts[0][2])
        self.assertEqual(e1, [])
        e2, _ = k.lint_piece("p2", "nextdoor-post", posts[1][1], [], True, ev, opts(), posted=posts[1][2])
        self.assertTrue(any("November 10 is a Tuesday" in e for e in e2), e2)
        self.assertTrue(any("is a Thursday" in e for e in e2), e2)


    def test_translated_posts_pair_by_label(self):
        with tempfile.TemporaryDirectory() as d:
            cj = os.path.join(d, "campaign.json")
            with open(cj, "w") as fh:
                json.dump(CAMPAIGN, fh)
            en, vi = os.path.join(d, "posts.md"), os.path.join(d, "posts.vi.md")
            with open(en, "w") as fh:
                fh.write(self.POSTS.replace("Wednesday", "Thursday").replace("November 10", "November 11"))
            with open(vi, "w", encoding="utf-8") as fh:
                fh.write("**Post 1 — Friday, October 30**\n\nThứ Năm, ngày 3 tháng 12, lúc 6 giờ chiều.\n\n"
                         "**Post 2 — Tuesday, November 11**\n\nHãy đến vào thứ Năm, 4 tháng 12.\n")
            r = k.run(argparse.Namespace(campaign=cj, site=None, group="Bayou Blockade", fact_base=None, allow="",
                                         allow_donations=False, today="2026-11-20", pieces=[], nextdoor=[en, vi]))
            f = r["files"]
            self.assertEqual(f["posts.vi.md: Post 1"]["errors"], [])
            self.assertEqual(f["posts.vi.md: Post 1"]["lang"], "vi")
            self.assertTrue(any("missing ['3']" in e for e in f["posts.vi.md: Post 2"]["errors"]), f)
            self.assertTrue(any("reviewed_by" in w for w in f["posts.vi.md: Post 2"]["warnings"]))
        self.assertIn("month number(s) [11]", k.number_diff("en", "Thursday, Dec. 3", "ngày 3 tháng 11"))
        self.assertIsNone(k.number_diff("en", "Thursday, December 3", "ngày 3 tháng 12"))


class LangOf(unittest.TestCase):
    def test_suffix_counts_only_for_known_codes(self):
        self.assertEqual(k.lang_of("/x/flyer.es.md", {}), "es")
        self.assertEqual(k.lang_of("/x/posts.old.md", {}), "en")
        self.assertEqual(k.lang_of("/x/flyer.md", {"lang": "vi"}), "vi")


class Cli(unittest.TestCase):
    def test_past_event_fails(self):
        with tempfile.TemporaryDirectory() as d:
            cj, piece = os.path.join(d, "campaign.json"), os.path.join(d, "flyer.md")
            with open(cj, "w") as fh:
                json.dump(CAMPAIGN, fh)
            with open(os.path.join(d, "site.json"), "w") as fh:
                json.dump(SITE, fh)
            with open(piece, "w") as fh:
                fh.write(GOOD_FLYER)
            self.assertEqual(k.main(["--campaign", cj, "--site", d, "--today", "2026-11-20", "--json", piece]), 0)
            self.assertEqual(k.main(["--campaign", cj, "--site", d, "--today", "2026-12-04", "--json", piece]), 1)


if __name__ == "__main__":
    unittest.main()
