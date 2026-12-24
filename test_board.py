"""Boards: what a probe prints becomes frames, what is drawn by hand is called so, and every refusal says what to do."""
from copy import deepcopy
from pathlib import Path
from unittest import TestCase, main
import base64
import contextlib
import io
import json
import struct
import sys
import tempfile
import zlib

import codelm
import board
import evidence
import render
from test_flow import git

PROBE = '''print("""@@codelm start
Client: job 1, job 2
Queue:
Workers: A=idle, B=idle
@@codelm run
Client:
Queue: job 2
Workers !active: A=busy !active, B=idle, job 1
@@codelm crash
Client:
Queue: job 2 !struck
Workers !bad: A=dead !bad, B=idle
@@codelm race
Ann: reads free
Bob: reads free
Ann: pays $40
Seat: holder is Ann !good
Bob: pays $40 !bad
@@codelm heap
Heap: C=22, B=41, D=39, F=9 !active
@@codelm heap2
Heap: F=9 !active, C=22, D=39, B=41
@@codelm times
Speed: old=2601 !bad, new=11.5 !good
Growth: before=3 30 280 2601 !bad, after=3 3 5 11 !good""")
'''


def png(wide, tall, shade):
    def part(kind, body):
        return struct.pack(">I", len(body))+kind+body+struct.pack(">I", zlib.crc32(kind+body))
    rows = (b"\0"+bytes([shade])*wide)*tall
    return b"\x89PNG\r\n\x1a\n"+part(b"IHDR", struct.pack(">IIBBBBB", wide, tall, 8, 0, 0, 0, 0))+part(b"IDAT", zlib.compress(rows))+part(b"IEND", b"")


