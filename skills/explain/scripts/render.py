"""Compile an English CodeLM walkthrough, film it, or configure narration.

render.py story.json [page.html]        make a page (without a name it goes to the library)
render.py check story.json              find mistakes and list every claim beside its proof
render.py capture run.json -- COMMAND   run a probe and keep the states it prints
render.py film page.html film.mp4       export the page as a video, or .png for a contact sheet
render.py library [page.html ...]       list saved pages and which excerpts went stale
render.py configure                     choose a voice
"""
import argparse
import hashlib
import os
import shutil
import subprocess
import venv
import evidence
import flow
import narration as speech
import json
import re
import sys
from pathlib import Path


def check(obj, keys):
    if not isinstance(obj, dict):
        raise ValueError("Expected an object")
    for key in keys.split():
        if not isinstance(obj.get(key), str) or not obj[key].strip():
            raise ValueError(f"Missing text in {key}")


def sequence(obj, key):
    items = obj.get(key)
    if not isinstance(items, list) or not items:
        raise ValueError(f"Expected nonempty {key}")
    return items


def excerpt(obj):
    """Check a source excerpt and its optional highlighted substring."""
    check(obj, "source code")
    evidence.refuse_secrets(obj["source"], obj["code"])
    if "target" in obj:
        check(obj, "target")
        if "\n" in obj["target"] or obj["code"].count(obj["target"]) != 1:
            raise ValueError(f"Expected one exact occurrence of {obj['target']!r}")


def behavior(scene):
    """Check a link or funnel scene and return the targets its beats may use."""
    if "link" in scene:
        link = scene["link"]
        check(link, "result note")
        if link["result"] not in ("match", "broken", "warning"):
            raise ValueError("Choose match, broken or warning for a link")
        for side in ("left", "right"):
            check(link.get(side), "label name tag")
            if any(len(link[side][key]) > 28 for key in ("label", "name", "tag")):
                raise ValueError("Use up to 28 characters per link label")
        if len(link["note"]) > 28:
            raise ValueError("Use up to 28 characters in a link note")
        if "swap" in link:
            check(link, "swap")
        if not any(b.get("target") == "link" for b in sequence(scene, "beats") if isinstance(b, dict)):
            raise ValueError("Point one beat at the link to show its result")
        return {"left", "right", "link"} | ({"swap"} if "swap" in link else set())
    steps = sequence(scene, "funnel")
    for step in steps:
        check(step, "label")
        if type(step.get("count")) is not int:
            raise ValueError("Expected a whole number in each funnel step")
    counts = [step["count"] for step in steps]
    if not 2 <= len(counts) <= 4 or counts[0] > 200 or counts[-1] < 0 or any(a <= b for a, b in zip(counts, counts[1:])):
        raise ValueError("Use 2-4 shrinking funnel steps, starting at 200 or fewer")
    return {str(n + 1) for n in range(len(steps))}


LINES = dict(scene=6, pane=40, check=12)
KINDS = ("assumption", "gap", "untested", "docs")
SHORT, LONG = 150, 360  # Seconds: a warning, then a refusal.


def fill_detail(detail, repo):
    """Quote the panes that point at files."""
    if not isinstance(detail, dict) or not isinstance(detail.get("panes"), list):
        return detail
    return dict(detail, panes=[quote(pane, "pane", repo) if isinstance(pane, dict) else pane for pane in detail["panes"]])


def quote(item, kind, repo):
    if "at" not in item:
        return item
    if repo is None:
        raise ValueError("at needs the Git repository. Run this inside it, or pass --repo")
    return repo.fill(item, LINES[kind])


def load_run(name, folder):
    path = folder/name
    if not path.is_file():
        raise ValueError(f"There is no {name} beside the story. Create it with render.py capture")
    try:
        run = json.loads(path.read_text(encoding="utf8"))
    except ValueError:
        run = None
    if not isinstance(run, dict) or not isinstance(run.get("states"), dict) or "commit" not in run or "dirty" not in run:
        raise ValueError(f"{name} was not made by render.py capture")
    return run


