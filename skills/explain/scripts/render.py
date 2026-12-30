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
import board
import evidence
import flow
import narration as speech
import usage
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
        pointed(obj["target"], obj)


def pointed(target, obj):
    """The cursor needs one place to go."""
    if "\n" in target or obj["code"].count(target) != 1:
        raise ValueError("a target is part of one line" if "\n" in target else
                         evidence.explain_count(target, obj.get("at", obj["source"]), obj["code"]))


def known(obj, names, what):
    extra = sorted(set(obj)-set(names.split())) if isinstance(obj, dict) else []
    if extra:
        raise ValueError(f"unknown field {extra[0]!r} in {what}. Use {names.replace(' ', ', ')}")


def behavior(scene):
    """Check a link or funnel scene and return the targets its beats may use."""
    if "link" in scene:
        link = scene["link"]
        check(link, "result note")
        known(link, "result note left right swap", "a link")
        for side in ("left", "right"):
            known(link.get(side), "label name tag", f"the {side} side of a link")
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
        known(step, "label count", "a funnel step")
        if type(step.get("count")) is not int:
            raise ValueError("Expected a whole number in each funnel step")
    counts = [step["count"] for step in steps]
    if not 2 <= len(counts) <= 4 or counts[0] > 200 or counts[-1] < 0 or any(a <= b for a, b in zip(counts, counts[1:])):
        raise ValueError("Use 2-4 shrinking funnel steps, starting at 200 or fewer")
    return {str(n + 1) for n in range(len(steps))}


LINES = dict(scene=6, pane=40, check=12)
KINDS = ("assumption", "gap", "untested", "docs")
SHORT, LONG = 150, 360  # Seconds: a warning, then a refusal.
WIDE = 66               # Columns that fit before the code is drawn smaller.


def fill_detail(detail, repo, wrong=None):
    """Quote the panes that point at files. Problems go to the list when there is one."""
    shape(detail, "detail")
    panes = []
    for pane in sequence(detail, "panes"):
        try:
            shape(pane, "pane")
            pane = quote(pane, "pane", repo)
        except ValueError as exc:
            if wrong is None:
                raise
            wrong.append(f"{pane.get('label', 'pane')}: {exc}" if isinstance(pane, dict) else str(exc))
        panes.append(pane)
    return dict(detail, panes=panes)


def quote(item, kind, repo):
    if "at" not in item:
        return item
    if repo is None:
        raise ValueError("at needs the Git repository. Run this inside it, or pass --repo")
    return repo.fill(item, LINES[kind])


def load_run(name, folder):
    if not isinstance(name, str):
        raise ValueError("run is the name of a capture beside the story")
    path = folder/name
    if not path.is_file():
        raise ValueError(f"There is no {name} beside the story. Create it with render.py capture")
    try:
        run = json.loads(path.read_text(encoding="utf8"))
    except ValueError:
        run = None
    if not evidence.valid_run(run):
        raise ValueError(f"{name} was not made by render.py capture")
    return run


FIELDS = dict(
    story="title lang compare revision evidence omits system checks scenes",
    scene="title at source code flow board recap link funnel tickets resolved beats detail",
    beat="target say spoken do detail", detail="why panes", pane="label at source code target from",
    check="kind ask why at source code target url")


def shape(item, kind):
    """Refuse wrong types and misspelled names, which would otherwise make proof disappear."""
    if not isinstance(item, dict):
        raise ValueError(f"Expected an object for each {kind}" if kind != "story" else "Expected an object")
    extra = sorted(set(item)-set(FIELDS[kind].split()))
    if extra:
        raise ValueError(f"unknown field {extra[0]!r} in a {kind}. Use {FIELDS[kind].replace(' ', ', ')}")


