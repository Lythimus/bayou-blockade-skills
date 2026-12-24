"""Offline tests for the claude.ai classifier and packager. Each builds a small plugin in a temp git repo."""
import csv
import io
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import classify  # noqa: E402
import package  # noqa: E402

SKILL = """---
name: %s
description: "%s"
allowed-tools: Bash
metadata:
  freshness-cadence: "annual"
---

# Title

Prose that mentions pdftotext, FIRMS_MAP_KEY and https://prose.agency.test only in passing.

```bash
%s
```
"""


def row(skill, **kw):
    r = dict.fromkeys(classify.COLUMNS, "")
    r.update(skill=skill, tier="1", action="ship", set="core")
    r.update(kw)
    return r


class Plugin(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "plug"
        self.rows = []
        self.write(".claude-plugin/plugin.json", json.dumps({"name": "plug", "version": "1.2.0", "description": "long"}))
        self.write("LICENSE", "license text")
        self.write("references/shared.md", "shared")
        self.git("init", "-q")
        self.add_row("_plugin", tier="", action="", set="", short_description="A small plugin.")

    def git(self, *a):
        subprocess.run(["git", "-C", str(self.root), "-c", "user.name=t", "-c", "user.email=t@example.com", *a],
                       check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def write(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)

    def add_row(self, skill, **kw):
        self.rows.append(row(skill, **kw))

    def skill(self, name, code="true", desc="Does a thing.", **kw):
        self.write("skills/%s/SKILL.md" % name, SKILL % (name, desc, code))
        self.add_row(name, **kw)

    def save_rows(self):
        buf = io.StringIO()
        w = csv.DictWriter(buf, classify.COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(self.rows)
        self.write("surfaces.csv", buf.getvalue())

    def commit(self):
        self.save_rows()
        self.git("add", "-A")
        self.git("commit", "-qm", "x", "--allow-empty")

    def build(self, **kw):
        self.commit()
        data = package.build(self.root, secrets={}, **kw)
        return zipfile.ZipFile(io.BytesIO(data))


class Scan(Plugin):
    def test_reads_code_not_prose(self):
        self.skill("a", "curl https://data.agency.test/x | pdftotext - -")
        self.write("skills/a/run.py", 'import os, requests\nK = os.environ["MY_API_KEY"]\n')
        s = classify.scan(self.root, "a")
        self.assertEqual(s["hosts"], ["data.agency.test"])
        self.assertEqual(s["programs"], ["pdftotext", "py:requests"])
        self.assertEqual(s["keys"], ["MY_API_KEY"])

    def test_template_key_in_a_code_block(self):
        self.skill("a", "KEY=$(rg '^FIRMS_MAP_KEY:' creds)")
        self.assertEqual(classify.scan(self.root, "a")["keys"], ["FIRMS_MAP_KEY"])

    def test_key_named_in_backticks(self):
        self.skill("a", desc="x")
        self.write("skills/a/notes.md", "Read the credentials file for `DOL_API_KEY`.\n")
        self.assertEqual(classify.scan(self.root, "a")["keys"], ["DOL_API_KEY"])

    def test_key_in_a_comment_does_not_count(self):
        self.skill("a")
        self.write("skills/a/run.sh", "# same idiom as RAPIDAPI_KEY elsewhere\ntrue\n")
        self.assertEqual(classify.scan(self.root, "a")["keys"], [])

    def test_tests_folder_is_ignored(self):
        self.skill("a")
        self.write("skills/a/tests/test_a.py", 'import numpy\nU = "https://fake.agency.test"\n')
        s = classify.scan(self.root, "a")
        self.assertEqual((s["hosts"], s["programs"]), ([], []))

    def test_local_module_is_not_a_dependency(self):
        self.skill("a")
        self.write("skills/a/helper.py", "X = 1\n")
        self.write("skills/a/run.py", "import helper, json\n")
        self.assertEqual(classify.scan(self.root, "a")["programs"], [])

    def test_finds_other_skills_it_uses(self):
        self.skill("other")
        self.skill("third")
        self.skill("a", "python3 ${CLAUDE_PLUGIN_ROOT}/skills/other/run.py")
        self.write("skills/a/run.py", 'P = ROOT / "third"\n')
        self.assertEqual(classify.scan(self.root, "a")["needs"], ["other", "third"])


class Lint(Plugin):
    def lint(self):
        self.save_rows()
        return "\n".join(classify.lint(self.root))

    def test_clean(self):
        self.skill("a")
        self.assertEqual(self.lint(), "")

    def test_skill_without_row(self):
        self.skill("a")
        self.rows.pop()
        self.assertIn("a: no row", self.lint())

    def test_row_without_skill(self):
        self.add_row("ghost")
        self.assertIn("ghost: row but no skill", self.lint())

    def test_unlisted_key(self):
        self.skill("a", "curl -H \"k: $FIRMS_MAP_KEY\" https://x.agency.test")
        self.assertIn("a: uses FIRMS_MAP_KEY", self.lint())

    def test_overlay_must_match_file(self):
        self.skill("a", action="ship+overlay")
        self.assertIn("a: action ship+overlay but no claude-ai.md", self.lint())
        self.write("skills/a/claude-ai.md", "x")
        self.assertEqual(self.lint(), "")
        self.rows[-1]["action"] = "ship"
        self.assertIn("a: has claude-ai.md", self.lint())

    def test_handoff_needs_instructions(self):
        self.skill("a", action="handoff")
        self.assertIn("a: handoff needs", self.lint())

    def test_long_description_needs_a_short_one(self):
        self.skill("a", desc="d" * 1025)
        self.assertIn("a: description is 1025", self.lint())
        self.rows[-1]["short_description"] = "Short."
        self.assertEqual(self.lint(), "")

    def test_tag_in_description_is_refused(self):
        # claude.ai refused document-ocr for "<stem>.azure.txt" in its description.
        self.skill("a", desc="Writes <stem>.azure.txt.")
        self.assertIn("a: description contains <stem>", self.lint())
        self.rows[-1]["short_description"] = "Writes STEM.azure.txt; a < b is fine."
        self.assertEqual(self.lint(), "")

    def test_plugin_description_limit(self):
        self.skill("a")
        self.rows[0]["short_description"] = "p" * 501
        self.assertIn("_plugin: short_description is 501 characters, over 500", self.lint())

    def test_update_keeps_hand_written_columns(self):
        self.skill("a", "curl https://new.agency.test", short_description="Mine", tier="2")
        self.skill("b")
        self.rows.pop()
        self.save_rows()
        classify.update(self.root)
        rows = classify.read_rows(self.root)
        self.assertEqual((rows["a"]["short_description"], rows["a"]["tier"], rows["a"]["hosts"]),
                         ("Mine", "2", "new.agency.test"))
        self.assertEqual(rows["b"]["action"], "")


class Build(Plugin):
    def test_only_the_chosen_set_and_only_committed_files(self):
        self.skill("a")
        self.skill("b", set="")
        self.write("skills/a/tests/test_a.py", "x = 1")
        self.commit()
        self.write("skills/a/stray.txt", "untracked")
        names = zipfile.ZipFile(io.BytesIO(package.build(self.root, secrets={}))).namelist()
        self.assertIn("skills/a/SKILL.md", names)
        self.assertIn("references/shared.md", names)
        for absent in ("skills/b/SKILL.md", "skills/a/stray.txt", "skills/a/tests/test_a.py", "surfaces.csv"):
            self.assertNotIn(absent, names)

    def test_short_description_note_and_overlay(self):
        self.skill("a", short_description='Says "hi": short.', action="ship+overlay")
        self.write("skills/a/claude-ai.md", "Use the upload page.")
        text = self.build().read("skills/a/SKILL.md").decode()
        fm = classify.frontmatter(text)
        self.assertEqual(json.loads(fm["description"]), 'Says "hi": short.')
        self.assertIn("freshness-cadence", text)
        self.assertLess(text.index("Use the upload page."), text.index("# Title"))
        self.assertIn("not been compared", text)

    def test_tested_skill_says_so(self):
        self.skill("a", tested="2026-12-20 match")
        self.assertNotIn("not been compared", self.build().read("skills/a/SKILL.md").decode())

    def test_handoff_stub_replaces_the_skill(self):
        self.skill("a", action="handoff", handoff="Ask the Mac to run a.")
        self.write("skills/a/run.py", "x = 1")
        z = self.build()
        self.assertIn("Ask the Mac to run a.", z.read("skills/a/SKILL.md").decode())
        self.assertNotIn("skills/a/run.py", z.namelist())

    def test_files_of_a_needed_skill_come_along_without_its_skill_md(self):
        self.skill("other", set="")
        self.write("skills/other/run.py", "x = 1")
        self.skill("a", "python3 ${CLAUDE_PLUGIN_ROOT}/skills/other/run.py")
        names = self.build().namelist()
        self.assertIn("skills/other/run.py", names)
        self.assertNotIn("skills/other/SKILL.md", names)

    def test_files_a_shared_reference_points_to_come_along(self):
        self.skill("a")
        self.skill("other", set="")
        self.write("skills/other/run.py", "x = 1")
        self.write("references/shared.md", "Run ${CLAUDE_PLUGIN_ROOT}/skills/other/run.py")
        self.assertIn("skills/other/run.py", self.build().namelist())

    def test_manifest(self):
        self.skill("a")
        m = json.loads(self.build().read(".claude-plugin/plugin.json"))
        self.assertEqual((m["name"], m["version"], m["description"]), ("plug", "1.2.0", "A small plugin."))

    def test_exclude_file_leaves_out_matching_files_and_says_so(self):
        self.skill("a")
        self.skill("b")
        self.write("skills/a/corpus/doc.md", "text")
        self.write("skills/a/corpus/images/p1.jpg", "jpg")
        self.write("skills/a/corpus/images/sub/p2.jpg", "jpg")
        self.write(".claude-ai-exclude", "# page images\nskills/*/corpus/images/*\n")
        z = self.build()
        names = z.namelist()
        self.assertIn("skills/a/corpus/doc.md", names)
        for absent in ("skills/a/corpus/images/p1.jpg", "skills/a/corpus/images/sub/p2.jpg", ".claude-ai-exclude"):
            self.assertNotIn(absent, names)
        self.assertIn("`corpus/images/`", z.read("skills/a/SKILL.md").decode())
        self.assertNotIn("leaves out", z.read("skills/b/SKILL.md").decode())

    def test_uncommitted_exclude_file_does_nothing(self):
        self.skill("a")
        self.write("skills/a/p1.jpg", "jpg")
        self.commit()
        self.write(".claude-ai-exclude", "*.jpg\n")
        names = zipfile.ZipFile(io.BytesIO(package.build(self.root, secrets={}))).namelist()
        self.assertIn("skills/a/p1.jpg", names)

    def test_same_input_gives_the_same_bytes(self):
        self.skill("a")
        self.commit()
        self.assertEqual(package.build(self.root, secrets={}), package.build(self.root, secrets={}))


class Refuse(Plugin):
    def refused(self, pattern, **kw):
        self.commit()
        with self.assertRaisesRegex(package.Refused, pattern):
            package.build(self.root, **dict({"secrets": {}}, **kw))

    def test_skill_without_a_row(self):
        self.skill("a")
        self.rows.pop()
        self.refused("a: no row")

    def test_private_folder_committed_by_mistake(self):
        self.skill("a")
        self.write("skills/a/.context/notes.md", "private")
        self.refused(r"\.context")

    def test_bin_directory(self):
        self.skill("a")
        self.write("bin/tool", "x")
        self.refused("bin/")

    def test_key_shaped_text(self):
        self.skill("a")
        self.write("skills/a/notes.md", "FIRMS_MAP_KEY: " + "0123456789abcdef" * 2 + "\n")
        self.refused("FIRMS_MAP_KEY")

    def test_made_up_key_in_a_test_is_allowed_but_a_real_one_is_not(self):
        self.skill("a")
        self.write("skills/a/tests/test_a.py", "FIRMS_MAP_KEY: " + "0123456789abcdef" * 2 + "\n")
        self.build()
        self.refused("real value", secrets={"FIRMS_MAP_KEY": "0123456789abcdef" * 2})

    def test_real_secret_value_is_named_but_not_printed(self):
        self.skill("a")
        self.write("skills/a/notes.md", "the value is correct-horse-battery\n")
        self.commit()
        with self.assertRaises(package.Refused) as e:
            package.build(self.root, secrets={"PACER_PASSWORD": "correct-horse-battery"})
        self.assertIn("PACER_PASSWORD", str(e.exception))
        self.assertNotIn("correct-horse", str(e.exception))

    def test_placeholder_is_allowed(self):
        self.skill("a")
        self.write("skills/a/notes.md", "FIRMS_MAP_KEY: <key>\nexport FIRMS_MAP_KEY=YOUR_KEY\n")
        self.build()

    def test_too_many_files(self):
        self.skill("a")
        self.refused("files", max_files=2)

    def test_excluding_a_skill_md_is_refused(self):
        self.skill("a")
        self.write(".claude-ai-exclude", "skills/a/*\n")
        self.refused("package needs it")

    def test_failing_public_check(self):
        self.skill("a")
        self.write("scripts/check-public.sh", "#!/bin/sh\necho private term found >&2\nexit 1\n")
        (self.root / "scripts/check-public.sh").chmod(0o755)
        self.refused("private term found")


if __name__ == "__main__":
    unittest.main()
