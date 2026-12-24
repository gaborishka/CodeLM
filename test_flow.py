"""How captured states become rows that move, and every way a flow is refused."""
from copy import deepcopy
from pathlib import Path
from unittest import TestCase, main
import json
import subprocess
import sys
import tempfile

import codelm
import evidence
import flow
import render

SHOP = '''"""A tiny order pipeline used only by the tests."""


def parse(text):
    return [line.split(",") for line in text.split()]


def merge(rows):
    found = {}
    for name, count in rows:
        found[name] = found.get(name, 0) + int(count)
    return found


def total(items, prices):
    return sum(prices[name]*count for name, count in items.items())


def send(amount):
    raise RuntimeError("Needs a payment account")
'''
PROBE = '''import sys
sys.dont_write_bytecode = True
sys.path.insert(0, ".")
import shop
def state(name, *rows): print("@@codelm "+name, *rows, sep="\\n")
text = "tea,2\\nmug,1\\ntea,1"
state("Read", *text.split())
rows = shop.parse(text)
state("Parse", "order", *(f"  {a} {b}" for a, b in rows))
items = shop.merge(rows)
state("Merge", "order", *(f"  {a} {b}" for a, b in items.items()))
state("Total", "order", *(f"  {a} {b}" for a, b in items.items()), f"  total {shop.total(items, dict(tea=4, mug=9))}")
'''


def git(root, *args):
    subprocess.run(["git", "-C", str(root), "-c", "user.name=Test", "-c", "user.email=test@example.com",
                    "-c", "commit.gpgsign=false", *args], check=True, capture_output=True)


def shop(folder):
    """A repository with a captured run and a story that uses every kind of stage."""
    root = Path(folder).resolve()/"shop"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    (root/"shop.py").write_text(SHOP, encoding="utf8")
    (root/".gitignore").write_text(".env\nout/\n", encoding="utf8")
    (root/".env").write_text("SECRET=1\n", encoding="utf8")
    git(root, "add", ".")
    git(root, "commit", "-qm", "Start")
    out = root/"out"
    out.mkdir()
    (out/"probe.py").write_text(PROBE, encoding="utf8")
    subprocess.run([sys.executable, "-B", str(Path(render.__file__)), "capture", "out/run.json", "--", sys.executable, "out/probe.py"],
                   cwd=root, check=True, capture_output=True)
    story = dict(title="How an order is priced", omits="Refunds and discounts.", checks=[
        dict(kind="untested", ask="Is it fine that payment was not run?", why="It needs an account.", at="shop.py:19-20"),
        dict(kind="gap", ask="Can a price be missing?", why="It would raise a KeyError.", at="shop.py:15-16", target="prices[name]")], scenes=[
        dict(title="Follow the tea", flow=dict(run="run.json", follow="tea", stages=[
            dict(name="Read", does="Text arrives", at="shop.py:4-5", say="An order is a few lines of text.", follow="tea,2"),
            dict(name="Parse", does="Lines become rows", at="shop.py:4-5", look="tree", follow="tea 2", say="Each line becomes a row."),
            dict(name="Merge", does="Duplicates join", at="shop.py:8-12", mark="found.get(name, 0)", look="tree", follow="tea 3",
                 say="Two teas become one row."),
            dict(name="Total", does="Prices are added", at="shop.py:15-16", look="tree", follow="tea 3", target="total 21",
                 say="Then prices are added."),
            dict(name="Send", does="Payment goes out", at="shop.py:19-20", text="charge\n  amount 21\n  for tea", say="I did not run this step.")])),
        dict(title="Where to look", recap=True, beats=[dict(target="3", say="If a count is wrong, start with Merge.")])])
    (out/"story.json").write_text(json.dumps(story), encoding="utf8")
    return root, story


class RowTests(TestCase):
    def test_rows_never_cross(self):
        origin, _ = flow.plan(["a one", "b two", "c three"], ["c three", "a one", "b two"])
        kept = [x for x in origin if x >= 0]
        self.assertEqual(kept, sorted(kept))
        self.assertEqual(len(kept), 2)

    def test_a_duplicate_folds_into_its_twin(self):
        origin, fate = flow.plan(["tea", "mug", "tea"], ["tea", "mug"])
        self.assertEqual(origin, [0, 1])
        self.assertEqual(fate, [[2, 0]])

    def test_a_lost_row_disappears(self):
        self.assertEqual(flow.plan(["tea", "mug"], ["tea"])[1], [[1, -1]])

    def test_json_matches_a_tree(self):
        self.assertEqual(flow.plan(['{', '  "name": {},', '}'], ["name"])[0], [1])

    def test_long_rows_keep_the_followed_value(self):
        row = "  start "+"word "*20+"needle "+"tail "*20
        short = flow.cut(row, (None, "needle"))
        self.assertLessEqual(len(short), flow.WIDE)
        self.assertIn("needle", short)
        self.assertTrue(short.startswith("  …") and short.endswith("…"))
        self.assertLessEqual(len(flow.cut("x"*200)), flow.WIDE)

    def test_wide_characters_take_two_columns(self):
        self.assertEqual(flow.columns("日本 a"), 6)
        for row in ("注文"*30, "id 7 "+"注文 "*20):
            self.assertLessEqual(flow.columns(flow.cut(row, (None, "id 7"))), flow.WIDE)

    def test_rows_show_gaps(self):
        self.assertEqual(flow.pick(list("abcdef"), "1-2,5"), ["a", "b", "…", "e", "…"])
        for bad in ("3-2", "0", "9", "2,1", "x"):
            with self.assertRaises(ValueError):
                flow.pick(list("abcdef"), bad)


class FlowTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root, cls.story = shop(cls.temp.name)

    def build(self, story):
        data = render.compile_story(story, self.root/"out", evidence.Repo(self.root))
        render.validate(data)
        return data

    def refused(self, message, change):
        story = deepcopy(self.story)
        change(story, story["scenes"][0]["flow"]["stages"])
        with self.assertRaisesRegex(ValueError, message):
            self.build(story)

    def test_a_flow_becomes_ordinary_beats(self):
        data = self.build(self.story)
        scene, recap = data["scenes"]
        self.assertEqual(len(scene["beats"]), 5)
        self.assertEqual([s["run"] for s in scene["flow"]], [True]*4+[False])
        self.assertEqual(scene["flow"][2]["fate"], [[3, -1]])
        self.assertEqual([p["label"] for p in scene["beats"][0]["detail"]["panes"]], ["Code", "How it was captured"])
        self.assertIn("shop.merge", scene["beats"][0]["detail"]["panes"][-1]["code"])
        self.assertIn("not run", scene["beats"][-1]["detail"]["panes"][-1]["code"])
        self.assertEqual(recap["recap"][2]["name"], "Merge")
        self.assertTrue(data["system"])
        self.assertNotIn(str(Path.home()), json.dumps(data))

    def test_refusals_say_how_to_fix_them(self):
        self.refused("no state 'Nope'.*It has: Read, Parse", lambda s, x: x[0].update(state="Nope"))
        self.refused("not visible here", lambda s, x: x[1].update(follow="coffee"))
        self.refused("did not change here", lambda s, x: x[3].update(target="mug 1"))
        self.refused("nothing changes here. Merge it with Parse", lambda s, x: x[2].update(state="Parse", follow="tea 2"))
        self.refused("up to six words", lambda s, x: x[0].update(does="a b c d e f g"))
        self.refused("another stage has this name", lambda s, x: x[1].update(name="Read"))
        self.refused("rows, but the picture holds 10", lambda s, x: x[4].update(text="for tea\n"+"\n".join(map(str, range(12)))))
        self.refused("not in shop.py:8-12", lambda s, x: x[2].update(mark="nothing"))
        self.refused("unknown field 'colour'", lambda s, x: x[2].update(colour="red"))
        self.refused("3 to 9 stages", lambda s, x: x.__delitem__(slice(2, None)))
        self.refused("not beats or detail", lambda s, x: s["scenes"][0].update(beats=[]))
        self.refused("use one flow", lambda s, x: s["scenes"].append(s["scenes"][0]))
        self.refused("omits", lambda s, x: s.pop("omits"))
        self.refused("recap needs a flow scene", lambda s, x: s["scenes"].reverse())
        self.refused("Unknown target '9'", lambda s, x: s["scenes"][1]["beats"][0].update(target="9"))

    def test_a_line_of_the_recap_may_have_its_own_proof(self):
        story = deepcopy(self.story)
        proof = dict(panes=[dict(label="Code", at="shop.py:8-12")])
        story["scenes"][1]["beats"][0]["detail"] = proof
        self.assertTrue(self.build(story)["scenes"][1]["beats"][0]["detail"]["panes"][0]["code"])
        self.refused("Put detail on a beat", lambda s, _: s["scenes"][1].update(detail=proof))

    def test_a_mostly_unrun_flow_is_refused(self):
        def change(story, stages):
            for n, stage in enumerate(stages[:3]):
                stage.update(text=f"{stage['follow']} {n}")
        self.refused("4 of 5 stages were not run", change)

    def test_every_problem_is_reported_at_once(self):
        story = deepcopy(self.story)
        stages = story["scenes"][0]["flow"]["stages"]
        stages[0].update(at="shp.py:1")
        stages[3].update(at="shop.py:90")
        story["checks"][0]["at"] = ".env:1"
        with self.assertRaises(ValueError) as caught:
            self.build(story)
        text = str(caught.exception)
        for part in ("Stage Read: shp.py is not in this repository. Closest: shop.py", "Stage Total: shop.py has 20 lines",
                     "Check 1: .env is ignored by Git"):
            self.assertIn(part, text)


if __name__ == "__main__":
    main()
