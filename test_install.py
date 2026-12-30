"""The skill works from every place it can be installed to."""
from pathlib import Path
from unittest import TestCase, main
import json
import re
import subprocess
import sys
import tempfile
import zipfile

import codelm
import pack
from test_flow import shop

ROOT = Path(__file__).resolve().parent
SKILL = ROOT/"skills/explain"


class InstallTests(TestCase):
    def test_adapters_point_at_one_skill(self):
        for link in (".claude/skills/explain", ".agents/skills/explain"):
            self.assertTrue((ROOT/link).is_symlink())
            self.assertEqual((ROOT/link).resolve(), SKILL)

    def test_manifests_agree(self):
        read = lambda name: json.loads((ROOT/name).read_text(encoding="utf8"))
        self.assertEqual(read("plugin.json")["version"], read(".claude-plugin/plugin.json")["version"])
        names = {read(n)["name"] for n in ("plugin.json", ".claude-plugin/plugin.json", ".claude-plugin/marketplace.json",
                                           ".agents/plugins/marketplace.json")}
        self.assertEqual(names, {"codelm"})

    def test_the_agents_start_small(self):
        """An agent without its own list of tools loads every tool of the chat, which costs more than a walkthrough."""
        skill = (SKILL/"SKILL.md").read_text(encoding="utf8")
        for name, tools in (("maker", {"Bash", "Read", "Write", "Edit", "Agent"}), ("skeptic", {"Read"})):
            path = ROOT/"agents"/(name+".md")
            head = path.read_text(encoding="utf8").split("---")[1]
            self.assertEqual(re.search(r"^name: (.*)", head, re.M)[1], name)
            self.assertEqual(set(re.search(r"^tools: (.*)", head, re.M)[1].split(", ")), tools)
            self.assertIn(f"`codelm:{name}`", skill)
            self.assertEqual((ROOT/".claude/agents"/path.name).resolve(), path)

    def test_the_skill_is_short_and_its_links_work(self):
        text = (SKILL/"SKILL.md").read_text(encoding="utf8")
        self.assertLess(len(text), 7500)
        self.assertLess(len(re.search(r"description: (.*)", text)[1]), 1024)
        for page in [SKILL/"SKILL.md", *(SKILL/"references").glob("*.md")]:
            for link in re.findall(r"\]\(([^)#]+)\)", page.read_text(encoding="utf8")):
                self.assertTrue((page.parent/link).is_file(), f"{page.name}: {link}")

    def test_the_zip_renders_in_another_repository(self):
        with tempfile.TemporaryDirectory() as folder:
            repo, _ = shop(folder)
            archive = pack.pack(Path(folder)/"explain.zip")
            with zipfile.ZipFile(archive) as z:
                self.assertFalse([n for n in z.namelist() if "__pycache__" in n])
                z.extractall(Path(folder)/"installed")
            done = subprocess.run([sys.executable, "-B", str(Path(folder)/"installed/explain/scripts/render.py"),
                                   "out/story.json", "out/page.html", "--provider", "system"], cwd=repo, capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            page = (repo/"out/page.html").read_text(encoding="utf8")
            self.assertIn("How an order is priced", page)
            self.assertNotIn(folder, page)


if __name__ == "__main__":
    main()
