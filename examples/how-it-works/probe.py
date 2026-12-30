"""Print the states that the pictures of this walkthrough show. Run it from the repository root.

It renders one small story with the real CodeLM functions and records what goes in and out of them.
Everything it writes goes to a temporary folder. The small story uses the browser voice, so nothing is
downloaded, and its token log is made up here, so nobody's chat is read.
"""
import contextlib
import heapq
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
AWARD = "examples/bonus.py:35-39"

if sys.argv[1:] == ["jobs"]:          # The small story captures this part: jobs by urgency, 1 is the most urgent.
    jobs = [2, 5, 3, 9, 7, 1]
    print("@@codelm before\nJobs: " + ", ".join(map(str, jobs)))
    heapq.heapify(jobs)
    print("@@codelm after\nJobs: " + ", ".join(map(str, jobs)))
    sys.exit()

sys.path.insert(0, str(ROOT/"skills/explain/scripts"))
import board                          # noqa: E402
import evidence                       # noqa: E402
import narration                      # noqa: E402
import render                         # noqa: E402
import usage                          # noqa: E402

seen = {}


def watch(place, name):
    """Keep the last result of a real function and let it work as before."""
    real = getattr(place, name)

    def call(*args, **kwargs):
        seen[name] = real(*args, **kwargs)
        return seen[name]
    setattr(place, name, call)


for place, name in ((evidence.Repo, "quote"), (board, "compile_scene"), (narration, "narration"),
                    (usage, "claude"), (usage, "turns"), (usage, "spent")):
    watch(place, name)


def codelm(*args):
    """What render.py printed, or the refusal it ended with."""
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            render.main([str(a) for a in args])
    except ValueError as exc:
        return False, str(exc)
    return True, out.getvalue()


def show(name, *lines):
    print("@@codelm "+name)
    print("\n".join(lines))


def log(folder, story):
    """A chat log in the form Claude Code writes, with one reply about other work and one logged twice."""
    def ask(time):
        return dict(type="user", timestamp=time, message=dict(content="Go on"))

    def reply(time, name, wrote, new, kept, command):
        use = dict(input_tokens=new, output_tokens=wrote, cache_read_input_tokens=kept)
        return dict(type="assistant", timestamp=time, message=dict(id=name, usage=use, content=[dict(type="tool_use", name="Bash", input=dict(command=command))]))
    lines = [ask("09:00"), reply("09:01", "reply A", 400, 5000, 30000, "fix the build"),
             ask("09:10"), reply("09:11", "reply B", 200, 600, 35400, f"write {story}"),
             reply("09:11", "reply B", 200, 600, 35400, f"write {story}"),
             reply("09:12", "reply C", 300, 1700, 36000, "render it")]            # Sent before: 36000. Written: 200. New: 1500.
    path = folder/"projects/demo/small-story-chat.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text("\n".join(map(json.dumps, lines)))
    os.environ.update(CLAUDE_CONFIG_DIR=str(folder), CLAUDE_CODE_SESSION_ID="small-story-chat")
    return len(lines)


def told(events):
    return [f"{time} {body[0]}: {body[1]} written, {body[2]+body[3]} sent" for time, kind, body in events if kind == "use"]


# Scene 1: how much code there is, and how little of it this page quotes.
wanted = set(re.findall(r'"at": ?"([^":]+):(\d+)(?:-(\d+))?"', (HERE/"story.json").read_text(encoding="utf8")))
quoted = {(path, n) for path, a, b in wanted for n in range(int(a), int(b or a)+1)}
total = sum(len((ROOT/path).read_text(encoding="utf8").splitlines()) for path in {path for path, _ in quoted})
authors = subprocess.run(["git", "-C", str(ROOT), "log", "--format=%h %(trailers:key=Co-Authored-By,separator=%x2C)"],
                         check=True, capture_output=True, text=True).stdout.splitlines()
helped = sum("claude" in x.lower() or "codex" in x.lower() for x in authors)
commits = f"History: commits|{helped} of {len(authors)} commits=made with an AI agent"
show("code", commits, f"Lines of code: lines in the quoted files={total}")
show("quoted", commits, f"Lines of code: lines in the quoted files={total}, lines quoted as proof={len(quoted)}")