def compile_story(story, folder, repo):
    """Copy the quoted code and captured states into the story. Reports every problem at once."""
    if not isinstance(story, dict):
        raise ValueError("Expected an object")
    data, problems = dict(story, lang=story.get("lang", "en-US")), []
    scenes, stations, command, cited = [], None, None, set()

    def note(where, exc):
        problems.extend(f"{where}: {line}" for line in str(exc).split("\n"))

    raw = story.get("scenes") if isinstance(story.get("scenes"), list) else []
    if sum("flow" in s for s in raw if isinstance(s, dict)) > 1:
        note("Story", "use one flow. Show other paths with code scenes")
    for n, scene in enumerate(raw, 1):
        try:
            if not isinstance(scene, dict):
                raise ValueError("Expected an object")
            if "flow" in scene:
                name = scene["flow"].get("run") if isinstance(scene["flow"], dict) else None
                run = load_run(name, folder) if name else None
                scene = flow.compile_scene(scene, run, repo)
                stations, command = scene, run and run["command"]
            elif scene.get("recap"):
                if not stations:
                    if any("flow" in x for x in raw[:n-1] if isinstance(x, dict)):
                        continue        # The flow itself has already been reported.
                    raise ValueError("recap needs a flow scene before it")
                stages = stations["flow"]
                scene = dict(scene, recap=[{k: s[k] for k in ("name", "does", "source")} for s in stages],
                             detail=dict(panes=[dict(beat["detail"]["panes"][0], label=s["name"], **{"from": str(k)})
                                                for k, (s, beat) in enumerate(zip(stages, stations["beats"]), 1)]))
            else:
                scene = quote({k: v for k, v in scene.items() if k != "detail"}, "scene", repo)
                if "detail" in raw[n-1]:
                    scene["detail"] = fill_detail(raw[n-1]["detail"], repo)
        except ValueError as exc:
            note(f"Scene {n}", exc)
        scenes.append(scene)
    data["scenes"] = scenes
    checks = []
    for n, item in enumerate(story.get("checks") if isinstance(story.get("checks"), list) else [], 1):
        try:
            item = quote(item, "check", repo) if isinstance(item, dict) else item
        except ValueError as exc:
            note(f"Check {n}", exc)
        checks.append(item)
    if "checks" in story:
        data["checks"] = checks
    data["system"] = "compare" not in story and "revision" not in story
    for item in excerpts(data):
        if "at" in item:
            cited.add(evidence.path_of(item["at"]))
    if repo and "revision" not in story:
        data["revision"] = repo.revision()
    if "evidence" not in story and command:
        data["evidence"] = f"Captured with: {command}"
    changed = repo.changed() if repo else []
    if changed:
        data["scope"] = dict(total=len(changed), rest=[name for name in changed if name not in cited])
    if (data["system"] or data.get("scope", {}).get("rest")) and not story.get("omits"):
        rest = data.get("scope", {}).get("rest", [])
        note("Story", 'say in "omits" what this walkthrough leaves out' + (f". Not shown: {', '.join(rest[:12])}" if rest else ""))
    if "omits" in story and (not isinstance(story["omits"], str) or not 0 < len(story["omits"].strip()) <= 160):
        note("Story", "omits is one sentence of up to 160 characters")
    if problems:
        raise ValueError("\n".join(problems))
    return data


def excerpts(data):
    """Every piece of quoted code in a compiled story."""
    for scene in data["scenes"]:
        for item in [scene, *[x for b in [scene, *scene.get("beats", [])] for x in ((b.get("detail") or {}).get("panes") if isinstance(b, dict) and isinstance(b.get("detail"), dict) else None) or []]]:
            if isinstance(item, dict) and "code" in item:
                yield item
    yield from (c for c in data.get("checks", []) if isinstance(c, dict) and "code" in c)


def own_words(value):
    """Text the author wrote, without quoted code or captured values."""
    if isinstance(value, dict):
        for key, item in value.items():
            if key not in ("code", "source", "at", "target", "follow", "rows", "revision", "scope", "narration", "evidence", "name"):
                yield from own_words(item)
    elif isinstance(value, list):
        for item in value:
            yield from own_words(item)
    elif isinstance(value, str):
        yield value


