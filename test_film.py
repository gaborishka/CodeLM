"""Drive finished pages in an installed Chrome: every scene, both sizes, sound and the exported film."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import TestCase, main, skipUnless
import base64
import contextlib
import io
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time

import codelm
import evidence
import film
import flow
import narration
import render
import session
from test_board import boards
from test_flow import shop

ROOT = Path(__file__).parent
STEP = 1.6      # Seconds per line in the page that is filmed in full. Real pages give a stage at least 3.2.
SCRIPT = (ROOT/"test.cjs").read_text(encoding="utf8")
try:
    EXE = film.browser()
except ValueError:
    EXE = None


def silent(pcm_seconds):
    """A track with real audio, so that playback and the film's sound can be tested without a model."""
    mime, data = narration.encode(b"\x00\x04\x00\xfc"*(int(narration.RATE*pcm_seconds)//2))
    return f"data:{mime};base64,"+base64.b64encode(data).decode()


def click(chrome, selector):
    """A real click, because browsers only start audio after one."""
    x, y = chrome.js("(()=>{const r=document.querySelector(%s).getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]})()" % json.dumps(selector))
    for kind in ("mousePressed", "mouseReleased"):
        chrome.call("Input.dispatchMouseEvent", type=kind, x=x, y=y, button="left", clickCount=1)


def until(chrome, condition, seconds=8):
    end = time.monotonic()+seconds
    while not chrome.js(condition):
        if time.monotonic() > end:
            raise AssertionError("Never became true: "+condition)
        time.sleep(.05)


def visit(page, width, height):
    chrome = film.Chrome(EXE, page, width, height, 1)
    try:
        chrome.js("window.failures=[];addEventListener('error',e=>failures.push(e.message))")
        chrome.js("(()=>{"+SCRIPT+"})()")
        assert chrome.js("document.title") == "Passed all cues"
        if chrome.js("!!player"):
            chrome.js("while(layer)back();seek(0);pause()")
            click(chrome, "#play")
            until(chrome, "player.currentTime>.1&&!player.paused")
            click(chrome, "#play")
            assert chrome.js("player.paused")
            click(chrome, "#sound")
            assert chrome.js("player.muted")
            chrome.js("answers.fill('');seek(total-.25);toggle()")
            until(chrome, "player.ended&&!active&&(layer==='checks'||!data.checks.length)")
        assert chrome.js("failures.length") == 0, chrome.js("failures.join()")
    finally:
        chrome.close()


@skipUnless(EXE, "No Chrome")
class FilmTests(TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.folder = Path(temp.name)
        cls.root, story = shop(temp.name)
        data = render.compile_story(story, cls.root/"out", evidence.Repo(cls.root))
        render.validate(data)
        profile = narration.settings("system", "auto")
        cls.quiet, cls.loud, cls.short = (cls.folder/f"{n}.html" for n in ("quiet", "loud", "short"))
        cls.quiet.write_text(render.assemble(data, profile), encoding="utf8")
        count = sum(len(s["beats"]) for s in data["scenes"])
        for page, step in ((cls.loud, flow.HOLD), (cls.short, STEP)):
            track = dict(provider="kokoro", voice="am_michael", speed=1.2, times=[n*step for n in range(count+1)], src=silent(count*step))
            page.write_text(render.assemble(data, track), encoding="utf8")

        # The most a flow may hold: nine stages, long words, wide characters and pictures that were not run.
        run = json.loads((cls.root/"out/run.json").read_text(encoding="utf8"))
        names = ["Deduplicate", "Idempotency", "Read file", "Parse lines", "Normalize", "Validate all", "Reconcile", "Write rows", "Send receipt"]
        stages = []
        for n, name in enumerate(names):
            rows = ["order", *[f"  item {k} 注文の確認番号とお客様" for k in range(8)], f"  step {n}"]
            stages.append(dict(name=name, does="Repeated customer rows are joined", at="shop.py:4-5", look="tree", say=f"This is step {n}.",
                               **({"text": "\n".join(rows)} if n % 3 == 2 else {})))
            run["states"][name] = "\n".join(rows)
        (cls.root/"out/hard.json").write_text(json.dumps(run), encoding="utf8")
        story = dict(title="The most a flow may hold", omits="Nothing.", checks=[], scenes=[
            dict(title="Follow", flow=dict(run="hard.json", follow="item 3", stages=stages)),
            dict(title="Where to look", recap=True, beats=[dict(target="9", say="Start at the end.")])])
        data = render.compile_story(story, cls.root/"out", evidence.Repo(cls.root))
        render.validate(data)
        cls.hard = cls.folder/"hard.html"
        cls.hard.write_text(render.assemble(data, profile), encoding="utf8")

        repo, story = boards(cls.folder)
        data = render.compile_story(story, repo.root/"out", repo)
        render.validate(data)
        data["usage"] = dict(written=12345, read=98765, chat=234567, again=1234567)
        cls.boards = cls.folder/"boards.html"
        cls.boards.write_text(render.assemble(data, profile), encoding="utf8")

    def test_every_page_at_every_size(self):
        pages = [self.quiet, self.loud, self.hard, self.boards, ROOT/"demo.html", *sorted((ROOT/"examples/codelm").glob("*.html"))]
        jobs = [(page, *size) for page in pages for size in ((1280, 720), (390, 844), (1920, 1080))]
        with ThreadPoolExecutor(4) as pool:
            for job, done in [(job, pool.submit(visit, *job)) for job in jobs]:
                with self.subTest(page=job[0].name, width=job[1]):
                    done.result()

    def test_film_has_picture_sound_and_the_open_questions(self):
        out = self.folder/"film.mp4"
        with contextlib.redirect_stdout(io.StringIO()) as said, contextlib.redirect_stderr(io.StringIO()):
            film.export(self.short, out, None)
        self.assertIn("1920x1080", said.getvalue())
        found = subprocess.run([film.tool(), "-hide_banner", "-i", str(out)], capture_output=True, text=True).stderr
        self.assertRegex(found, r"Video: h264.*1920x1080.*30 fps")
        self.assertIn("Audio: aac", found)
        hours, minutes, seconds = re.search(r"Duration: (\d+):(\d+):([\d.]+)", found).groups()
        self.assertAlmostEqual(int(minutes)*60+float(seconds), 1.4+6*STEP+.95+6.5, delta=.1)

        def frame(at):
            raw = subprocess.run([film.tool(), "-v", "error", "-ss", str(at), "-i", str(out), "-frames:v", "1", "-vf", "scale=64:36",
                                  "-pix_fmt", "gray", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
            return raw
        self.assertGreater(max(frame(0))-min(frame(0)), 60, "The first frame is the thumbnail")
        self.assertNotEqual(frame(3), frame(8))
        chrome = film.Chrome(EXE, self.short)
        try:
            info = chrome.js("filmStart()")
            chrome.js(f"filmFrame({info['opening']+info['total']+1})")
            card = chrome.js("document.querySelector('#card').textContent")
            for part in ("Still open", "Is it fine that payment was not run?", "Not covered: Refunds and discounts."):
                self.assertIn(part, card)
            chrome.js(f"filmFrame({info['opening']+4*STEP+1})")
            self.assertIn("Read from code, not run", chrome.js("document.querySelector('#side').textContent"))
        finally:
            chrome.close()

    def test_not_knowing_any_answer_still_reaches_the_agent(self):
        chrome = film.Chrome(EXE, self.quiet)
        url = session.start(str(self.quiet))
        try:
            chrome.call("Page.navigate", url=url)
            until(chrome, "typeof live!=='undefined'&&live&&document.readyState==='complete'")
            chrome.js("finish();while(layer)[...inside.querySelectorAll('button')].find(b=>b.textContent==='Not sure').click()")
            self.assertEqual([a["verdict"] for a in session.wait(url)["answers"]], ["unsure", "unsure"])
        finally:
            session.call(url, "stop", {})
            chrome.close()

    def test_keys_after_a_click_on_the_rail(self):
        chrome = film.Chrome(EXE, self.quiet)
        try:
            chrome.js("seek(0)")       # Leaves the opening screen.
            click(chrome, "#rail button:nth-child(3)")
            for state in ("true", "false"):
                for kind in ("keyDown", "keyUp"):
                    chrome.call("Input.dispatchKeyEvent", type=kind, key=" ", code="Space", windowsVirtualKeyCode=32)
                self.assertTrue(chrome.js("active==="+state))
        finally:
            chrome.close()

    def test_looking_inside_while_playing_hides_the_scene(self):
        chrome = film.Chrome(EXE, self.quiet)
        try:
            chrome.js("active=true;show(beats.findIndex(b=>b.scene!==beats[0].scene),0)")
            self.assertGreater(chrome.js("motions.length"), 1, "The scene has to be entering, as in playback")
            chrome.js("dive('detail',0)")
            hidden = "['#visual','#speech','h1'].map(x=>getComputedStyle(document.querySelector(x)).opacity).join()"
            until(chrome, hidden + "==='0,0,0'")
        finally:
            chrome.close()

    def test_a_blocked_browser_voice_does_not_skip_the_page(self):
        chrome = film.Chrome(EXE, self.quiet)
        try:
            # A browser that blocks speech ends each sentence at once and never starts it.
            chrome.js("""(()=>{
                window.SpeechSynthesisUtterance=function(text){this.text=text}
                const own=(name,value)=>Object.defineProperty(speechSynthesis,name,{value,configurable:true})
                own('getVoices',()=>[{name:'Test',lang:'en-US',localService:true}]);own('cancel',()=>{})
                own('speak',m=>setTimeout(()=>{if(window.allowed)m.onstart();m.onend()},20))
            })()""")
            chrome.js("seek(0);toggle()")
            until(chrome, "!!document.querySelector('#status')")
            self.assertIn("blocked the voice", chrome.js("$('status').textContent"))
            self.assertTrue(chrome.js("active&&!sound&&current===0&&elapsed<beats[0].duration-.5"), "The captions keep their pace")
            chrome.js("pause();window.allowed=true;seek(0);$('sound').onclick();toggle()")
            until(chrome, "current===1")          # A voice that was heard moves on when its sentence ends.
            self.assertTrue(chrome.js("sound"))
        finally:
            chrome.close()

    def test_a_long_closing_card_stays_longer(self):
        chrome = film.Chrome(EXE, self.quiet)
        try:
            self.assertEqual(chrome.js("filmStart().closing"), 7.45)
            chrome.js("data.checks.forEach(c=>{c.ask='word '.repeat(20).trim()})")
            self.assertGreater(chrome.js("filmStart().closing"), 11)
        finally:
            chrome.close()

    def test_frames_do_not_depend_on_the_order(self):
        chrome = film.Chrome(EXE, self.quiet, scale=.5)
        try:
            chrome.js("filmStart()")
            times = [2, 2.3, 5.3, 5.5, 8.7, 12, 15.2]
            first = []
            for t in times:
                chrome.js(f"filmFrame({t-.5});filmFrame({t})")
                first.append(chrome.js("$('visual').innerHTML"))
            for t, seen in list(zip(times, first))[::-1]:
                chrome.js(f"filmFrame({t-.5});filmFrame({t})")
                self.assertEqual(chrome.js("$('visual').innerHTML"), seen, t)
        finally:
            chrome.close()

    def test_contact_sheet_and_refusals(self):
        out = self.folder/"sheet.png"
        with contextlib.redirect_stdout(io.StringIO()) as said:
            film.export(self.quiet, out, "1")
        self.assertIn("5 pictures", said.getvalue())
        self.assertEqual(out.read_bytes()[:4], b"\x89PNG")
        with contextlib.redirect_stdout(io.StringIO()) as said:
            film.export(self.quiet, self.folder/"a:whole.png", None)
        self.assertIn("7 pictures", said.getvalue(), "Six lines and the closing card")
        old = self.folder/"old.html"
        old.write_text("<p>Old</p>", encoding="utf8")
        for page, name, scenes, message in [(self.quiet, "sheet.png", None, "new output"), (self.quiet, "x.gif", None, "film.mp4"),
                                            (self.quiet, "a.png", "3-9", "goes from 1 to 2"), (self.folder/"no.html", "b.png", None, "no page")]:
            with self.assertRaisesRegex(ValueError, message):
                film.export(page, self.folder/name, scenes)

    def test_stopping_the_command_stops_chrome(self):
        out = self.folder/"never.mp4"
        run = subprocess.Popen([sys.executable, "-B", str(Path(render.__file__)), "film", str(self.quiet), str(out)],
                               stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, env={**os.environ, "TMPDIR": str(self.folder)})
        for line in run.stderr:
            if b"0%" in line:
                break
        run.send_signal(signal.SIGTERM)
        run.wait(20)
        run.stderr.close()
        for _ in range(50):             # A busy computer needs a moment to end the processes.
            left = subprocess.run(["pgrep", "-f", str(self.folder)+"/codelm-film"], capture_output=True, text=True).stdout
            if not left:
                break
            time.sleep(.1)
        self.assertEqual(left, "")
        self.assertFalse(out.exists())


if __name__ == "__main__":
    main()