def shapes(scene):
    shape(scene, "scene")
    if "at" in scene and any(key in scene for key in ("flow", "board", "recap", "link", "funnel", "tickets")):
        raise ValueError("show exactly one visual per scene. Put the code of this picture in detail")
    beats = scene.get("beats", [])
    if not isinstance(beats, list):
        raise ValueError("beats is a list")
    for beat in beats:
        shape(beat, "beat")
        if "do" in beat and "board" not in scene:
            raise ValueError("do belongs to the beats of a board")
    for detail in [x["detail"] for x in [scene, *beats] if "detail" in x]:
        shape(detail, "detail")
        for pane in sequence(detail, "panes"):
            shape(pane, "pane")


def compile_story(story, folder, repo, notes=None):
    """Copy the quoted code and captured states into the story. Reports the problems together."""
    if not isinstance(story, dict):
        raise ValueError("Expected an object")
    data, problems, failed = dict(story, lang=story.get("lang", "en-US")), [], set()
    scenes, stations, command = [], None, None

    def note(where, exc):
        failed.add(where)
        problems.extend(f"{where}: {line}" for line in str(exc).split("\n"))

    try:
        shape(story, "story")
    except ValueError as exc:
        note("Story", exc)
    def later(run):
        """Files that changed since the run may have changed what it would print."""
        found = [x for x in evidence.touched(run, repo) if (repo.root/x).resolve().parent != folder] if run and repo and notes is not None else []
        text = f"{listed(found, 5)} changed after the capture. No picture quotes them. Capture again if the probe uses them"
        if found and text not in notes:
            notes.append(text)

    raw = story.get("scenes") if isinstance(story.get("scenes"), list) else []
    if sum("flow" in s for s in raw if isinstance(s, dict)) > 1:
        note("Story", "use one flow. Show other paths with a board")
    for n, scene in enumerate(raw, 1):
        try:
            shapes(scene)
            if "flow" in scene:
                name = scene["flow"].get("run") if isinstance(scene["flow"], dict) else None
                run = load_run(name, folder) if name else None
                scene = flow.compile_scene(scene, run, repo)
                stations, command = scene, run and run["command"]
                later(run)
            elif "board" in scene:
                name = scene["board"].get("run") if isinstance(scene["board"], dict) else None
                run = load_run(name, folder) if name else None
                scene = dict(scene, beats=[dict(beat, detail=fill_detail(beat["detail"], repo)) if "detail" in beat else beat
                                           for beat in scene.get("beats", [])])
                scene = board.compile_scene(scene, folder, run, repo, fill_detail(scene["detail"], repo) if "detail" in scene else None)
                command = command or run and run["command"]
                later(run)
            elif scene.get("recap"):
                if not stations:
                    if any("flow" in x for x in raw[:n-1] if isinstance(x, dict)):
                        failed.add(f"Scene {n}")
                        continue        # The flow itself has already been reported.
                    raise ValueError("recap needs a flow scene before it")
                if "detail" in scene:
                    raise ValueError("a recap opens the code of its stages. Put detail on a beat")
                scene = dict(scene, beats=[dict(beat, detail=fill_detail(beat["detail"], repo)) if "detail" in beat else beat
                                           for beat in scene.get("beats", [])])
                stages = stations["flow"]
                scene = dict(scene, recap=[{k: s[k] for k in ("name", "does", "source")} for s in stages],
                             detail=dict(panes=[dict(beat["detail"]["panes"][0], label=s["name"], **{"from": str(k)})
                                                for k, (s, beat) in enumerate(zip(stages, stations["beats"]), 1)]))
            else:
                scene, wrong = dict(scene), []
                try:
                    scene = quote(scene, "scene", repo)
                except ValueError as exc:
                    wrong.append(str(exc))
                if "detail" in scene:
                    scene["detail"] = fill_detail(scene["detail"], repo, wrong)
                scene["beats"] = [dict(beat, detail=fill_detail(beat["detail"], repo, wrong)) if "detail" in beat else beat
                                  for beat in scene.get("beats", [])]
                if wrong:
                    raise ValueError("\n".join(wrong))
        except ValueError as exc:
            note(f"Scene {n}", exc)
        scenes.append(scene)
    data["scenes"] = scenes
    checks = []
    for n, item in enumerate(story.get("checks") if isinstance(story.get("checks"), list) else [], 1):
        try:
            shape(item, "check")
            item = quote(item, "check", repo)
        except ValueError as exc:
            note(f"Check {n}", exc)
        checks.append(item)
    if isinstance(story.get("checks"), list):
        data["checks"] = checks
    # Outside Git there is no compare, so the author says when the story is about a system.
    data["system"] = story.get("system", "compare" not in story and "revision" not in story)
    if type(data["system"]) is not bool:
        note("Story", "system is true or false")
    if repo and "revision" not in story:
        data["revision"] = repo.revision()
    if "evidence" not in story and command:
        data["evidence"] = f"Captured with: {command}"
    changed = repo.changed() if repo else []
    if changed and not failed:
        # Only what a scene shows counts. A closing question is not an explanation.
        cited = {evidence.path_of(item["at"]) for item in excerpts(dict(data, checks=[])) if "at" in item}
        data["scope"] = dict(total=len(changed), rest=[name for name in changed if name not in cited])
    if repo and not failed:
        for item in excerpts(data):
            if "at" not in item and item.get("label") not in flow.LABELS:
                item["typed"] = True        # The page says so too, because nothing compared this code with a file.
            if "at" in item and "url" not in item and repo.link(item["at"]):
                item["url"] = repo.link(item["at"])
    rest = data.get("scope", {}).get("rest", [])
    if (data["system"] or rest) and not story.get("omits"):
        note("Story", 'say in "omits" what this walkthrough leaves out' + (f". Not shown: {listed(rest)}" if rest else ""))
    if "omits" in story and (not isinstance(story["omits"], str) or not 0 < len(story["omits"].strip()) <= 160):
        note("Story", "omits is one sentence of up to 160 characters")
    if problems:
        flows = any(f"Scene {n}" in failed for n, s in enumerate(raw, 1) if isinstance(s, dict) and "flow" in s)
        problems += [x for x in mistakes(dict(data, evidence=data.get("evidence", "-")) if flows else data, failed) if x not in problems]
        raise ValueError("\n".join(problems))
    return data


