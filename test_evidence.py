"""Quoting files, comparing versions and noticing that a recorded run went stale."""
from pathlib import Path
from unittest import TestCase, main
import contextlib
import io
import json
import subprocess
import sys
import tempfile

import codelm
import evidence
import narration
import render
from test_flow import git, shop


class EvidenceTests(TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root, self.story = shop(temp.name)
        self.file = self.root/"shop.py"

    def repo(self, compare=None):
        return evidence.Repo(self.root, compare)

    def build(self, story=None, compare=None):
        return render.compile_story(story or self.story, self.root/"out", self.repo(compare))

    def capture(self, code):
        (self.root/"out/try.py").write_text(code, encoding="utf8")
        return evidence.capture(self.root/"out/try.json", [sys.executable, str(self.root/"out/try.py")], repo=self.repo())

    def test_lines_are_copied(self):
        found = self.repo().quote("shop.py:15-16", 6)
        self.assertEqual(found["code"], "\n".join(self.file.read_text().split("\n")[14:16]))
        self.assertEqual(found["source"], "shop.py · 15–16")

    def test_only_repository_files_can_be_quoted(self):
        (self.root/"link.py").symlink_to("/etc/hosts")
        for at, message in [(".env:1", "ignored by Git"), ("../x.py:1", "not in this repository"), ("/etc/hosts:1", "not in this repository"),
                            ("link.py:1", "not a file inside"), ("shop.py:0", "asks for 0-0"), ("shop.py:5-4", "asks for 5-4"),
                            ("shop.py:1-20", "Show up to 6"), ("shop.py:2", "is blank"), ("shop.py", "should look like"),
                            ("base:shop.py:1", "needs compare")]:
            with self.subTest(at), self.assertRaisesRegex(ValueError, message):
                self.repo().quote(at, 6)

    def test_a_change_story_reads_both_sides(self):
        git(self.root, "switch", "-qc", "feature")
        self.file.write_text(self.file.read_text().replace("int(count)", "max(0, int(count))"), encoding="utf8")
        (self.root/"new.py").write_text("x = 1\n", encoding="utf8")
        repo = self.repo("main")
        self.assertNotIn("max", repo.quote("base:shop.py:11", 6)["code"])
        self.assertIn("max", repo.quote("shop.py:11", 6)["code"])
        self.assertEqual(repo.changed(), ["new.py", "shop.py"])
        self.assertIn("+ local edits", repo.revision())
        story = dict(title="Clamp", compare="main", evidence="Not run.", checks=[], scenes=[
            dict(title="Now", at="shop.py:11", beats=[dict(target="max(0, int(count))", say="Negative counts stop here.")])])
        with self.assertRaisesRegex(ValueError, "Not shown: new.py"):
            self.build(story, "main")
        data = self.build(dict(story, omits="The new helper file."), "main")
        render.validate(data)
        self.assertEqual(data["scope"], dict(total=2, rest=["new.py"]))
        self.assertFalse(data["system"])
        git(self.root, "add", ".")
        git(self.root, "commit", "-qm", "Clamp")
        git(self.root, "switch", "-q", "main")
        self.assertIn("max", self.repo("main..feature").quote("shop.py:11", 6)["code"])
        with self.assertRaisesRegex(ValueError, "no branch or commit"):
            self.repo("nowhere")
        with self.assertRaisesRegex(ValueError, "no branch or commit"):
            self.repo("--output=x")

    def test_a_changed_file_makes_the_run_stale(self):
        self.build()
        (self.root/"notes.md").write_text("Unrelated", encoding="utf8")
        git(self.root, "add", ".")
        git(self.root, "commit", "-qm", "Notes")
        self.build()
        self.file.write_text(self.file.read_text()+"\n# later\n", encoding="utf8")
        with self.assertRaisesRegex(ValueError, "shop.py changed after the run was captured. Run again: "):
            self.build()

    def test_a_run_of_uncommitted_code_survives_the_commit(self):
        self.file.write_text(self.file.read_text()+"\n# later\n", encoding="utf8")
        evidence.capture(self.root/"out/run.json", [sys.executable, "-c", (self.root/"out/probe.py").read_text().replace('"."', repr(str(self.root)))],
                         repo=self.repo())
        self.build()
        git(self.root, "commit", "-qam", "Later")
        self.build()

    def test_capture_refuses_bad_runs(self):
        for code, message in [("raise SystemExit(3)", "exit code 3"), ("print('hi')", "printed no states"),
                              ("print('@@codelm A\\nx\\n@@codelm A\\ny')", "twice"), ("print('@@codelm A')", "is empty"),
                              ("print('@@codelm A\\nAK'+'IA'+'B'*16)", "looks like an AWS key")]:
            with self.subTest(code), self.assertRaisesRegex(ValueError, message):
                self.capture(code)
            self.assertFalse((self.root/"out/try.json").exists())

    def test_capture_cleans_colors_and_private_folders(self):
        record = self.capture("import os\nprint('noise\\n@@codelm A\\n\\x1b[31mred\\x1b[0m', os.path.expanduser('~/x'), os.getcwd())")
        self.assertEqual(record["states"]["A"].split()[:2], ["red", "~/x"])
        self.assertNotIn(str(Path.home()), json.dumps(record))

    def test_the_library_finds_moved_and_changed_lines(self):
        data = self.build()
        render.validate(data)
        page = self.root/"out/page.html"
        page.write_text(render.assemble(data, narration.settings("system", "auto")), encoding="utf8")

        def listed():
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                render.library([str(page)], self.repo())
            return out.getvalue()
        self.assertIn("Still current", listed())
        self.file.write_text("# one more line\n"+self.file.read_text().replace("prices[name]*count", "count*prices[name]"), encoding="utf8")
        text = listed()
        self.assertIn("shop.py:8-12: moved to 9–13", text)
        self.assertIn("shop.py:15-16: changed", text)

    def test_it_explains_that_git_is_needed(self):
        with tempfile.TemporaryDirectory() as folder, self.assertRaisesRegex(ValueError, "inside the Git repository"):
            evidence.Repo(folder)


if __name__ == "__main__":
    main()