def check_detail(detail, targets=()):
    if not isinstance(detail, dict):
        raise ValueError("Expected a detail object")
    if "why" in detail:
        check(detail, "why")
    for pane in sequence(detail, "panes"):
        check(pane, "label")
        if "from" in pane and pane["from"] not in targets:
            raise ValueError("Set from to one of the scene's beat targets")
        excerpt(pane)


def check_scene(scene):
    check(scene, "title")
    if "detail" in scene:
        check_detail(scene["detail"], [str(n+1) for n in range(9)] if "recap" in scene else
                     [b.get("target") for b in sequence(scene, "beats")])
    if sum(key in scene for key in ("tickets", "code", "link", "funnel", "flow", "recap")) != 1:
        raise ValueError("Show exactly one visual per scene")
    targets = None
    if "link" in scene or "funnel" in scene:
        targets = behavior(scene)
    elif "flow" in scene:
        for beat in scene["beats"]:
            check(beat, "say target")
        return              # flow.py has already checked the stages against each other.
    elif "recap" in scene:
        targets = {str(n+1) for n in range(len(scene["recap"]))}
    elif "tickets" in scene:
        ticket = sequence(scene, "tickets")
        if len(ticket) != 3 or not all(isinstance(x, str) and 0 < len(x) <= 8 for x in ticket):
            raise ValueError("Expected three short ticket labels")
    else:
        excerpt({key: scene.get(key) for key in ("code", "source")})
    for beat in sequence(scene, "beats"):
        check(beat, "say target")
        if "spoken" in beat:
            check(beat, "spoken")
        target = beat["target"]
        if targets is not None:
            if target not in targets:
                raise ValueError(f"Unknown target {target!r} in this scene")
        elif "tickets" in scene:
            if target not in ("1", "2"):
                raise ValueError("Invalid ticket")
        elif "\n" in target or scene["code"].count(target) != 1:
            raise ValueError(f"Expected one exact occurrence of {target!r}")


def validate(data):
    check(data, "title revision evidence lang")
    if not re.fullmatch(r"en(?:-[A-Z]{2})?", data["lang"]):
        raise ValueError("Choose an English locale, for example en-US")
    if any(re.search(r"[\u0400-\u052f]", text) for text in own_words(data)):
        raise ValueError("Write titles, captions and notes in English. Quoted code may stay as it is")
    checks = data.get("checks")
    if not isinstance(checks, list) or len(checks) > 3:
        raise ValueError("Expected checks with up to three open points for the reviewer")
    for item in checks:
        check(item, "kind ask why")
        excerpt(item)
        if item["kind"] not in KINDS:
            raise ValueError("Choose assumption, gap, untested or docs for each check")
        if "url" in item:
            check(item, "url")
            if not item["url"].startswith("https://"):
                raise ValueError("Use an https link in checks")
    problems = []
    for n, scene in enumerate(sequence(data, "scenes"), 1):
        try:
            check_scene(scene)
        except ValueError as exc:
            problems.append(f"Scene {n}: {exc}")
    if problems:
        raise ValueError("\n".join(problems))


def length(data, speed=1.0):
    """A reading estimate in seconds, close enough to plan with before recording."""
    return sum(max(beat.get("hold", 2), len(beat.get("spoken", beat["say"]).split())*.36/speed+.35)
               for scene in data["scenes"] for beat in scene["beats"])


def clock(seconds):
    return f"{int(seconds)//60}:{int(seconds)%60:02d}"