def listed(names, most=15):
    return ", ".join(names[:most]) + (f" and {len(names)-most} more" if len(names) > most else "")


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
            if key not in ("code", "source", "at", "target", "follow", "rows", "url", "revision", "scope", "narration", "evidence", "name", "board"):
                yield from own_words(item)
    elif isinstance(value, list):
        for item in value:
            yield from own_words(item)
    elif isinstance(value, str):
        yield value


def refuse_secrets(value, where=""):
    """Look through all text of the page, and name the place in the words of the story."""
    for key, item in value.items() if isinstance(value, dict) else enumerate(value, 1) if isinstance(value, list) else []:
        refuse_secrets(item, f"{where} {key}".strip())
    if isinstance(value, str) and not value.startswith("data:image/"):
        evidence.refuse_secrets(where, value)


def check_detail(detail, targets=()):
    if not isinstance(detail, dict):
        raise ValueError("Expected a detail object")
    if "why" in detail:
        check(detail, "why")
    for pane in sequence(detail, "panes"):
        check(pane, "label")
        if "from" in pane and pane["from"] not in targets:
            raise ValueError(f"from of the pane {pane['label']!r} is a target of this scene: {listed([str(x) for x in targets])}")
        excerpt(pane)


def check_scene(scene):
    check(scene, "title")
    if "detail" in scene:
        check_detail(scene["detail"], [str(n+1) for n in range(9)] if "recap" in scene else scene["board"]["places"] if "board" in scene else
                     [b.get("target") for b in sequence(scene, "beats")])
    if sum(key in scene for key in ("tickets", "code", "link", "funnel", "flow", "board", "recap")) != 1:
        raise ValueError("Show exactly one visual per scene")
    targets = None
    if "link" in scene or "funnel" in scene:
        targets = behavior(scene)
    elif "flow" in scene:
        for beat in scene["beats"]:
            check(beat, "say target")
        return              # flow.py has already checked the stages against each other.
    elif "board" in scene:
        for beat in scene["beats"]:
            check(beat, "say")
            if "spoken" in beat:
                check(beat, "spoken")
            if "detail" in beat:
                check_detail(beat["detail"], [beat["target"]])
        return              # board.py has already checked every step.
    elif "recap" in scene:
        targets = {str(n+1) for n in range(len(scene["recap"]))}
    elif "tickets" in scene:
        ticket = sequence(scene, "tickets")
        if len(ticket) != 3 or not all(isinstance(x, str) and 0 < len(x) <= 8 for x in ticket):
            raise ValueError("Expected three short ticket labels")
        if type(scene.get("resolved", False)) is not bool:
            raise ValueError("resolved is true or false, without quotes")
    else:
        excerpt({key: scene.get(key) for key in ("code", "source")})
    for beat in sequence(scene, "beats"):
        check(beat, "say target")
        if "spoken" in beat:
            check(beat, "spoken")
        if "detail" in beat:
            check_detail(beat["detail"], [beat["target"]])
        target = beat["target"]
        if targets is not None:
            if target not in targets:
                raise ValueError(f"Unknown target {target!r} in this scene")
        elif "tickets" in scene:
            if target not in ("1", "2"):
                raise ValueError("Invalid ticket")
        else:
            pointed(target, scene)