def boards(folder):
    """A repository with a captured run and one story that uses every kind of board."""
    root = Path(folder).resolve()/"boards"
    (root/"out").mkdir(parents=True)
    git(root, "init", "-q", "-b", "main")
    (root/"app.py").write_text("def pay(user):\n    charge(user)\n    save(user)\n\n\ndef pay_once(user):\n    if seen(user):\n        return\n    charge(user)\n    save(user)\n", encoding="utf8")
    (root/"keys.py").write_text("KEY = 1\nOTHER = 2\n", encoding="utf8")
    (root/".gitignore").write_text("out\n", encoding="utf8")
    git(root, "add", ".")
    git(root, "commit", "-qm", "One")
    (root/"out/probe.py").write_text(PROBE, encoding="utf8")
    for name, shade in (("old", 90), ("new", 200)):
        (root/f"out/{name}.png").write_bytes(png(320, 200, shade))
    repo = evidence.Repo(root)
    evidence.capture(root/"out/run.json", [sys.executable, str(root/"out/probe.py")], repo=repo)
    speed = dict(layout="bars", unit="ms")
    growth = dict(layout="lines", x=["1", "10", "100", "1k"], unit="ms")
    return repo, dict(title="Every kind of board", omits="Nothing.", checks=[], scenes=[
        dict(title="A pool", board=dict(run="run.json", columns=["Client", "Queue", "Workers"], wires=["Client > Queue: submit", "Queue > Workers"]), beats=[
            dict(say="Two jobs arrive at once.", do=dict(state="start")),
            dict(say="One is taken, and then its worker dies.", target="job 2", do=[
                dict(state="run", on="taken", send="Queue > Workers"), dict(state="crash", on="dies"), dict(focus=["Workers"])])]),
        dict(title="A race", board=dict(run="run.json", columns=["Ann", "Seat", "Bob"], time=True), beats=[
            dict(say="Both of them read the seat as free.", do=[dict(state="race", upto=1), dict(state="race", upto=2)]),
            dict(say="Both of them pay.", target="5", do=[dict(state="race", upto=4, send="Ann > Seat"), dict(state="race", on="pay", send="Bob > Seat", lost=True)])]),
        dict(title="A heap", board=dict(run="run.json", columns=["Heap"], groups=dict(Heap="tree")), beats=[
            dict(say="Order F joins at the bottom.", target="F", do=dict(state="heap")),
            dict(say="It moves to the top.", target="F", do=dict(state="heap2"))]),
        dict(title="Code", board=dict(columns=["Code", "Why"], items=dict(pay={"in": "Code", "at": "app.py:1-3"})), beats=[
            dict(say="This charges every time.", target="charge(user)"),
            dict(say="Now it looks first.", target="if seen(user):", do=[dict(pay=dict(at="app.py:6-10")), {"asks once": dict([("in", "Why"), ("tone", "good")])}])]),
        dict(title="Numbers", board=dict(run="run.json", columns=["Growth", ["Speed", "Now"]], groups=dict(Speed=speed, Growth=growth, Now="number")), beats=[
            dict(say="The old way grows.", target="before", do=dict(state="times")),
            dict(say="Four queries become one.", target="queries", do=[dict(queries=dict([("in", "Now"), ("value", 4)])), dict(queries=1)])]),
        dict(title="Screens", board=dict(columns=["Page", "Shape"], items=dict(page={"in": "Page", "image": "old.png", "label": "The sign-up page"})), beats=[
            dict(say="The page was empty.", target="page"),
            dict(say="Now it has a form.", target="page", do=[dict(page=dict(image="new.png", mark=[10, 10, 30, 20])), dict(ring=dict([("in", "Shape"), ("draw", "M10 50C10 10 90 10 90 50")]))])]),
        dict(title="A system", board=dict(columns=["Browser", ["API", "constructor"], "Database"], areas={"Our server": [["API", "constructor"][0], "constructor", "Database"]},
                                          wires=["Browser > API: asks", "API > Browser: answers", "Browser > Database: never", "API > Database", "Browser > Our server"]), beats=[
            dict(say="A request passes through, and its answer is kept at the very end.", target="request", do=[
                dict(request="Browser"), dict(request="API", send="Browser > API"), dict([("on", "end"), ("row", dict([("in", "Database"), ("note", "kept")])), ("send", "API > Database"), ("label", "save")])]),
            dict(say="It gets a number.", do=[dict(request=dict(label="request", value=7)), dict(request=dict(at="app.py:1-3")), dict(request="gone")])]),
        dict(title="Two files", board=dict(columns=["Code", "Heap"], groups=dict(Heap="tree"), items=dict(code={"in": "Code", "at": "app.py:1-3"})), beats=[
            dict(say="This is the first file.", target="save(user)", do=dict(Heap=["1", "2", "3", "4"])),
            dict(say="And this is another one.", target="KEY = 1", do=[dict(code=dict(at="keys.py:1-2"))])]),
    ])