def review(data):
    """Print each sentence beside what the viewer can see, for a second reader."""
    warnings = []
    for n, scene in enumerate(data["scenes"], 1):
        print(f"\n## Scene {n}: {scene['title']}")
        for k, beat in enumerate(scene["beats"]):
            print(f"\n> {beat['say']}")
            if "flow" in scene:
                stage = scene["flow"][k]
                shown = "\n".join(stage["rows"])
                print(f"  {stage['name']}: {stage['does']} ({'captured' if stage['run'] else 'NOT RUN'}, {stage['source']})")
            elif "code" in scene:
                shown = scene["code"]
                print(f"  {scene['source']}, pointing at {beat['target']!r}")
            else:
                shown = json.dumps(next(scene[x] for x in ("link", "funnel", "tickets", "recap") if x in scene), ensure_ascii=False)
                print(f"  pointing at {beat['target']}")
            if "code" not in scene or not k:
                print("\n".join("  | "+row for row in shown.split("\n")))
            details = [scene.get("detail"), beat.get("detail")]
            proof = shown+data.get("evidence", "")+json.dumps([x for x in details if x], ensure_ascii=False)
            loose = [x for x in re.findall(r"\d+(?:[.,]\d+)*", beat["say"]) if x not in proof]
            if loose:
                warnings.append(f"Scene {n}: {', '.join(loose)} is spoken but appears nowhere in the proof")
            if len(beat["say"]) > 110:
                warnings.append(f"Scene {n}: a caption has {len(beat['say'])} characters. Aim for 100")
        for item in ([scene["detail"]] if "detail" in scene and "recap" not in scene else []):
            if item.get("why"):
                print(f"  why: {item['why']}")
            print("  behind a click: "+", ".join(f"{p['label']} ({p['source']})" for p in item["panes"]))
        if "code" in scene and "at" not in scene:
            warnings.append(f"Scene {n}: typed code was not compared with a file. Use at")
        if "flow" in scene:
            probe = next((p["code"] for b in scene["beats"] for p in b["detail"]["panes"] if p["label"] == "How it was captured"), "")
            names = {Path(b["detail"]["panes"][0]["source"].split(" · ")[0]).stem for b in scene["beats"]}
            if probe and not any(name in probe for name in names):
                warnings.append(f"Scene {n}: the probe names none of {', '.join(sorted(names))}. Does it call the project's own code?")
    for n, item in enumerate(data["checks"], 1):
        print(f"\n## Check {n} ({item['kind']}): {item['ask']}\n  {item['why']}\n  {item['source']}")
        print("\n".join("  | "+row for row in item["code"].split("\n")))
    if data.get("omits"):
        print(f"\nLeft out: {data['omits']}")
    if data.get("scope"):
        rest = data["scope"]["rest"]
        print(f"\nShown: {data['scope']['total']-len(rest)} of {data['scope']['total']} changed files. Not shown: {', '.join(rest) or 'none'}")
    seconds = length(data, 1.1)
    print(f"\nAbout {clock(seconds)} in {len(data['scenes'])} scenes")
    if seconds > SHORT:
        warnings.append(f"About {clock(seconds)} is long. Most walkthroughs work better under {clock(SHORT)}")
    for text in warnings:
        print("Warning: "+text)


def assemble(data, track):
    template = Path(__file__).resolve().parents[1] / "assets/player.html"
    payload = dict(data, narration=track)
    return template.read_text(encoding="utf8").replace(
        "__STORY__", json.dumps(payload).replace("<", "\\u003c")
    )


def ensure_runtime():
    """Install only in a user-owned virtual environment, on first local render."""
    if not (3, 10) <= sys.version_info[:2] <= (3, 13):
        # The system python3 is often too old, while a usable one is installed next to it.
        for minor in (13, 12, 11, 10):
            other = shutil.which(f"python3.{minor}")
            if other:
                os.execv(other, [other, "-B", str(Path(__file__).resolve()), *sys.argv[1:]])
        raise ValueError("Install Python 3.10–3.13 for Kokoro, or pass --provider system")
    root = speech.HOME / "runtime" / ("kokoro-0.6.1-py%d.%d" % sys.version_info[:2])
    exe = root / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    ready = root / ".ready"
    if Path(sys.prefix).resolve() == root.resolve():
        return
    if not ready.is_file() or not exe.is_file():
        print("Setting up Kokoro in " + str(root), file=sys.stderr)
        venv.create(root, with_pip=True)
        subprocess.run([str(exe), "-m", "pip", "install", "--disable-pip-version-check",
                        "kokoro-onnx==0.6.1", "imageio-ffmpeg==0.6.0"], check=True)
        ready.touch()
    os.execv(str(exe), [str(exe), "-B", str(Path(__file__).resolve()), *sys.argv[1:]])