def check_question(item):
    check(item, "kind ask why")
    excerpt(item)
    if item["kind"] not in KINDS:
        raise ValueError("Choose assumption, gap, untested or docs for each check")
    if "url" in item:
        check(item, "url")
        if not item["url"].startswith("https://"):
            raise ValueError("Use an https link in checks")


def mistakes(data, skip=()):
    """Every problem in a compiled story, except in the parts that already failed."""
    found = []

    def attempt(where, action, *args):
        try:
            if where not in skip:
                action(*args)
        except ValueError as exc:
            found.append(f"{where}: {exc}" if where else str(exc))

    def questions():
        if not isinstance(data.get("checks"), list) or len(data["checks"]) > 3:
            raise ValueError("Expected checks with up to three open points for the reviewer")

    def language():
        if not re.fullmatch(r"en(?:-[A-Z]{2})?", str(data.get("lang"))):
            raise ValueError("Choose an English locale, for example en-US")
        if any(re.search(r"[\u0400-\u052f]", text) for text in own_words(data)):
            raise ValueError("Write titles, captions and notes in English. Quoted code may stay as it is")

    for key in ("title", "revision", "evidence", "lang"):
        attempt("", check, data, key)
    attempt("", language)
    attempt("", questions)
    attempt("", refuse_secrets, data)
    attempt("", sequence, data, "scenes")
    for kind, items, action in (("Check", data.get("checks"), check_question), ("Scene", data.get("scenes"), check_scene)):
        for n, item in enumerate(items if isinstance(items, list) else [], 1):
            attempt(f"{kind} {n}", action, item)
    return found


def validate(data):
    found = mistakes(data)
    if found:
        raise ValueError("\n".join(found))


def length(data, speed=1.0):
    """A reading estimate in seconds, close enough to plan with before recording."""
    return sum(max(beat.get("hold", 2), len(beat.get("spoken", beat["say"]).split())*.38/speed+.4)
               for scene in data["scenes"] for beat in scene["beats"])


def clock(seconds):
    return f"{int(seconds)//60}:{int(seconds)%60:02d}"


