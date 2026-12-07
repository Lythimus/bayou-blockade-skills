"""Offline tests for lac.py: Part scoping, field-code removal, subsection paths, citation parsing. No network.

Run: python3 -B -m unittest discover -s skills/lac33-search/tests
"""
import importlib.util
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve()
spec = importlib.util.spec_from_file_location("lac", HERE.parents[1] / "lac.py")
lac = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lac)


def para(style, text, field=None):
    run = '<w:r><w:t xml:space="preserve">%s</w:t></w:r>' % text
    if field:
        run += '<w:r><w:instrText xml:space="preserve"> %s </w:instrText></w:r>' % field
    ppr = '<w:pPr><w:pStyle w:val="%s"/></w:pPr>' % style if style else ""
    return "<w:p>%s%s</w:p>" % (ppr, run)


# Mirrors 43v01-06: a TOC, Part I with §723 (CUP rules), then Part V with its own §723 (wind leases).
BODY = "".join([
    para("TOC3", "§723.Rules and Procedures for Coastal Use Permits", "PAGEREF _Toc1 \\h"),
    para("Title1", "Title 43"),
    para("Part", "Part I. Office of the Secretary"),
    para("Chapter", "Chapter 7.Coastal Management"),
    para("Section", "§723.Rules and Procedures for Coastal Use Permits", 'XE "Rules and Procedures"'),
    para("A", "C.Permit Application, Issuance, and Denial"),
    para("1", "6.Public Hearings on Permit Applications"),
    para("a0", "a.A public hearing may be held."),
    para("a0", "b.Any person may request in writing within the comment period."),
    para("A", "H.Beneficial Use of Dredged Material"),
    para("1", "1.Requirement for Beneficial Use"),
    para("a0", "a.i.An application involving 25,000 cubic yards or more shall include a BUDM plan."),
    para("i0", "ii.Beneficial use is required only when the primary purpose is navigation."),
    para("a0", "b.The proposed BUDM plan shall set forth a plan."),
    para("i0", "i.implementing a project;"),
    para("a1", "(a).creation of long term management strategy disposal areas;"),
    para("AuthorityNote", "AUTHORITY NOTE:Promulgated in accordance with R.S. 49:214.21-41."),
    para("Title1", "Title 43"),
    para("Part", "Part V. Office of Mineral Resources"),
    para("Chapter", "Chapter 7.Leasing State Lands and Water Bottoms"),
    para("Section", "§723.Issuance and Execution of State Wind Lease Contract"),
    para("A", "A.The Office of Mineral Resources collects the bonus."),
])


def docx(tmp):
    path = Path(tmp) / "t.docx"
    xml = '<w:document xmlns:w="w"><w:body>%s</w:body></w:document>' % BODY
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", xml)
    return str(path)


class Structure(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.idx = lac.sections(lac.paragraphs(docx(cls.tmp.name)))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_same_number_in_two_parts_kept_apart(self):
        self.assertIn("Coastal Use Permits", self.idx[("I", "723")][0][1])
        self.assertIn("Wind Lease", self.idx[("V", "723")][0][1])

    def test_toc_and_field_codes_dropped(self):
        heading = self.idx[("I", "723")][0][1]
        self.assertNotIn("XE", heading)
        self.assertNotIn("PAGEREF", heading)

    def paths(self):
        return {p: t for p, _, t in lac.with_paths(self.idx[("I", "723")])}

    def test_plain_paths(self):
        p = self.paths()
        self.assertTrue(p["C.6.b"].startswith("b.Any person"))

    def test_compound_label_opens_next_level(self):
        p = self.paths()
        self.assertIn("25,000 cubic yards", p["H.1.a.i"])
        self.assertIn("navigation", p["H.1.a.ii"])

    def test_parenthesized_level_nests_below_roman(self):
        p = self.paths()
        self.assertIn("H.1.b.i.(a)", p)

    def test_authority_note_has_no_path(self):
        rows = lac.with_paths(self.idx[("I", "723")])
        self.assertEqual(rows[-1][0], "")


class Cites(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(lac.parse_cite("LAC 43:I.723.C.6"), (43, "I", "723", ["C", "6"]))
        self.assertEqual(lac.parse_cite("33:III.501"), (33, "III", "501", []))
        self.assertEqual(lac.parse_cite("43:I.723.C.3.b.ii.(a)")[3], ["C", "3", "b", "ii", "(a)"])
        self.assertEqual(lac.parse_cite("43:I"), (43, "I", None, []))


if __name__ == "__main__":
    unittest.main()