class BoardTests(TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.repo, cls.story = boards(temp.name)

    def compile(self, story):
        data = render.compile_story(story, self.repo.root/"out", self.repo)
        render.validate(data)
        return data

    def test_every_kind_compiles(self):
        scenes = [s["board"] for s in self.compile(self.story)["scenes"]]
        pool = scenes[0]["frames"]
        self.assertEqual([[(x["id"], x["in"]) for x in f["items"]] for f in pool][1:3], [
            [("job 1", "Client"), ("job 2", "Client"), ("A", "Workers"), ("B", "Workers")],
            [("job 2", "Queue"), ("A", "Workers"), ("B", "Workers"), ("job 1", "Workers")]])
        self.assertEqual(pool[2]["tones"], dict(Workers="active"))
        self.assertEqual([s["proof"] for s in scenes], ["Captured from a run", "Captured from a run + drawn by the agent", "Captured from a run", "Quoted from the code + drawn by the agent", "Captured from a run + drawn by the agent", "Screenshot by the agent + drawn by the agent", "Quoted from the code + drawn by the agent", "Quoted from the code + drawn by the agent"])
        self.assertEqual(scenes[3]["plans"]["0>1"][0], [0, -1, -1, 1, 2])
        self.assertEqual(len(scenes[5]["pictures"]), 2)

    def test_words_place_the_steps(self):
        beats = self.compile(self.story)["scenes"][0]["beats"]
        self.assertAlmostEqual(beats[1]["cues"][0]["on"], "One is taken".index("taken")/len(beats[1]["say"]), places=3)
        self.assertEqual(beats[1]["last"], 3)
        self.assertGreater(beats[1]["hold"], 4)

    def test_only_quoted_or_captured_boards_say_so(self):
        story = dict(self.story, evidence="Read, not run", scenes=[dict(title="Quoted", board=dict(columns=["Code"], items=dict(pay={"in": "Code", "at": "app.py:1-3"})), beats=[dict(say="Look here.", target="save(user)")])])
        self.assertEqual(self.compile(story)["scenes"][0]["board"]["proof"], "Quoted from the code")
        story = deepcopy(self.story)
        story["scenes"] = story["scenes"][:1]
        story["scenes"][0]["beats"][1]["do"].append({"B": "bad"})
        self.assertEqual(self.compile(story)["scenes"][0]["board"]["proof"], "Captured from a run + drawn by the agent")

    def pool(self, *steps, **more):
        """What each picture says about itself, after these steps by hand."""
        story = deepcopy(self.story)
        story["scenes"] = [story["scenes"][0]]
        story["scenes"][0]["board"].update(more)
        story["scenes"][0]["beats"] = [dict(say="Then this happens.", do=[dict(state="start"), *steps])]
        return [f["proof"] for f in self.compile(story)["scenes"][0]["board"]["frames"]]

    def test_each_picture_says_who_made_it(self):
        ran, both = "Captured from a run", "Captured from a run + drawn by the agent"
        for step in ({"A": "good"}, {"job 1": "Queue"}, {"job 1": "gone"}, {"A": {"note": "busy"}}, {"A": {"label": "Ann"}}, {"Queue": "bad"},
                     {"send": "Queue > Workers", "label": "job 1"}, {"send": "Queue > Workers", "lost": True}, {"new": "Queue"}):
            self.assertEqual(self.pool(step), [ran, ran, both], step)
        for step in ({"A": "active"}, {"A": "wait"}, {"Queue": "dim"}, {"send": "Queue > Workers"}, {"focus": "Queue"}):
            self.assertEqual(set(self.pool(step)), {ran}, step)
        # What the run called bad stays bad, or the change is the agent's. The next state is captured again.
        self.assertEqual(self.pool({"state": "crash"}, {"A": "normal"}, {"Workers": "normal"}, {"state": "run"}), [ran, ran, ran, both, both, ran])
        self.assertEqual(self.pool(items={"A": {"note": "by hand"}, "job 1": {"label": "First"}})[-1], both)

    def test_more_lines_of_a_state_keep_what_was_changed(self):
        story = deepcopy(self.story)
        story["scenes"] = [story["scenes"][1]]
        story["scenes"][0]["beats"] = [dict(say="Both read.", do=[dict(state="race", upto=2), {"1": "wait"}, dict(state="race", upto=3)])]
        self.assertEqual([x["tone"] for x in self.compile(story)["scenes"][0]["board"]["frames"][-1]["items"]], ["wait", "normal", "normal"])

    def test_a_screenshot_of_the_run_is_captured_and_carries_no_notes(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            clean = png(20, 10, 50)
            noted = clean[:33]+struct.pack(">I", 9)+b"tEXtAuthor\0Me"+b"\0"*4+clean[33:]+b"trailing"
            (folder/"probe.py").write_text(f"open({str(folder/'shot.png')!r}, 'wb').write({noted!r})\nprint('@@codelm a\\nPage: x')", encoding="utf8")
            (folder/"mine.png").write_bytes(clean)
            run = evidence.capture(folder/"run.json", [sys.executable, str(folder/"probe.py")], repo=self.repo)
            self.assertEqual(list(run["images"]), ["shot.png"])
            for name, words in (("shot.png", "Captured from a run"), ("mine.png", "Screenshot by the agent")):
                made = board.compile_scene(dict(title="Page", board=dict(run="run.json", columns=["Page"], items=dict(p={"in": "Page", "image": name})), beats=[dict(say="Here.")]), folder, run, self.repo, None)
                self.assertEqual(made["board"]["proof"], words)
                self.assertEqual(base64.b64decode(made["board"]["pictures"][0]["src"].split(",")[1]), clean)
            (folder/"mine.png").write_bytes(clean[:50])
            with self.assertRaisesRegex(ValueError, "damaged"):
                board.picture("mine.png", folder)

    def test_a_jpeg_loses_its_notes(self):
        part = lambda kind, body: b"\xff"+bytes([kind])+struct.pack(">H", len(body)+2)+body
        frame, scan = part(0xc0, struct.pack(">BHHB", 8, 10, 20, 1)+b"\1\x11\0"), part(0xda, b"\1\1\0\0\x3f\0")+b"\1\xff\0\2\xff\xd0\3"
        raw = b"\xff\xd8"+part(0xe0, b"JFIF")+part(0xe1, b"Exif where I live")+part(0xfe, b"note")+frame+scan+b"\xff\xd9"
        self.assertEqual(board.jpeg(raw+b"more"), (b"\xff\xd8"+part(0xe0, b"JFIF")+frame+scan+b"\xff\xd9", 20, 10))

    def test_areas_frame_neighbouring_columns(self):
        story = deepcopy(self.story)
        story["scenes"] = story["scenes"][:1]
        story["scenes"][0]["board"]["areas"] = {"Server": ["Queue", "Workers"]}
        self.assertEqual(self.compile(story)["scenes"][0]["board"]["areas"], [dict(name="Server", first=1, last=2)])

    def refused(self, message, scene, change):
        story = deepcopy(self.story)
        story["scenes"] = [story["scenes"][scene]]
        change(story["scenes"][0]["board"], story["scenes"][0]["beats"])
        with self.assertRaisesRegex(ValueError, message):
            self.compile(story)

    def test_the_sheet_holds_the_code_and_names_two_parts_of_one_file(self):
        with contextlib.redirect_stdout(io.StringIO()) as said:
            data = self.compile(self.story)
            render.review(data)
        sheet = said.getvalue().split("## Scene 4")[1].split("## Scene 5")[0]
        first, second = sheet.split("> Now it looks first.")
        self.assertIn("|   def pay(user):", first)
        self.assertIn("|       if seen(user):", second)
        self.assertEqual(second.count("|   def pay(user):"), 0, "Known lines are not printed again")
        self.assertEqual([p["label"] for p in data["scenes"][3]["detail"]["panes"]], ["app.py · 1–3", "app.py · 6–10"])

    def test_refusals_say_what_to_do(self):
        self.refused("no group and no tone. Groups: Client, Queue, Workers", 0, lambda b, x: x[0].update(do={"job 1": "Quee"}))
        self.refused("It has: start, run", 0, lambda b, x: x[0]["do"].update(state="begin"))
        self.refused("is not in the sentence", 0, lambda b, x: x[0]["do"].update(on="never"))
        self.refused("follow the order of the sentence", 0, lambda b, x: x[1].update(do=x[1]["do"][1::-1]))
        self.refused("changes nothing", 0, lambda b, x: x[1].update(do=dict(state="start")))
        self.refused("Name one of Client", 0, lambda b, x: x[1].update(target="job 9"))
        self.refused('looks like "A > B"', 0, lambda b, x: b.update(wires=["Client - Queue"]))
        self.refused("names Heap twice|should look like", 2, lambda b, x: x[0]["do"].update(state="run"))
        self.refused("each column is one lane", 1, lambda b, x: b.update(columns=[["Ann", "Bob"], "Seat"]))
        self.refused("needs a value", 4, lambda b, x: x[1].update(do={"slow": {"in": "Speed"}}))
        self.refused("4 x labels", 4, lambda b, x: x[1].update(do={"more": {"in": "Growth", "points": [1, 2]}}))
        self.refused("unknown field 'colour'", 3, lambda b, x: b["items"]["pay"].update(colour="red"))
        self.refused("in the folder of the story", 5, lambda b, x: b["items"]["page"].update(image="../app.py"))
        self.refused("one SVG path", 5, lambda b, x: x[1].update(do={"ring": {"in": "Shape", "draw": "url(https://example.com)"}}))
        self.refused("Write a group name in English", 0, lambda b, x: b.update(columns=["Клієнт"]))
        self.refused("neighbouring columns", 0, lambda b, x: b.update(areas={"All": ["Client", "Workers"]}))
        self.refused("one plain number", 4, lambda b, x: x[1].update(do={"Speed": ["old=2 601"]}))
        self.refused("stays inside it", 5, lambda b, x: b["items"]["page"].update(mark=[80, 0, 40, 10]))
        self.refused("is under itself", 2, lambda b, x: x[1].update(do={"Heap": ["F<B", "B<F"]}))
        for wrong in ([], {}, 3, None):
            self.refused("is not on the board|is in several|in several places", 0, lambda b, x: x[1].update(target=wrong))
            self.refused("there is no state", 0, lambda b, x: x[0]["do"].update(state=wrong))
            self.refused("focus on", 0, lambda b, x: x[0]["do"].update(focus=[wrong]))
            self.refused("no group", 3, lambda b, x: b["items"]["pay"].update({"in": wrong}))
        self.refused("There is no other.json", 0, lambda b, x: b.update(run="other.json"))

    def test_quoted_files_must_match_the_run(self):
        story = deepcopy(self.story)
        story["scenes"] = [story["scenes"][0]]
        story["scenes"][0]["board"]["items"] = dict(pay={"in": "Client", "at": "app.py:1-2"})
        self.compile(story)
        path = self.repo.root/"app.py"
        before = path.read_text(encoding="utf8")
        path.write_text(before+"\n# later\n", encoding="utf8")
        try:
            with self.assertRaisesRegex(ValueError, "app.py changed after the run"):
                render.compile_story(story, self.repo.root/"out", evidence.Repo(self.repo.root))
            # Code behind a click must match too, and a changed file that nobody quotes is worth a note.
            story["scenes"][0]["board"].pop("items")
            notes = []
            render.compile_story(story, self.repo.root/"out", evidence.Repo(self.repo.root), notes)
            self.assertIn("app.py changed after the capture", notes[0])
            story["scenes"][0]["beats"][0]["detail"] = dict(panes=[dict(label="Pay", at="app.py:1-2")])
            with self.assertRaisesRegex(ValueError, "app.py changed after the run"):
                render.compile_story(story, self.repo.root/"out", evidence.Repo(self.repo.root))
        finally:
            path.write_text(before, encoding="utf8")

    def test_a_library_copy_keeps_runs_and_images(self):
        with tempfile.TemporaryDirectory() as shelf:
            page = Path(shelf)/"page.html"
            odd = deepcopy(self.story)
            odd["scenes"] = [odd["scenes"][0]]
            odd["scenes"][0]["board"]["items"] = {"image": "Client"}
            odd["scenes"][0]["beats"][0]["do"]["image"] = "wait"
            render.keep_story(Path(shelf)/"odd.html", odd, self.repo.root/"out")
            render.keep_story(page, self.story, self.repo.root/"out")
            again = json.loads(page.with_suffix(".json").read_text(encoding="utf8"))
            data = render.compile_story(again, Path(shelf), self.repo)
            first = self.compile(self.story)
            for story in (data, first):
                for shot in story["scenes"][5]["board"]["pictures"]:
                    del shot["name"]
            self.assertEqual(data["scenes"], first["scenes"])


if __name__ == "__main__":
    main()
