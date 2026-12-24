"""Film a finished page with an installed Chrome and FFmpeg. Nothing is uploaded."""
import base64
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time

import narration as speech

FPS = 30
WIDTH, HEIGHT, SCALE = 1280, 720, 1.5
# Chrome expects its pipe on descriptors 3 and 4. A tiny launcher moves them there, then becomes Chrome.
LAUNCH = """import fcntl, os, sys
ends = [fcntl.fcntl(int(n), fcntl.F_DUPFD, 10) for n in sys.argv[1:3]]
for end, place in zip(ends, (3, 4)):
    os.dup2(end, place)
    os.close(end)
os.execv(sys.argv[3], sys.argv[3:])"""
MAC = ["Google Chrome", "Chromium", "Microsoft Edge", "Brave Browser", "Google Chrome Canary"]


def browser():
    if os.environ.get("CHROME_BIN"):
        return os.environ["CHROME_BIN"]
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "chrome"):
        if shutil.which(name):
            return shutil.which(name)
    places = [Path(root)/f"{name}.app/Contents/MacOS/{name}" for name in MAC
              for root in ("/Applications", Path.home()/"Applications")]
    places += [Path(os.environ[root])/tail for root in ("ProgramFiles", "ProgramFiles(x86)", "LocalAppData") if root in os.environ
               for tail in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe")]
    found = next((p for p in places if p.is_file()), None)
    if not found:
        raise ValueError("No Chrome found. Install Chrome or set CHROME_BIN. The HTML page is complete without the video")
    return str(found)


class Chrome:
    """One headless page, driven through a private pipe instead of a network port."""

    def __init__(self, exe, page, width=WIDTH, height=HEIGHT, scale=SCALE):
        if os.name == "nt":
            raise ValueError("Video export needs macOS or Linux for now. The HTML page works everywhere")
        self.folder = tempfile.mkdtemp(prefix="codelm-film-")
        theirs, self.send = os.pipe()
        self.take, back = os.pipe()

        # Without the compositor flag a screenshot now and then misses a layer, and the cursor blinks in the film.
        flags = ["--headless=new", "--run-all-compositor-stages-before-draw", "--remote-debugging-pipe", "--no-first-run", "--no-default-browser-check",
                 "--disable-extensions", "--disable-background-networking", "--disable-sync", "--mute-audio",
                 "--hide-scrollbars", "--force-color-profile=srgb", f"--user-data-dir={self.folder}", "about:blank"]
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            flags.insert(0, "--no-sandbox")     # Chrome refuses to start as root in a container otherwise.
        self.process = subprocess.Popen([sys.executable, "-I", "-S", "-c", LAUNCH, str(theirs), str(back), exe, *flags],
                                        pass_fds=(theirs, back), start_new_session=True,
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.close(theirs)
        os.close(back)
        self.buffer, self.count, self.session = b"", 0, None
        # A browser that stops answering must not leave this command waiting forever.
        self.alarm = threading.Timer(1800, self.kill)
        self.alarm.daemon = True
        self.alarm.start()
        try:
            target = self.call("Target.createTarget", url="about:blank")["targetId"]
            self.session = self.call("Target.attachToTarget", targetId=target, flatten=True)["sessionId"]
            self.call("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=scale, mobile=False)
            self.call("Emulation.setEmulatedMedia", features=[dict(name="prefers-reduced-motion", value="no-preference")])
            self.call("Page.navigate", url=Path(page).resolve().as_uri())
            end = time.monotonic()+20
            while not self.js("location.protocol==='file:'&&document.readyState==='complete'"):
                if time.monotonic() > end:
                    raise ValueError("The page did not finish loading in 20 seconds")
                time.sleep(.05)
            if not self.js("typeof filmStart==='function'"):
                raise ValueError("This page was made by an older CodeLM. Render it again")
        except BaseException:
            self.close()
            raise

    def call(self, method, **params):
        self.count += 1
        message = dict(id=self.count, method=method, params=params)
        if self.session:
            message["sessionId"] = self.session
        data = json.dumps(message).encode()+b"\0"
        try:
            while data:
                data = data[os.write(self.send, data):]
            while True:
                while b"\0" not in self.buffer:
                    part = os.read(self.take, 1 << 20)
                    if not part:
                        raise ValueError("Chrome closed before the video was finished")
                    self.buffer += part
                raw, self.buffer = self.buffer.split(b"\0", 1)
                reply = json.loads(raw)
                if reply.get("id") == self.count:
                    if "error" in reply:
                        raise ValueError("Chrome: "+reply["error"]["message"])
                    return reply["result"]
        except OSError:
            raise ValueError("Chrome closed before the video was finished") from None

    def js(self, code):
        reply = self.call("Runtime.evaluate", expression=code, returnByValue=True, awaitPromise=True)
        if "exceptionDetails" in reply:
            raise ValueError("The page failed: "+reply["exceptionDetails"].get("exception", {}).get("description", "unknown error").split("\n")[0])
        return reply["result"].get("value")

    def shot(self):
        return base64.b64decode(self.call("Page.captureScreenshot", format="jpeg", quality=93)["data"])

    def settled(self):
        """After a jump the first picture can miss a layer, so two in a row have to agree."""
        before = None
        for _ in range(6):
            now = self.shot()
            if now == before:
                break
            before = now
        return now

    def kill(self):
        try:
            os.killpg(self.process.pid, signal.SIGKILL)
        except (OSError, AttributeError):
            self.process.kill()

    def close(self):
        self.alarm.cancel()
        self.kill()
        self.process.wait()
        for end in (self.send, self.take):
            try:
                os.close(end)
            except OSError:
                pass
        shutil.rmtree(self.folder, ignore_errors=True)


def tool():
    exe = speech.ffmpeg()
    if not exe:
        raise ValueError("Video export needs FFmpeg. Install it, or render once with Kokoro, which brings a copy")
    return exe


def chosen(scenes, spans):
    """Turn 1-2 into a start and an end in seconds."""
    if not scenes:
        return None
    found = re.fullmatch(r"(\d+)(?:-(\d+))?", scenes)
    first, last = (int(found[1]), int(found[2] or found[1])) if found else (0, 0)
    if not 1 <= first <= last <= len(spans):
        raise ValueError(f"--scenes goes from 1 to {len(spans)}, for example 1-2")
    return spans[first-1][0], spans[last-1][1]


def earlier(out):
    """Only a real film or picture may be written over."""
    head = out.open("rb").read(12) if out.is_file() else b""
    return head[4:8] == b"ftyp" if out.suffix.lower() == ".mp4" else head[:4] == b"\x89PNG"


def export(page, out, scenes=None, replace=False):
    page, out = Path(page), Path(out)
    if not page.is_file():
        raise ValueError(f"There is no page {page}")
    if out.suffix.lower() not in (".mp4", ".png"):
        raise ValueError("Name the result film.mp4, or sheet.png for a contact sheet")
    if out.is_symlink() or out.exists() and not (replace and earlier(out)):
        raise ValueError(f"Choose a new output filename. {out} exists" + ("" if replace else ", and --replace writes over a film or a sheet"))
    if not out.resolve().parent.is_dir():
        raise ValueError("Output folder does not exist")
    ffmpeg, exe = tool(), browser()
    # Ctrl+C already raises. Do the same when the harness stops the command, so Chrome is closed too.
    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    with tempfile.TemporaryDirectory(prefix="codelm-frames-") as folder:
        if out.suffix.lower() == ".png":
            sheet(exe, ffmpeg, page, out, Path(folder), scenes)
        else:
            video(exe, ffmpeg, page, out, Path(folder), scenes)


BEATS = "JSON.stringify(beats.map(b=>[b.index,b.start,b.start+b.duration]))"


def spans_of(chrome):
    beats = json.loads(chrome.js(BEATS))
    return beats, [(min(b[1] for b in beats if b[0] == n), max(b[2] for b in beats if b[0] == n)) for n in range(beats[-1][0]+1)]


def sheet(exe, ffmpeg, page, out, folder, scenes):
    """The settled picture of every line, for a quick look before sharing."""
    chrome = Chrome(exe, page)
    try:
        info = chrome.js("filmStart()")
        beats, spans = spans_of(chrome)
        part = chosen(scenes, spans)
        marks = [end-.05 for _, start, end in beats if not part or part[0] <= start < part[1]]
        if not part:
            marks.append(info["total"]+1)       # The closing card, with the open questions.
        for n, mark in enumerate(marks):
            # Two frames, so that transitions have started and then finished.
            chrome.js(f"filmFrame({info['opening']+mark-1});filmFrame({info['opening']+mark-.99});filmFrame({info['opening']+mark})")
            (folder/f"{n:05d}.jpg").write_bytes(chrome.settled())
    finally:
        chrome.close()
    columns = 2 if len(marks) < 7 else 3
    subprocess.run([ffmpeg, "-v", "error", "-i", str(folder/"%05d.jpg"), "-frames:v", "1", "-update", "1", "-vf",
                    f"scale=800:-1,tile={columns}x{-(-len(marks)//columns)}:padding=8:color=0x333333", str(folder/"sheet.png")], check=True)
    shutil.copyfile(folder/"sheet.png", out)
    print(f"Created {out} · {len(marks)} pictures")


def video(exe, ffmpeg, page, out, folder, scenes):
    first = Chrome(exe, page)
    try:
        info = first.js("filmStart()")
        audio = first.js("track.src||''")
        _, spans = spans_of(first)
        part = chosen(scenes, spans)
        start, end = (part[0]+info["opening"], part[1]+info["opening"]) if part else (0, info["opening"]+info["total"]+info["closing"])
    except BaseException:
        first.close()
        raise
    count = round((end-start)*FPS)
    workers = max(1, min(4, (os.cpu_count() or 2)//2, count//90))
    size, stop, done = -(-count//workers), threading.Event(), [0]*workers

    def film(k):
        """Each worker films a stretch, warming up shortly before it."""
        chrome = first if not k else Chrome(exe, page)
        try:
            if k:
                chrome.js("filmStart()")
            shot, still = None, False
            begin = k*size
            for n in range(max(0, begin-FPS), min(count, begin+size)):
                if stop.is_set():
                    return
                busy = chrome.js(f"filmFrame({start+n/FPS:.5f})")
                if n < begin:
                    continue
                if shot is None or busy or not still:
                    shot = folder/f"{n:06d}.jpg"
                    shot.write_bytes(chrome.shot())
                else:
                    os.link(shot, folder/f"{n:06d}.jpg")
                still = not busy
                done[k] += 1
                if not k and n % 150 == 0:
                    print(f"Filming {100*sum(done)//count}%", file=sys.stderr)
        except BaseException:
            stop.set()
            raise
        finally:
            chrome.close()

    if not audio:
        print("The film will be silent, because this page uses the voice of the browser. Render with Kokoro to record one")
    print(f"Filming {count} frames with {workers} windows", file=sys.stderr)
    with ThreadPoolExecutor(workers) as pool:
        jobs = [pool.submit(film, k) for k in range(workers)]
        try:
            for job in jobs:
                job.result()
        except BaseException:
            stop.set()
            raise
    seconds = count/FPS
    command = [ffmpeg, "-v", "error", "-framerate", str(FPS), "-i", str(folder/"%06d.jpg")]
    if audio:
        head, _, body = audio.partition(",")
        sound = folder/("speech.wav" if "wav" in head else "speech.mp3")
        sound.write_bytes(base64.b64decode(body))
        lead = max(0, info["opening"]-start)
        command += ["-ss", f"{max(0, start-info['opening']):.4f}", "-i", str(sound), "-af", f"adelay={int(lead*1000)}:all=1,apad",
                    "-c:a", "aac", "-b:a", "112k", "-ac", "1", "-ar", "48000"]
    command += ["-t", f"{seconds:.4f}", "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
                "-vf", "scale=out_color_matrix=bt709:out_range=tv", "-colorspace", "bt709", "-color_primaries", "bt709",
                "-color_trc", "bt709", "-movflags", "+faststart", "-f", "mp4", str(folder/"film.mp4")]
    subprocess.run(command, check=True)
    shutil.copyfile(folder/"film.mp4", out)
    megabytes = out.stat().st_size/1e6
    print(f"Created {out} · {int(seconds)//60}:{int(seconds)%60:02d} · {megabytes:.1f} MB · 1920x1080" + ("" if part else " · with the opening and closing cards"))
    if megabytes > 10:
        print("Warning: GitHub accepts videos up to 10 MB on free plans. Try --scenes 1-2")