def review(data):
    """Print each sentence beside what the viewer can see, for a second reader."""
    for n, scene in enumerate(data["scenes"], 1):
        print(f"\n## Scene {n}: {scene['title']}")
        known = set()
        for k, beat in enumerate(scene["beats"]):
            print(f"\n> {beat['say']}")
            if "flow" in scene:
                stage = scene["flow"][k]
                shown = "\n".join(stage["rows"])
                print(f"  {stage['name']}: {stage['does']} ({'captured' if stage['run'] else 'NOT RUN'}, {stage['source']})")
            elif "board" in scene:
                # Every step in between is a picture too.
                steps = list(dict.fromkeys([*(c["f"] for c in beat["cues"]), beat["last"]]))
                shown = "\n".join(["\nthen\n".join("\n".join(board.lines(scene["board"], f)) for f in steps), *board.quoted(scene["board"], steps, known)])
                sent = [f"{x['a']} > {x['b']}"+(f" ({x['label']})" if "label" in x else "")+(" LOST" if x.get("lost") else "") for c in beat["cues"] for x in c.get("send", [])]
                print(f"  {scene['board']['frames'][beat['last']]['proof']}"+(f", sends {'; '.join(sent)}" if sent else ""))
            elif "recap" in scene:
                stage = scene["recap"][int(beat["target"])-1]
                shown = f"{stage['name']}: {stage['does']} ({stage['source']})"
            elif "code" in scene:
                shown = scene["code"]
                print(f"  {scene['source']}, pointing at {beat['target']!r}")
            else:
                shown = json.dumps(next(scene[x] for x in ("link", "funnel", "tickets") if x in scene), ensure_ascii=False)
                print(f"  pointing at {beat['target']}")
            if any(x in scene for x in ("flow", "recap", "board")) or not k:
                print("\n".join("  | "+row for row in shown.split("\n")))
        for item in [x["detail"] for x in [scene, *scene["beats"]] if "detail" in x and "recap" not in scene and "flow" not in scene]:
            if item.get("why"):
                print(f"  why: {item['why']}")
            for pane in item["panes"]:
                rows = [x.strip() for x in pane["code"].split("\n") if x.strip()]
                seen = next((x for x in rows if pane["target"].split("\n")[0] in x), None) if pane.get("target") else None
                print(f"  behind a click: {pane['label']} ({pane['source']})")
                print("\n".join("  : "+x for x in dict.fromkeys(filter(None, [rows[0], seen, rows[-1]]))))
    for n, item in enumerate(data["checks"], 1):
        print(f"\n## Check {n} ({item['kind']}): {item['ask']}\n  {item['why']}\n  {item['source']}")
        print("\n".join("  | "+row for row in item["code"].split("\n")))
    if data.get("omits"):
        print(f"\nLeft out: {data['omits']}")
    if data.get("scope"):
        rest = data["scope"]["rest"]
        print(f"\nShown: {data['scope']['total']-len(rest)} of {data['scope']['total']} changed files. Not shown: {listed(rest) or 'none'}")
    seconds = length(data, 1.1)
    print(f"\nAbout {clock(seconds)} in {len(data['scenes'])} scenes")


NUMBERS = {word: n for n, word in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())}
TENS = {word: 10*n for n, word in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}


SCALES = dict(hundred=100, thousand=1000, million=10**6, billion=10**9)


def spelled(text):
    """Numbers written as words. Small ones are counted on the picture, so they are left alone."""
    for part in re.findall(r"(?:\b(?:" + "|".join([*NUMBERS, *TENS, *SCALES, "and"]) + r")\b[\s-]*)+", text.lower()):
        for phrase in part.strip(" -").split(" and ") if not set(SCALES) & set(re.split(r"[\s-]+", part)) else [part]:
            whole = group = 0
            for word in re.split(r"[\s-]+", phrase.strip(" -")):
                if word == "hundred":
                    group = max(group, 1)*100
                elif word in SCALES:
                    whole, group = whole+max(group, 1)*SCALES[word], 0
                else:
                    group += NUMBERS.get(word, TENS.get(word, 0))
            if whole+group > 4 and re.split(r"[\s-]+", phrase.strip())[0] not in SCALES:
                yield re.sub(r"^and | and$", "", phrase.strip(" -")), whole+group


def near(value, proof):
    """A large number is rounded when it is spoken: thirty-two million for 31,739,222."""
    return value >= 20 and any(abs(float(x.replace(",", ""))-value) <= .03*value for x in re.findall(r"\d+(?:,\d{3})*(?:\.\d+)?", proof))


