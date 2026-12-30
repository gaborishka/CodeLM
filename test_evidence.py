"""Quoting files, comparing versions and noticing that a recorded run went stale."""
from pathlib import Path
from unittest import TestCase, main
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace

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

    def test_a_merged_change_runs_in_a_copy_of_its_commit(self):
        git(self.root, "checkout", "-q", "-b", "change")
        self.file.write_text(self.file.read_text(encoding="utf8")+"NEW = 1\n", encoding="utf8")
        git(self.root, "commit", "-qam", "change")
        git(self.root, "checkout", "-q", "main")
        probe = self.root/"out/look.py"
        probe.write_text("print('@@codelm Price')\nprint('NEW' in open('shop.py').read())\n", encoding="utf8")
        def state():
            return [subprocess.run(["git", "-C", str(self.root), *ask], check=True, capture_output=True).stdout
                    for ask in (["status", "--porcelain", "--branch", "--untracked-files=no"], ["for-each-ref"], ["worktree", "list"])]
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.root)            # Without --commit the command runs where the author is.
        before = state()
        out, change = self.root/"out/merged.json", self.repo("main..change")
        here = evidence.capture(out, [sys.executable, str(probe)], repo=self.repo())
        self.assertEqual(here["states"]["Price"], "False")
        self.assertEqual(evidence.stale(here, ["shop.py"], change), ["shop.py"])
        self.assertIn(f"--commit {change.head[:7]}", evidence.rerun(here, ["shop.py"], change))
        for _ in range(2):            # The second run uses the same copy.
            there = evidence.capture(out, [sys.executable, str(probe)], repo=self.repo(), commit="change")
            self.assertEqual((there["states"]["Price"], there["commit"]), ("True", change.head))
            self.assertEqual(evidence.stale(there, ["shop.py"], change), [])
            self.assertNotIn(str(self.root), json.dumps(there))
        self.assertEqual(before, state())
        self.assertEqual(evidence.touched(there, change), [])
        for name in ("nothing", "--all"):
            with self.assertRaisesRegex(ValueError, "no branch or commit named"):
                evidence.capture(out, ["true"], repo=self.repo(), commit=name)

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
        self.assertIn("4 of 4 excerpts are unchanged. The captured values were not run again", listed())
        self.file.write_text("# one more line\n"+self.file.read_text().replace("prices[name]*count", "count*prices[name]"), encoding="utf8")
        text = listed()
        self.assertIn("shop.py:8-12: moved to 9–13", text)
        self.assertIn("shop.py:15-16: changed", text)

    def test_the_library_reads_the_branch_that_a_page_explains(self):
        git(self.root, "switch", "-qc", "feature")
        self.file.write_text(self.file.read_text().replace("int(count)", "max(0, int(count))"), encoding="utf8")
        git(self.root, "commit", "-qam", "Clamp")
        git(self.root, "switch", "-q", "main")
        story = dict(title="Clamp", compare="main..feature", evidence="Not run.", checks=[], scenes=[
            dict(title="Now", at="shop.py:11", beats=[dict(target="max(0, int(count))", say="Negative counts stop here.")])])
        page = self.root/"out/page.html"
        page.write_text(render.assemble(self.build(story, "main..feature"), narration.settings("system", "auto")), encoding="utf8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            render.library([str(page)], self.repo())
        self.assertIn("Still current", out.getvalue())

    def test_only_an_earlier_capture_is_replaced(self):
        probe = self.root/"out/probe.py"
        probe.write_text("print('@@codelm A\\nx')", encoding="utf8")
        before = self.file.read_bytes()
        for name in ("shop.py", "out/story.json"):
            with self.subTest(name), self.assertRaisesRegex(ValueError, "is not a capture"):
                evidence.capture(self.root/name, [sys.executable, str(probe)], repo=self.repo())
        self.assertEqual(self.file.read_bytes(), before)
        evidence.capture(self.root/"out/run.json", [sys.executable, str(probe)], repo=self.repo())
        with self.assertRaisesRegex(ValueError, "folder does not exist"):
            evidence.capture(self.root/"no/run.json", [sys.executable, str(probe)], repo=self.repo())

    def test_the_probe_is_found_among_the_arguments(self):
        probe, tool, settings = (self.root/"out"/name for name in ("try.py", "python3.13", "x.ini"))
        probe.write_text("print('@@codelm A\\nx')", encoding="utf8")
        settings.write_text("[a]", encoding="utf8")
        tool.write_text(f'#!/bin/sh\nshift\nexec "{sys.executable}" "$@"\n', encoding="utf8")
        tool.chmod(0o755)
        record = evidence.capture(self.root/"out/try.json", [str(tool), str(settings), str(probe)], repo=self.repo())
        self.assertEqual(record["probe"]["name"], "try.py")

    def test_only_readable_scripts_count_as_a_probe(self):
        program, notes, probe = (self.root/"out"/name for name in ("tool.out", "requirements.txt", "try.py"))
        program.write_bytes(b"\xcf\xfa\0\0")
        notes.write_text("x", encoding="utf8")
        probe.write_text("print('@@codelm A\\nx')", encoding="utf8")
        line = "print('@@codelm A\\nx')#" + "x"*400
        record = evidence.capture(self.root/"out/a.json", [sys.executable, "-c", line, str(program), str(notes), str(probe)], repo=self.repo())
        self.assertEqual(record["probe"]["name"], "try.py")
        self.assertNotIn("probe", evidence.capture(self.root/"out/b.json", [sys.executable, "-c", line, str(program)], repo=self.repo()))

    def test_a_process_left_behind_does_not_hold_the_capture(self):
        start = time.monotonic()
        self.capture("import subprocess\nsubprocess.Popen(['sleep', '4'])\nprint('@@codelm A\\nx')")
        self.assertLess(time.monotonic()-start, 3)

    def test_an_edit_during_the_run_makes_it_stale(self):
        with contextlib.redirect_stderr(io.StringIO()) as said:
            record = self.capture(f"print('@@codelm A\\nx')\nopen({str(self.file)!r}, 'a').write('# later')")
        self.assertIn("changed during the run", said.getvalue())
        self.assertEqual(evidence.stale(record, ["shop.py"], self.repo()), ["shop.py"])

    def test_changes_that_no_stage_quotes_are_mentioned(self):
        (self.root/"tax.py").write_text("RATE = 2\n", encoding="utf8")
        notes = []
        render.compile_story(self.story, self.root/"out", self.repo(), notes)
        self.assertIn("tax.py changed after the capture", notes[0])

    def test_files_that_the_probe_writes_are_not_mentioned(self):
        log = self.root/"orders.log"
        with contextlib.redirect_stderr(io.StringIO()):
            record = self.capture(f"print('@@codelm A\\nx')\nopen({str(log)!r}, 'a').write('one')")
        self.assertNotIn("orders.log", evidence.touched(record, self.repo()))
        log.write_text("two", encoding="utf8")
        self.assertIn("orders.log", evidence.touched(record, self.repo()))

    def test_a_file_that_the_probe_removes_is_not_mentioned(self):
        left = self.root/"left.txt"
        left.write_text("one", encoding="utf8")
        self.root.joinpath(".git/info/exclude").write_text("out/\n", encoding="utf8")
        with contextlib.redirect_stderr(io.StringIO()):
            record = self.capture(f"import os\nprint('@@codelm A\\nx')\nos.remove({str(left)!r})")
        self.assertEqual(record["after"], {})
        self.assertEqual(evidence.touched(record, self.repo()), [])

    def test_a_story_about_commits_ignores_untracked_files(self):
        (self.root/"todo.txt").write_text("x", encoding="utf8")
        record = self.capture("print('@@codelm A\\nx')")
        self.assertEqual(evidence.touched(record, self.repo("HEAD..HEAD")), [])

    def test_many_changed_files_are_compared_quickly(self):
        record = self.capture("print('@@codelm A\\nx')")
        (self.root/"many").mkdir()
        for n in range(300):
            (self.root/f"many/{n}.txt").write_text(str(n), encoding="utf8")
        start = time.monotonic()
        self.assertEqual(len(evidence.touched(record, self.repo())), 300)
        self.assertLess(time.monotonic()-start, 1.5)

    def test_ordinary_names_are_not_secrets(self):
        for name in ("sk-fix-duplicate-payment-retries", "css/sk-folding-cube-animation.css", "sk-fix-payments-2026-12-24-retry"):
            evidence.refuse_secrets("x", name)
        for key in ("sk-" + "aB3d"*12, "sk-proj-" + "aB3d"*12, "sk-ant-api03-" + "aB3d"*20, "sk-or-v1-" + "0a1f"*16):
            with self.assertRaisesRegex(ValueError, "looks like an API key"):
                evidence.refuse_secrets("x", key)

    def test_addresses_with_a_password(self):
        for text in ("postgres://app:hunter22@db.acme.io/x", "redis://:s3cretpass@cache:6379", "amqp://app:pa$$word1@mq/v"):
            with self.subTest(text), self.assertRaisesRegex(ValueError, "an address with a password"):
                evidence.refuse_secrets("x", text)
        for text in ("postgres://postgres:postgres@db/x", "https://host:8443@x", "redis://:$PASS@cache", "postgres://app:${DB_PASS}@db/x", "http://a:longpass@localhost/", "https://example.com/a:b"):
            with self.subTest(text):
                evidence.refuse_secrets("x", text)

    def test_links_need_the_commit_on_origin(self):
        self.file.write_text("x = 1\n", encoding="utf8")
        (self.root/"ln.py").symlink_to("shop.py")
        git(self.root, "add", ".")
        git(self.root, "commit", "-qm", "Links")
        head = evidence.git(self.root, "rev-parse", "HEAD").strip()
        for url in ("https://github.com/acme/shop.git", "git@github.com:acme/shop.git", "ssh://git@github.com:22/acme/shop", "https://user@github.com/acme/shop/"):
            with self.subTest(url):
                git(self.root, "remote", "add", "origin", url)
                self.assertIsNone(self.repo().link("shop.py:1"))
                git(self.root, "update-ref", "refs/remotes/fork/main", head)
                self.assertIsNone(self.repo().link("shop.py:1"))        # Someone else's copy is not this address.
                git(self.root, "update-ref", "refs/remotes/origin/main", head)
                self.assertEqual(self.repo().link("shop.py:1"), f"https://github.com/acme/shop/blob/{head}/shop.py#L1")
                self.assertEqual(self.repo().link("ln.py:1"), f"https://github.com/acme/shop/blob/{head}/shop.py#L1")
                git(self.root, "update-ref", "-d", "refs/remotes/fork/main")
                git(self.root, "remote", "remove", "origin")
        with self.assertRaisesRegex(ValueError, "no branch or commit named other$"):
            self.repo("other")
        git(self.root, "update-ref", "refs/remotes/origin/other", head)
        with self.assertRaisesRegex(ValueError, "Use origin/other"):
            self.repo("other")

    def test_private_folders_are_replaced_whole(self):
        def tidy(text, root):
            return evidence.tidy(text, SimpleNamespace(root=Path(root)))
        home = str(Path.home())
        self.assertEqual(tidy("GET /application src/app/main.py /app/x", "/app"), "GET /application src/app/main.py ./x")
        self.assertEqual(tidy("GET /users/7", "/"), "GET /users/7")
        self.assertEqual(tidy(f"file://{home}/a -I{home}/b {home}ka/c {home}", "/none"), f"file://~/a -I~/b {home}ka/c ~")

    def test_a_linked_file_is_compared_by_its_content(self):
        (self.root/"real").mkdir()
        (self.root/"real/lib.py").write_text("x = 1\n", encoding="utf8")
        (self.root/"lib.py").symlink_to("real/lib.py")
        git(self.root, "add", ".")
        git(self.root, "commit", "-qm", "Link")
        record = self.capture("print('@@codelm A\\nx')")
        self.assertEqual(evidence.stale(record, ["lib.py", "real/lib.py", "shop.py"], self.repo()), [])
        (self.root/"real/lib.py").write_text("x = 2\n", encoding="utf8")
        self.assertEqual(evidence.stale(record, ["lib.py", "shop.py"], self.repo()), ["lib.py"])

    def test_only_lines_of_files_are_quoted_from_a_commit(self):
        (self.root/"src").mkdir()
        (self.root/"src/x.py").write_bytes(b"one\rtwo\nthree = 3\n")
        (self.root/"ln.py").symlink_to("src/x.py")
        git(self.root, "add", ".")
        git(self.root, "commit", "-qm", "More")
        for at in ("src:1", "ln.py:1"):
            with self.subTest(at), self.assertRaisesRegex(ValueError, "is not a file in"):
                self.repo("main..HEAD").quote(at, 6)
        for compare in (None, "main..HEAD"):
            self.assertEqual(self.repo(compare).quote("src/x.py:2", 6)["code"], "three = 3")

    def test_unusual_names_keep_their_digests(self):
        names = ["a b.txt", '"q".txt', "два.txt", "new\nline.txt"]
        for name in names:
            (self.root/name).write_text(name, encoding="utf8")
        repo = self.repo()
        self.assertEqual(repo.dirty(), {name: repo.digest(name) for name in sorted(names)})

    def test_it_explains_that_git_is_needed(self):
        with tempfile.TemporaryDirectory() as folder, self.assertRaisesRegex(ValueError, "inside the Git repository"):
            evidence.Repo(folder)


if __name__ == "__main__":
    main()