def shelf(repo):
    """A folder per project, shared by its worktrees."""
    mark = hashlib.sha256(str(repo.common).encode()).hexdigest()[:4]
    return speech.HOME/"library"/f"{repo.name}-{mark}"


def shelve(data, args, repo):
    """Choose a new name in the library and keep the story beside the page."""
    if repo is None:
        raise ValueError("Name an output file. The library needs a Git repository")
    folder = shelf(repo)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    slug = "-".join(re.findall(r"[a-z0-9]+", data["title"].lower()))[:50] or "walkthrough"
    stem = name = f"{slug}-{(repo.commit or 'new')[:7]}"
    n = 1
    while (folder/f"{name}.html").exists():
        n += 1
        name = f"{stem}-{n}"
    return folder/f"{name}.html"


def keep_story(page, story, folder):
    """The next agent edits this copy instead of starting again."""
    story = json.loads(json.dumps(story))
    for scene in story["scenes"]:
        if isinstance(scene.get("flow"), dict) and scene["flow"].get("run"):
            shutil.copyfile(folder/scene["flow"]["run"], page.with_suffix(".run.json"))
            scene["flow"]["run"] = page.with_suffix(".run.json").name
    page.with_suffix(".json").write_text(json.dumps(story, ensure_ascii=False, indent=1)+"\n", encoding="utf8")


def page_data(path):
    """Read the story back from a finished page."""
    line = next((x for x in Path(path).read_text(encoding="utf8").split("\n") if x.startswith("const data=")), None)
    if not line:
        raise ValueError(f"{path} is not a CodeLM page")
    return json.loads(line[len("const data="):])


def library(names, repo):
    """Say which saved pages still match the code."""
    pages = [Path(x) for x in names] if names else sorted(shelf(repo).glob("*.html"), key=lambda p: -p.stat().st_mtime) if repo else []
    pages = [q for p in pages for q in (sorted(p.glob("*.html")) if p.is_dir() else [p])]
    if not pages:
        print("No saved walkthroughs for this project yet")
        return
    for path in pages:
        data = page_data(path)
        items = [x for x in excerpts(data) if "at" in x]
        print(f"{data['title']} · {data['revision']}\n  {path}")
        if not items or repo is None:
            print("  Its excerpts cannot be compared with files here")
            continue
        states = {}
        for item in items:
            states.setdefault(item["at"], evidence.drift(item, repo))
        loose = {at: state for at, state in states.items() if state != "same"}
        broken = sum(not state.startswith("moved") for state in loose.values())
        print(f"  {len(states)-len(loose)} of {len(states)} excerpts are unchanged" + ("" if loose else ". Still current"))
        for at, state in loose.items():
            print(f"  {at}: {state}")
        if broken:
            print("  Rewrite the scenes that use the changed excerpts, then render again")