with tempfile.TemporaryDirectory() as temp:
    work = Path(temp).resolve()/"small-story"
    work.mkdir()
    ok, answer = codelm("capture", work/"run.json", "--", sys.executable, HERE/"probe.py", "jobs")
    assert ok, answer
    award = dict(title="Points once", at=AWARD, beats=[dict(target="return", say="A repeat stops here.")])
    story = dict(title="Small story", omits="The rest.", evidence="Made by a probe.", checks=[], scenes=[award, dict(
        title="Jobs by urgency", board=dict(run="run.json", columns=["Jobs"], groups=dict(Jobs="tree")),
        beats=[dict(say="The urgent job climbs.", do=[dict(state="before"), dict(state="after")])])])

    def write(name, **scene):
        path = work/name
        path.write_text(json.dumps(dict(story, scenes=[dict(award, **scene)]) if scene else story))
        return path

    # Scene 2: one story moves through the parts.
    log(work/"log", write("story.json"))
    ok, answer = codelm(work/"story.json", work/"page.html", "--provider", "system")
    assert ok and (work/"page.html").is_file(), answer
    copied, frames = seen["quote"]["code"].count("\n")+1, len(seen["compile_scene"]["board"]["frames"])
    says = sum(len(x["beats"]) for x in story["scenes"])
    voice = "browser" if seen["narration"]["provider"] == "system" else seen["narration"]["provider"]
    states = len(json.loads((work/"run.json").read_text())["states"])
    start = dict(at="at|bonus.py:35-39", say=f"say|{says} sentences", move=f"move|{states} states")
    end = dict(at=f"at|{copied} code lines", move=f"move|{frames} frames", say=f"say|{voice} voice")
    desk = dict(at="evidence.py", move="board.py", say="narration.py")

    def parts(name, done=(), now=()):
        rows = {x: [] for x in ("Story file", "evidence.py", "board.py", "narration.py", "page.html")}
        for key in start:
            rows["page.html" if key in done else desk[key] if key in now else "Story file"].append(end[key] if key in done or key in now else start[key])
        show(name, *(f"{x}{' !active' if x in [desk[k] for k in now] else ' !good' if x == 'page.html' and len(done) == 3 else ''}: {', '.join(v)}" for x, v in rows.items()))
    parts("parts")
    parts("lines", now=("at",))
    parts("pictures", done=("at",), now=("move",))
    parts("voice", done=("at", "move"), now=("say",))
    parts("page", done=tuple(start))

    # Scene 4: two printed lines, and the picture that CodeLM made of them.
    before, after = ([x["id"] for x in f["items"]] for f in seen["compile_scene"]["board"]["frames"][-2:])
    moved = sum(a != b for a, b in zip(before, after))
    first = f"a|Jobs: {' '.join(before)}=printed first"
    show("before", f"The probe prints: {first}", "On screen: "+", ".join(before))
    show("after", f"The probe prints: {first}, b|Jobs: {' '.join(after)}=printed second", f"Compared: moved|{moved} of {len(after)} jobs moved",
         "On screen: "+", ".join(x+" !active"*(x == "1") for x in after))

    # Scene 5: the tokens of the small story.
    events = sorted(usage.claude(work/"log/projects/demo/small-story-chat.jsonl"), key=lambda e: e[0])
    spans = usage.turns(events, usage.called(work/"story.json"))
    spent = usage.spent(work/"story.json")
    show("Log", *told(events))
    show("Story turns", *(f"from {a}" for a, _ in spans), *told(e for e in events if any(a <= e[0] < b for a, b in spans)))
    show("Add up", f"written {spent['written']}", f"read {spent['read']}", f"chat around it {spent['chat']+spent['again']}")
    show("Page", f"{spent['written']} written + {spent['read']} read", usage.words(spent))

    # Scenes 3 and 6: what the checks refuse, and what they let through.
    def refused(name, **scene):
        path, page = write(name+".json", **scene), work/(name+".html")
        ok, answer = codelm(path, page, "--provider", "system")
        assert not ok and not page.exists(), "CodeLM accepted "+name
        return answer
    lines = refused("lines", at="examples/bonus.py:60-64")
    word = refused("word", beats=[dict(target="event.uid", say="A repeat stops here.")])
    print(lines, word, sep="\n", file=sys.stderr)
    # The message is longer than a label, so it is cut in two where the sentence allows it.
    one = "{}=but {} !bad".format(*re.fullmatch(r"Scene 1: (.+,) but (.+)", lines).groups())
    two = "{}={} !bad".format(*re.fullmatch(r"Scene 1: (.+ is not in) (.+)", word).groups())
    show("ask", f"The agent writes: ask|{AWARD}")
    show("wrong lines", "The agent writes: ask|examples/bonus.py:60-64", f"evidence.py answers: a|{one}", "Page: page.html=not made !bad")
    show("wrong word", "The agent writes: ask|target: event.uid", f"evidence.py answers: a|{two}", "Page: page.html=not made !bad")
    claim = "This code deletes old orders."
    ok, sheet = codelm("check", write("claim.json", beats=[dict(target="return", say=claim)]))
    assert ok and claim in sheet and "if not db.claim(event.id):" in sheet, sheet
    print(sheet, file=sys.stderr)
    show("sent", "The agent writes: lines|lines that do not exist, word|a word that is not there, claim|“"+claim+"”")
    show("checked", "The agent writes:", "Refused: lines|lines that do not exist, word|a word that is not there", f"Accepted: claim|“{claim}”=false (our judgment) !bad")
    show("sheet", f"Printed for a reader: copy|“{claim}”=false (our judgment) !bad")
