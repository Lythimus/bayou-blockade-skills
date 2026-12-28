"""Offline tests for uptake.py. Fixtures are OCR text of pages from one LDEQ air permit (AI 242248,
permit 1340-00390-00): draft EDMS 14462848, response 14603566, final 14602059. Commenter names are cut."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import uptake as U  # noqa: E402

FX = os.path.join(os.path.dirname(__file__), "fixtures")


def fx(name):
    with open(os.path.join(FX, name), encoding="utf-8") as fh:
        return fh.read()


DRAFT, FINAL, RESPONSE = fx("draft.txt"), fx("final.txt"), fx("response.txt")
HEAD = "SPECIFIC REQUIREMENTS\nAI ID: 1 - X\n"


def page(n, body, head=HEAD):
    return "=== PAGE %d ===\n%s%s\n" % (n, head, body)


class Parse(unittest.TestCase):
    def test_garbled_part_number_is_repaired(self):
        for raw in ("LAC 33:1I1.501.C.6", "LAC 33:11.501.C.6", "LAC 33:H1.501.C.6", "LAC 33:1II.501.C.6",
                    "LAC 33:11].501.C.6"):
            self.assertEqual(U.norm_cite(raw), "LAC 33:III.501.C.6")
        self.assertEqual(U.norm_cite("LAC 33:IX.1113.B"), "LAC 33:IX.1113.B")
        self.assertEqual(U.norm_cite("40 CFR 60.71 0a(i)"), "40 CFR 60.710a(i)")

    def test_every_condition_on_the_final_pages(self):
        conds = U.conditions(FINAL)
        self.assertEqual([c.num for c in conds], list(range(77, 138)))
        by = {c.num: c for c in conds}
        self.assertEqual((by[103].unit, by[103].page), ("EQT 0042", 27))
        self.assertEqual(by[101].cite, "LAC 33:III.2107.E.2")
        self.assertEqual(by[121].unit, "EQT 0044")

    def test_unit_carries_over_a_page_without_a_unit_line(self):
        text = page(1, "EQT 0001 Tank\n1 [LAC 33:III.501.C.6] One.") + page(2, "2 [LAC 33:III.501.C.6] Two.")
        self.assertEqual([c.unit for c in U.conditions(text)], ["EQT 0001", "EQT 0001"])

    def test_page_with_a_garbled_or_missing_heading_is_still_read(self):
        for head in ("CIFIC UIREMENTS\nAI ID: 1 - X\n", "PECIFIC REQUIREMEN\n", "AI ID: 1 - X\n"):
            text = page(1, "EQT 0001 T\n1 [LAC 33:III.501.C.6] One.") + page(2, "2 [LAC 33:III.501.C.6] Two.", head) + \
                page(3, "3 [LAC 33:III.501.C.6] Three.")
            self.assertEqual([(c.num, c.text) for c in U.conditions(text)], [(1, "One."), (2, "Two."), (3, "Three.")])
            self.assertEqual(U.narrative("=== PAGE 1 ===\nnone here", text), [])

    def test_other_pages_are_not_read_as_conditions(self):
        body = "1 [LAC 33:III.501.C.6] Cited in the briefing sheet."
        text = page(1, body, "AIR PERMIT BRIEFING SHEET\n") + page(2, body) + page(3, body, "BASIS FOR DECISION\n")
        self.assertEqual([c.page for c in U.conditions(text)], [2])

    def test_a_wrapped_roman_subpart_is_not_a_condition(self):
        text = page(1, "CRG 0003 G\n36 [40 CFR 60.4211(a)(1)] Operate the engine. Subpart\nIIII. [40 CFR 60.4211(a)(1)]\n"
                       "37 [40 CFR 60.4211(a)(2)] Change only those settings. Subpart\nII. [40 CFR 60.4211(a)(2)]\n"
                       "38 [40 CFR 60.4211(a)(3)] Meet the requirements.\nSt [LAC 33:III.1101.B] Opacity <= 20 percent.")
        self.assertEqual([c.num for c in U.conditions(text)], [36, 37, 38, 51])

    def test_misread_facility_unit(self):
        text = page(1, "UNE 0001 Facility\n1 [LAC 33:III.501.C.6] One.")
        self.assertEqual(U.conditions(text)[0].unit, "UNF 0001")

    def test_missing_number_is_reported(self):
        text = page(1, "EQT 0001 Tank\n1 [LAC 33:III.501.C.6] One.\n3 [LAC 33:III.501.C.6] Three.")
        self.assertEqual(U.gaps(U.conditions(text)), [2])

    def test_numbers_recover_after_a_long_unread_stretch(self):
        nums = [1, 2, 3, 20, 21, 22, 23]
        text = page(1, "EQT 0001 Tank\n" + "\n".join("%d [LAC 33:III.501.C.6] Item." % n for n in nums))
        self.assertEqual([c.num for c in U.conditions(text)], nums)

    def test_one_misread_number_does_not_shift_the_rest(self):
        text = page(1, "EQT 0001 Tank\n" + "\n".join("%s [LAC 33:III.501.C.6] Item." % n for n in ("7", "8", "99", "10", "11")))
        self.assertEqual([c.num for c in U.conditions(text)], [7, 8, 9, 10, 11])

    def test_number_citation_and_text_on_separate_lines(self):
        text = page(1, "EQT 0001 Tank\n39\n[LAC 33:III.501.C.6]\nTest the tank.\n[40 CFR 60.104(a)(1)]\n40\nFuel gas limit. Subpart J.\n"
                       "[40 CFR 60.104(a)(1)]\n[LAC 33:III.2202]\nComply in the ozone season.\n42 [LAC 33:III.905]\nKeep it running.")
        self.assertEqual([(c.num, c.cite, c.text.strip()) for c in U.conditions(text)], [
            (39, "LAC 33:III.501.C.6", "Test the tank."),
            (40, "40 CFR 60.104(a)(1)", "Fuel gas limit. Subpart J. [40 CFR 60.104(a)(1)]"),
            (41, "LAC 33:III.2202", "Comply in the ozone season."), (42, "LAC 33:III.905", "Keep it running.")])

    def test_a_page_that_lost_every_number_and_a_wrapped_citation(self):
        text = page(1, "EQT 0001 T\n" + "".join("%d\n[LAC\n33:III.501.C.%d]\nItem.\n" % (n, n) for n in range(1, 7))) + \
            page(2, "[LAC 33:III.905]\nKeep it running.\n[LAC 33:III.919]\nReport emissions.")
        self.assertEqual([(c.num, c.cite) for c in U.conditions(text)][4:],
                         [(5, "LAC 33:III.501.C.5"), (6, "LAC 33:III.501.C.6"), (7, "LAC 33:III.905"), (8, "LAC 33:III.919")])

    def test_a_wrapped_citation_is_not_a_condition(self):
        text = page(1, "EQT 0001 Tank\n1 [40 CFR 60.18] Meet the flare rule.\n[LAC 33:III.501.C.6]\n2 [LAC 33:III.905] Keep it running.")
        self.assertEqual([c.num for c in U.conditions(text)], [1, 2])

    def test_low_count_warns(self):
        good = page(1, "EQT 0001 T\n" + "\n".join("%d [LAC 33:III.501.C.6] Item." % n for n in range(1, 20)))
        self.assertEqual(U.low_count(good, U.conditions(good)), "")
        sparse = page(1, "EQT 0001 T\n1 [LAC 33:III.501.C.6] Item.\n30 [LAC 33:III.501.C.6] Item.")
        self.assertIn("28 of 30", U.low_count(sparse, U.conditions(sparse)))
        empty = "".join(page(n, "Text with no numbers.") for n in range(1, 5))
        self.assertIn("4 of 4", U.low_count(empty, U.conditions(empty)))
        scrambled = "=== PAGE 1 ===\n" + "Some text of a condition here.\n" * 40 + "SPECIFIC REQUIREMENTS\n"
        self.assertIn("scrambled", U.low_count(scrambled, U.conditions(scrambled)))
        self.assertEqual(U.low_count("=== PAGE 1 ===\nNothing numbered.\n", []), "")

    def test_image_only_input_stops(self):
        with self.assertRaises(U.NoText):
            U.pages("=== PAGE 1 ===\n\f\n=== PAGE 2 ===\n")


class Diff(unittest.TestCase):
    def added(self):
        return {c.new.num for c in U.diff(U.conditions(DRAFT), U.conditions(FINAL)) if c.kind == "added"}

    def test_real_additions_found_and_renumbered_ones_ignored(self):
        got = self.added()
        self.assertLessEqual({103, 104, 105, 115, 116, 117, 118, 119, 127, 128, 129}, got)
        self.assertFalse(got & {96, 97, 98, 99, 100, 101, 102, 122, 123, 124, 125, 126})

    def test_same_citation_matches_one_to_one(self):
        a = page(1, "EQT 0001 T\n1 [LAC 33:III.501.C.6] Monitor the flow rate daily.")
        b = page(1, "EQT 0001 T\n1 [LAC 33:III.501.C.6] Monitor the flow rate daily.\n"
                    "2 [LAC 33:III.501.C.6] Monitor the flow rate daily.")
        self.assertEqual([c.kind for c in U.diff(U.conditions(a), U.conditions(b))], ["added"])

    def test_changed_limit_is_reworded_not_unchanged(self):
        a = page(1, "EQT 0001 T\n1 [LAC 33:III.501.C.6] Total VOC emissions shall not exceed 12.5 tons per year.")
        b = a.replace("12.5", "10.5")
        self.assertEqual([c.kind for c in U.diff(U.conditions(a), U.conditions(b))], ["reworded"])

    def test_rule_swap_folds_to_one_line(self):
        a = page(1, "EQT 0001 T\n" + "\n".join("%d [40 CFR 60.112b(a)(%d)] Old seal rule %d." % (i, i, i) for i in range(1, 6)))
        b = page(1, "EQT 0001 T\n" + "\n".join("%d [40 CFR 60.112c(b)(%d)] New guidepole text %d." % (i, i, i) for i in range(1, 6)))
        _, folded = U.fold(U.diff(U.conditions(a), U.conditions(b)))
        self.assertEqual({f[0]: f[1:] for f in folded}, {"40 CFR 60.11xb": (0, 5), "40 CFR 60.11xc": (5, 0)})


class Promises(unittest.TestCase):
    def test_promises_and_their_comments(self):
        got = [(p.comment, p.page) for p in U.promises(RESPONSE)]
        self.assertEqual([c for c, _ in got], ["4", "7", "7", "9", "9"])
        self.assertEqual(got[-1], ("9", 24))

    def test_a_commenters_own_words_are_not_a_promise(self):
        text = "=== PAGE 1 ===\nComment No. 1\nLDEQ will add a limit if it follows the law.\n" \
               "LDEQ Response to Comment No. 1\nNo further monitoring is required.\n"
        self.assertEqual(U.promises(text), [])

    def test_past_tense_needs_a_draft_check(self):
        text = "=== PAGE 1 ===\nLDEQ RESPONSE TO ISSUE #1:\nThe permit has been modified to include monthly Ammonia monitoring.\n"
        p = U.promises(text)[0]
        self.assertEqual((p.comment, p.check_draft), ("1", True))

    def test_a_refusal_is_not_a_promise(self):
        text = "=== PAGE 1 ===\nLDEQ RESPONSE TO ISSUE #7:\nPFAS monitoring is not warranted, and no such requirement has been added " \
               "to the final permit. No specific limits have been included in the permit at this time.\n"
        self.assertEqual(U.promises(text), [])

    def test_descriptions_are_not_promises(self):
        text = "=== PAGE 1 ===\nLDEQ has addressed the motion separately. Factors are used for larger units for which the permit " \
               "will require continuous monitoring.\n"
        self.assertEqual(U.promises(text), [])

    def test_promise_after_a_quotation_with_a_footnote_mark(self):
        text = "=== PAGE 1 ===\nFlares are assumed to achieve 98 percent.\u201d\u201d\n* * *\nless than 2 percent of the gas stream.\u201d\u00ae\n" \
               "LDEQ has amended the permit to require the flares to meet 40 CFR 60.18.\n"
        self.assertEqual([p.sentence for p in U.promises(text)], ["LDEQ has amended the permit to require the flares to meet 40 CFR 60.18."])

    def test_a_wrapped_cross_reference_does_not_end_a_response(self):
        text = "=== PAGE 1 ===\nComment No. 15\nToo much ammonia.\nLDEQ Response to Comment No. 15\nSee\n" \
               "LDEQ Response to Comment No. 39.\nModeling is addressed in LDEQ Response to\nComment No. 22.\n" \
               "LDEQ will add a daily leak check.\nComment No. 16.\nLDEQ will add a limit if asked.\n"
        self.assertEqual([(p.comment, p.sentence) for p in U.promises(text)], [("15", "LDEQ will add a daily leak check.")])

    def test_other_ways_ldeq_announces_a_change(self):
        for said in ("Proposed Specific Requirement 52 has been amended to require daily checks.",
                     "Permit No. 0180-00231-00 has been amended to reflect that seven cooling towers will be built.",
                     "The phrase \u201csweet natural gas\u201d has been removed from Specific Requirement 28 of proposed Permit No. 0180-00231-00.",
                     "LDEQ agrees that the permit should include a condition requiring Air Products to record downtime.",
                     "LDEQ agrees that CO CEMS are appropriate for these units and has amended Permit No. 0180-00231-00 accordingly.",
                     "Specific Requirement 14 will be revised accordingly.",
                     "Permit No. 2560-00007-V17 will be amended accordingly.",
                     "These emissions will be added to the permit."):
            text = "=== PAGE 1 ===\nComment No. 1\nToo much.\nLDEQ Response to Comment No. 1\n%s\n" % said
            self.assertEqual([p.sentence for p in U.promises(text)], [said])

    def test_a_change_announced_in_a_footnote_under_the_next_comment(self):
        text = "=== PAGE 1 ===\nComment No. 17\nMeter the fuel.\nLDEQ Response to Comment No. 17\nFlow is metered.\nComment No. 18\n" \
               "LDEQ will add a limit if it follows the law.\nThe flare is\n\u00b02 See proposed Specific Requirements 27 & 28.\n" \
               "\u00b03 LDEQ has amended the permit to clarify that fuel usage shall be monitored year-round.\n28\n"
        self.assertEqual([(p.comment, p.sentence) for p in U.promises(text)], [
            ("17 or 18, footnote", "LDEQ has amended the permit to clarify that fuel usage shall be monitored year-round.")])

    def test_letter_without_comment_numbers(self):
        text = "=== PAGE 1 ===\nLDEQ\nhas amended Permit No. 3171-V1 to reflect that construction has not commenced.\n"
        self.assertEqual([p.comment for p in U.promises(text)], [""])


class Inventory(unittest.TestCase):
    A = "=== PAGE 3 ===\nINVENTORIES\nAI ID: 1 - X\nEQT 0040 Boiler A\nEQT 0041 Boiler B\nEQT 0042 Shed\n"

    def test_added_and_removed_units(self):
        b = self.A.replace("EQT 0042 Shed", "EQT 0043 Waste Water Treatment")
        self.assertEqual(U.inventory_diff(self.A, b), ([("EQT 0043", 3, "Waste Water Treatment")], [("EQT 0042", 3, "Shed")]))

    def test_no_inventory_page_gives_nothing(self):
        self.assertIsNone(U.inventory_diff("=== PAGE 1 ===\nEQT 0001 Tank\n", self.A))


class Link(unittest.TestCase):
    def test_hand_labels(self):
        """Labels were written from the page images before this code existed."""
        rows, unmet = U.propose(U.diff(U.conditions(DRAFT), U.conditions(FINAL)), U.promises(RESPONSE))
        got = {}
        for r in rows:
            if r.promise and r.change.new:
                got.setdefault(r.promise.comment, set()).add(r.change.new.num)
        self.assertEqual(got, {"4": {115, 116, 118, 119}, "7": {104, 117, 127, 128, 129}, "9": {103, 105}})
        self.assertEqual(unmet, [])

    def test_a_shared_federal_citation_links_a_short_condition(self):
        p = U.promises("=== PAGE 1 ===\nLDEQ has amended Permit No. 2520-00187-00 to require the flares to meet the requirements of 40 CFR 60.18.\n")
        a = page(1, "CRG 0002 Group - Flares\n1 [LAC 33:III.501.C.6] Presence of a flame monitored continuously.")
        b = page(1, "CRG 0002 Group - Flares\n1 [LAC 33:III.501.C.6] Presence of a flame monitored continuously.\n"
                    "2 [LAC 33:III.501.C.6] The flares shall comply with the requirements of 40 CFR 60.18.\n"
                    "CRG 0006 Group - Cooling Towers\n3 [LAC 33:III.501.C.6] Equip the cooling towers with drift eliminators.")
        rows, _ = U.propose(U.diff(U.conditions(a), U.conditions(b)), p)
        self.assertEqual({r.change.new.num: bool(r.promise) for r in rows}, {2: True, 3: False})

    def test_a_promise_about_a_unit_reaches_its_group(self):
        p = U.promises("=== PAGE 1 ===\nThe Process Flare (EQT 0005) controls gas.\nLDEQ has amended the permit to require the flares to meet 40 CFR 60.18.\n")
        a = page(1, "CRG 0002 Group - Flares\nGroup Members: EQT 1 EQT 2\nEQT 0005 EQT 0006\n1 [LAC 33:III.501.C.6] Presence of a flame monitored.")
        b = a.rstrip() + "\n2 [LAC 33:III.501.C.6] The flares shall comply with the requirements of 40 CFR 60.18.\n"
        for final in (b, b.replace("EQT 0005 EQT 0006", "EQT 5 EQT 6")):
            rows, _ = U.propose(U.diff(U.conditions(a), U.conditions(final)), p)
            self.assertEqual([(r.change.unit, bool(r.promise)) for r in rows], [("CRG 0002", True)])
        other = b.replace("EQT 0005 EQT 0006", "EQT 0007")
        self.assertFalse(any(r.promise for r in U.propose(U.diff(U.conditions(a), U.conditions(other)), p)[0]))

    def test_a_cited_federal_section_decides_the_link(self):
        p = U.promises("=== PAGE 1 ===\nLDEQ will add the provisions of 40 CFR 63.642(n) of Subpart CC and 40 CFR 63.7500(a)(3) of Subpart DDDDD to the permit.\n")
        a = page(1, "EQT 0001 F\n1 [LAC 33:III.501.C.6] Presence of a flame monitored continuously.")
        b = a.rstrip() + "\n2 [40 CFR 63.642(n)] Operate the source to minimize emissions at all times.\n" \
            "3 [40 CFR 63.7560(b)] Keep the records the provisions of Subpart DDDDD call for.\n"
        rows, _ = U.propose(U.diff(U.conditions(a), U.conditions(b)), p)
        self.assertEqual({r.change.new.num: bool(r.promise) for r in rows}, {2: True, 3: False})

    def test_a_vague_promise_does_not_link_on_one_word(self):
        p = U.promises("=== PAGE 1 ===\nThe final permit will be amended to include these provisions.\n")
        a = page(1, "EQT 0001 F\n1 [LAC 33:III.501.C.6] Presence of a flame monitored continuously.")
        b = a.rstrip() + "\n2 [LAC 33:III.905] Comply with the final provisions of the rule.\n"
        rows, unmet = U.propose(U.diff(U.conditions(a), U.conditions(b)), p)
        self.assertEqual(([r.promise for r in rows], len(unmet)), ([None], 1))

    def test_promise_with_no_change_is_unmet(self):
        _, unmet = U.propose([], U.promises(RESPONSE))
        self.assertEqual({p.comment for p in unmet}, {"4", "7", "9"})

    def test_letter_links_to_new_text_not_to_an_unrelated_condition(self):
        p = U.promises("=== PAGE 1 ===\nLDEQ has amended Permit No. 3171-V1 to reflect that construction has not commenced.\n")
        a = page(1, "FUG 0001 F\n1 [LAC 33:III.5107.B.2] Submit notification to reflect any unauthorized discharge.")
        rows, unmet = U.propose(U.diff(U.conditions(a), U.conditions(a.replace("FUG 0001", "UNF 0011"))), p)
        self.assertEqual(([r.promise for r in rows], unmet), ([None], p))
        new = [(3, "The plant makes acid."), (3, "Construction of the Hydrogen Cyanide Plant has not commenced.")]
        self.assertEqual(U.text_match(p[0], new), new[1])

    def test_a_promise_does_not_match_itself(self):
        p = U.promises("=== PAGE 1 ===\nLDEQ has amended the permit to reflect that construction has not commenced.\n")[0]
        self.assertIsNone(U.text_match(p, [(1, p.sentence)]))

    def test_draft_hint_needs_most_of_the_terms(self):
        p = U.promises("=== PAGE 1 ===\nLDEQ has amended Permit No. 3171-V1 to reflect that construction has not commenced.\n")[0]
        self.assertEqual(U.draft_note(p, "=== PAGE 1 ===\nThe permit was amended to reflect the name change.\n"), "")
        p = U.promises("=== PAGE 1 ===\nThe permit has been modified to include monthly Ammonia and Nitrogen monitoring.\n")[0]
        self.assertIn("CHECK DRAFT p. 7", U.draft_note(p, "=== PAGE 7 ===\nMonthly Ammonia and Nitrogen monitoring.\n"))

    def test_narrative_change(self):
        a = "=== PAGE 1 ===\nThis is the operating permit for the plant. It was issued in 2020.\n"
        b = "=== PAGE 1 ===\nThis is the operating permit for the plant. Construction of the plant has not\ncommenced. It was issued in 2020.\n"
        self.assertEqual([s for _, s in U.narrative(a, b)], ["Construction of the plant has not commenced."])

    def test_responses_bound_into_the_final_are_not_new_permit_text(self):
        b = "=== PAGE 1 ===\nConstruction of the plant has not commenced.\n=== PAGE 2 ===\nComment No. 1\nThe plant will pollute our water.\n" \
            "=== PAGE 3 ===\nLDEQ Response to Comment No. 1\nThe permit protects the water of the state.\n"
        self.assertEqual(U.narrative("=== PAGE 1 ===\nNothing here.\n", b), [(1, "Construction of the plant has not commenced.")])

    def test_already_in_draft(self):
        draft = "=== PAGE 7 ===\nAmmonia and Total Nitrogen monthly monitoring reporting is included at Outfalls 001 and 002.\n"
        p = U.promises("=== PAGE 1 ===\nThe permit has been modified to include monthly Ammonia and Total Nitrogen monitoring at Outfalls 001 and 002.\n")[0]
        self.assertEqual(U.in_draft(p, draft)[0], 7)


if __name__ == "__main__":
    unittest.main()