def configure(args):
    if not any(x is not None for x in [args.provider, args.voice, args.speed]):
        previous = speech.settings()
        print("1. Kokoro (local)   2. System (browser)   3. ElevenLabs (paid API)")
        choice = input(f"Provider [{previous['provider']}]: ").strip().lower()
        args.provider = {"1": "kokoro", "2": "system", "3": "elevenlabs"}.get(
            choice, choice or previous["provider"])
        if args.provider not in speech.DEFAULTS:
            raise ValueError("Choose 1, 2 or 3")
        if args.provider == "kokoro":
            print("English voices:", ", ".join(speech.VOICES))
        elif args.provider == "elevenlabs":
            print("This sends spoken lines to ElevenLabs and consumes credits.")
            print("Enter a voice ID only. Use ELEVENLABS_API_KEY for authentication.")
        else:
            print("Choose auto or enter a local English browser voice name.")
        try:
            profile = speech.settings(args.provider)
        except ValueError:
            profile = dict(voice=speech.DEFAULTS[args.provider], speed=speech.SPEED)
        args.voice = input(f"Voice [{profile['voice']}]: ").strip() or profile['voice']
        args.speed = float(input(f"Speed 0.7–1.2 [{profile['speed']}]: ").strip() or profile['speed'])
    profile = speech.settings(args.provider, args.voice, args.speed, save=True)
    print(f"Saved {speech.CONFIG}")
    print(json.dumps(profile, indent=2))


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("story", nargs="?", help="Story JSON, or one of the commands above")
    parser.add_argument("output", nargs="*", help="New HTML file")
    parser.add_argument("--provider", choices=speech.DEFAULTS)
    parser.add_argument("--voice", help="Kokoro name, system name, or ElevenLabs voice ID")
    parser.add_argument("--speed", type=float)
    parser.add_argument("--repo", default=".", help="The repository being explained, when it is not the current folder")
    parser.add_argument("--probe", help="capture: the probe file, when it is not part of the command")
    parser.add_argument("--scenes", help="film: only these scenes, for example 1-2")
    parser.add_argument("--list-voices", action="store_true")
    parser.add_argument("--show-config", action="store_true")
    command = []
    if argv and argv[0] == "capture" and "--" in argv:
        command = argv[argv.index("--")+1:]
        argv = argv[:argv.index("--")]
    args = parser.parse_args(argv)
    if args.list_voices:
        print("Kokoro:", ", ".join(speech.VOICES))
        print("System: auto or an English voice installed in your browser")
        print("ElevenLabs: a voice ID available to your account")
        return
    if args.show_config:
        print(json.dumps(speech.settings(), indent=2))
        return
    if args.story == "configure" and not args.output:
        configure(args)
        return
    if args.story == "capture":
        if len(args.output) != 1:
            parser.error("Use capture run.json -- COMMAND")
        record = evidence.capture(args.output[0], command, args.probe, evidence.Repo(args.repo))
        for name, body in record["states"].items():
            lines = body.split("\n")
            print(f"{name}: {len(lines)} rows, up to {max(map(len, lines))} columns")
        print(f"Wrote {args.output[0]}. The picture holds {flow.TALL} rows of {flow.WIDE} columns")
        return
    if args.story == "film":
        if len(args.output) != 2:
            parser.error("Use film page.html film.mp4")
        import film
        film.export(args.output[0], args.output[1], args.scenes)
        return
    try:
        plain = evidence.Repo(args.repo)
    except (ValueError, OSError) as exc:
        if args.repo != ".":
            raise ValueError(str(exc)) from None
        plain = None
    if args.story == "library":
        library(args.output, plain)
        return
    checking = args.story == "check"
    if checking:
        args.story, args.output = (args.output or [None])[0], args.output[1:]
    if not args.story or len(args.output) > 1:
        parser.error("Specify story.json, check, capture, film, library or configure")
    source = Path(args.story)
    story = json.loads(source.read_text(encoding="utf8"))
    repo = evidence.Repo(args.repo, story["compare"]) if plain and isinstance(story, dict) and story.get("compare") else plain
    data = compile_story(story, source.resolve().parent, repo)
    validate(data)
    if length(data, 1.2) > LONG:
        raise ValueError(f"This would run about {clock(length(data, 1.2))}. The limit is {clock(LONG)}")
    if checking:
        review(data)
        return
    profile = speech.settings(args.provider, args.voice, args.speed)
    if args.output:
        path = Path(args.output[0])
        if path.exists() or path.is_symlink():
            raise ValueError("Choose a new output filename")
        if not path.parent.is_dir():
            raise ValueError("Output folder does not exist")
    else:
        path = shelve(data, args, repo)
    if profile["provider"] == "kokoro":
        ensure_runtime()
    track = speech.narration(data, profile)
    result = assemble(data, track)
    with path.open("x", encoding="utf8") as out:
        out.write(result)
    if not args.output:
        keep_story(path, story, source.resolve().parent)
    seconds = track["times"][-1] if "times" in track else length(data, profile["speed"])
    print(f"Created {path} · {clock(seconds)} · {profile['provider']} / {profile['voice']}")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, RuntimeError, subprocess.CalledProcessError, EOFError) as exc:
        sys.exit(f"CodeLM: {exc}")