def doubts(data, repo):
    """What is allowed, but deserves another look."""
    found = []
    for n, scene in enumerate(data["scenes"], 1):
        for k, beat in enumerate(scene["beats"]):
            shown = scene["flow"][k]["rows"] if "flow" in scene else {x: y for x, y in scene.items() if x not in ("beats", "title", "board")}
            if "board" in scene:
                shown = ["\n".join(board.lines(scene["board"], c["f"])) for c in beat["cues"]]+board.lines(scene["board"], beat["last"])+[scene["board"]["cards"], beat["cues"]]
            proof = json.dumps([shown, beat.get("detail"), data["evidence"]], ensure_ascii=False)
            loose = [x for x in re.findall(r"\d+(?:[.,]\d+)*", beat["say"]) if x not in proof and x.replace(",", "") not in proof]
            loose += [x for x, value in spelled(beat["say"]) if str(value) not in proof and x not in proof.lower() and not near(value, proof)]
            if loose:
                found.append(f"Scene {n}: {', '.join(loose)} is spoken but appears nowhere in the proof")
            seconds = len(beat.get("spoken", beat["say"]).split())*.38/1.1+.4
            if seconds > 6 and ("board" in scene and not beat["cues"] or "code" in scene):
                found.append(f"Scene {n}: about {seconds:.0f} seconds on a still picture. Split the sentence" + (", or let a step in do happen on a word" if "board" in scene else ""))
            if len(beat["say"]) > 110:
                found.append(f"Scene {n}: a caption has {len(beat['say'])} characters. Aim for 100")
        wide = max(map(len, evidence.dedent(scene["code"]))) if "code" in scene else 0
        if wide > WIDE:
            found.append(f"Scene {n}: a line of {wide} columns makes the code small. Point at narrower lines, best under 40 columns")
        if "board" in scene and board.size(scene["board"]) < 13:
            found.append(f"Scene {n}: the words on this board will be small. Shorten the longest labels, stack groups in one column, or split the scene")
        if "flow" in scene:
            probe = next((p["code"] for b in scene["beats"] for p in b["detail"]["panes"] if p["label"] == "How it was captured"), "")
            names = {Path(b["detail"]["panes"][0]["source"].split(" · ")[0]).stem for b in scene["beats"]}
            if probe and not any(name in probe for name in names):
                found.append(f"Scene {n}: the probe names none of {', '.join(sorted(names))}. Does it call the project's own code?")
    typed = sorted({x["source"] for x in excerpts(data) if x.get("typed")})
    if typed and repo:
        found.append(f"Typed code was not compared with a file: {listed(typed, 5)}. Use at")
    seconds = length(data, 1.1)
    if seconds > SHORT:
        found.append(f"About {clock(seconds)} is long. Most walkthroughs work better under {clock(SHORT)}")
    return found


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
    kept = {}

    def keep(name, ending):
        if name not in kept:
            kept[name] = page.with_suffix(f".{len(kept)+1}{ending}" if kept else ending).name
            shutil.copyfile(folder/name, page.with_name(kept[name]))
        return kept[name]

    def images(things):
        """Only what is said about an item can name a file. An item may itself be called image."""
        for item in things.values():
            if isinstance(item, dict) and isinstance(item.get("image"), str):
                item["image"] = keep(item["image"], Path(item["image"]).suffix)
    for scene in story["scenes"]:
        for kind in ("flow", "board"):
            if isinstance(scene.get(kind), dict) and scene[kind].get("run"):
                scene[kind]["run"] = keep(scene[kind]["run"], ".run.json")
        if "board" in scene:
            images(scene["board"].get("items", {}))
            for beat in scene["beats"]:
                for step in beat["do"] if isinstance(beat.get("do"), list) else [beat.get("do", {})]:
                    images(step)
    page.with_suffix(".json").write_text(json.dumps(story, ensure_ascii=False, indent=1)+"\n", encoding="utf8")


