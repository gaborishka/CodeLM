"""Compile an English CodeLM walkthrough or configure a narration profile."""
import argparse
import os
import shutil
import subprocess
import venv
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
        check_detail(scene["detail"], [b.get("target") for b in scene["beats"]])
    if sum(key in scene for key in ("tickets", "code", "link", "funnel")) != 1:
        raise ValueError("Show exactly one visual per scene")
    targets = None
    if "link" in scene or "funnel" in scene:
        targets = behavior(scene)
    elif "tickets" in scene:
        ticket = sequence(scene, "tickets")
        if len(ticket) != 3 or not all(isinstance(x, str) and 0 < len(x) <= 8 for x in ticket):
            raise ValueError("Expected three short ticket labels")
    else:
        check(scene, "code source")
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
    if re.search(r"[\u0400-\u052f]", json.dumps(data, ensure_ascii=False)):
        raise ValueError("Use English text and select a different verbatim source excerpt")
    checks = data.get("checks")
    if not isinstance(checks, list) or len(checks) > 3:
        raise ValueError("Expected checks with up to three open points for the reviewer")
    for item in checks:
        check(item, "kind ask why")
        excerpt(item)
        if item["kind"] not in ("assumption", "gap", "untested"):
            raise ValueError("Choose assumption, gap or untested for each check")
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("story", nargs="?", help="Story JSON or configure")
    parser.add_argument("output", nargs="?", help="New HTML file")
    parser.add_argument("--provider", choices=speech.DEFAULTS)
    parser.add_argument("--voice", help="Kokoro name, system name, or ElevenLabs voice ID")
    parser.add_argument("--speed", type=float)
    parser.add_argument("--list-voices", action="store_true")
    parser.add_argument("--show-config", action="store_true")
    args = parser.parse_args()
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
    if not args.story or not args.output:
        parser.error("Specify story.json review.html or configure")
    data = json.loads(Path(args.story).read_text(encoding="utf8"))
    validate(data)
    profile = speech.settings(args.provider, args.voice, args.speed)
    path = Path(args.output)
    if path.exists() or path.is_symlink():
        raise ValueError("Choose a new output filename")
    if not path.parent.is_dir():
        raise ValueError("Output folder does not exist")
    if profile["provider"] == "kokoro":
        ensure_runtime()
    track = speech.narration(data, profile)
    result = assemble(data, track)
    with path.open("x", encoding="utf8") as out:
        out.write(result)
    print(f"Created {path} with {profile['provider']} / {profile['voice']}")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, RuntimeError, subprocess.CalledProcessError, EOFError) as exc:
        sys.exit(f"CodeLM: {exc}")