def page_data(path):
    """Read the story back from a finished page."""
    line = next((x for x in Path(path).read_text(encoding="utf8").split("\n") if x.startswith("const data=")), None)
    try:
        data = json.loads(line[len("const data="):]) if line else None
    except ValueError:
        data = None
    if not isinstance(data, dict) or not {"scenes", "title", "revision", "narration"} <= set(data):
        raise ValueError(f"{path} is not a CodeLM page")
    return data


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
        print(f"{data['title']} · {data['revision']} · {usage.words(data.get('usage'))}\n  {path}")
        if not items or repo is None:
            print("  Its excerpts cannot be compared with files here")
            continue
        now = repo
        if data.get("compare"):
            try:
                now = evidence.Repo(repo.root, data["compare"])     # The branch it explains may not be checked out.
            except ValueError as exc:
                print(f"  {exc}. Compared with the files here instead")
        states = {}
        for item in items:
            states.setdefault(item["at"], evidence.drift(item, now))
        ran = any("flow" in scene or "captured" in scene.get("board", {}).get("proof", "").lower() for scene in data["scenes"])
        loose = {at: state for at, state in states.items() if state != "same"}
        broken = sum(not state.startswith("moved") for state in loose.values())
        print(f"  {len(states)-len(loose)} of {len(states)} excerpts are unchanged" + ("" if loose else ". The captured values were not run again" if ran else ". Still current"))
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
    parser.add_argument("--commit", help="capture: run in a clean copy of this branch or commit, for a change that is not checked out")
    parser.add_argument("--scenes", help="film: only these scenes, for example 1-2")
    parser.add_argument("--replace", action="store_true", help="Write over a page or a film that was made earlier")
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
        record = evidence.capture(args.output[0], command, args.probe, evidence.Repo(args.repo), args.commit)
        for name, body in record["states"].items():
            lines = body.split("\n")
            print(f"{name}: {len(lines)} rows, up to {max(map(len, lines))} columns")
        print(f"Wrote {args.output[0]}. The picture holds {flow.TALL} rows of {flow.WIDE} columns")
        return
    if args.story == "film":
        if len(args.output) != 2:
            parser.error("Use film page.html film.mp4")
        import film
        film.export(args.output[0], args.output[1], args.scenes, args.replace)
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
    repo = evidence.Repo(args.repo, story["compare"]) if plain and isinstance(story, dict) and "compare" in story else plain
    notes = []
    data = compile_story(story, source.resolve().parent, repo, notes)
    validate(data)
    if length(data, 1.2) > LONG:
        raise ValueError(f"This would run about {clock(length(data, 1.2))}. The limit is {clock(LONG)}")
    if checking:
        review(data)
    for text in notes+doubts(data, repo):
        print("Warning: "+text)
    if checking:
        return
    profile = speech.settings(args.provider, args.voice, args.speed)
    if args.output:
        path = Path(args.output[0])
        if path.is_symlink() or path.exists() and not (args.replace and page_data(path)):
            raise ValueError(f"Choose a new output filename. {path} exists" + ("" if args.replace else ", and --replace writes over a page made by CodeLM"))
        if not path.parent.is_dir():
            raise ValueError("Output folder does not exist")
    else:
        path = shelve(data, args, repo)
    if profile["provider"] == "kokoro":
        ensure_runtime()
    track = speech.narration(data, profile)
    data["usage"] = usage.spent(source, plain and plain.root)
    if not data["usage"] and path.exists():
        earlier = page_data(path).get("usage")        # Rendered again without a log. The page says that the count is older.
        data["usage"] = dict(earlier, carried=True) if earlier and "chat" in earlier else None      # Older pages counted the whole chat.
    result = assemble(data, track)
    if not args.output:
        keep_story(path, story, source.resolve().parent)
    if path.exists() and args.replace and args.output:
        half = path.with_name(path.name+".part")        # An interrupted write must not cost the old page.
        with half.open("x", encoding="utf8") as out:
            out.write(result)
        half.replace(path)
    else:
        with path.open("x", encoding="utf8") as out:
            out.write(result)
    seconds = track["times"][-1] if "times" in track else length(data, profile["speed"])
    print(f"Created {path} · {clock(seconds)} · {profile['provider']} / {profile['voice']} · {usage.words(data['usage'])}")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, RuntimeError, subprocess.CalledProcessError, EOFError) as exc:
        sys.exit(f"CodeLM: {exc}")
