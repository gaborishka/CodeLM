"""Turn captured states into the rows of a flow scene and a plan of how each row moves."""
from collections import Counter
import re
import unicodedata

import evidence

WIDE, TALL = 40, 10
HOLD = 3.2          # Seconds a stage stays at least, so the change can be seen.
FULL = 200          # Lines kept behind a click.
LABELS = ("Full value", "How it was made", "How it was captured")
MOST = 20000        # Characters kept there.
STAGE = {"name", "does", "at", "say", "spoken", "mark", "target", "follow", "state", "rows", "look", "text", "why", "tone"}


def columns(text):
    """Japanese, emoji and other wide characters take two columns."""
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)


def words(row):
    return re.findall(r"\w+", row)


def alike(a, b):
    """0 to 1 by shared words, so a JSON line still matches its node in a tree."""
    if a.strip() == b.strip():
        return 1 if words(a) else .1
    a, b = Counter(words(a)), Counter(words(b))
    return 2*sum((a & b).values())/(sum(a.values())+sum(b.values())) if a and b else 0


def plan(old, new):
    """Match rows in order, so that moving rows never cross.

    Returns where each new row came from (-1 when it is new) and what happens to every
    lost row: the index of its surviving twin, or -1 when it disappears.
    """
    best = [[0]*(len(new)+1) for _ in range(len(old)+1)]
    for i in range(len(old)):
        for j in range(len(new)):
            score = alike(old[i], new[j])
            score = score if score >= .5 or score == .1 else -1
            best[i+1][j+1] = max(best[i][j+1], best[i+1][j], best[i][j]+score)
    origin = [-1]*len(new)
    i, j = len(old), len(new)
    while i and j:
        if best[i][j] == best[i-1][j]:
            i -= 1
        elif best[i][j] == best[i][j-1]:
            j -= 1
        else:
            i, j = i-1, j-1
            origin[j] = i
    flat = [row.strip() for row in new]
    fate = [[n, flat.index(row.strip()) if words(row) and row.strip() in flat else -1]
            for n, row in enumerate(old) if n not in origin and row.strip()]
    return origin, fate


def cut(row, keep=()):
    """Shorten a long row at word boundaries around the value the viewer must see."""
    if columns(row) <= WIDE:
        return row
    lead = row[:len(row)-len(row.lstrip())]
    body = row.strip()
    key = next((k for k in keep if k and k in body), "")
    a = body.find(key)
    b = a+len(key)
    if len(lead)+columns(key)+2 > WIDE:
        raise ValueError(f"{key or body[:20]!r} does not fit in {WIDE} columns. Follow a shorter value or indent less")
    spans = [m.span() for m in re.finditer(r"\S+", body)]

    def room(x, y):
        return len(lead)+(x > 0)+columns(body[x:y])+(y < len(body)) <= WIDE
    for x, _ in spans:
        if x < a and room(x, b):
            a = x
            break
    for _, y in spans:
        if y > b and room(a, y):
            b = y
    if a == b:              # One word longer than the picture.
        a = b = 0
        while room(0, b+1):
            b += 1
    return lead+("…" if a else "")+body[a:b]+("…" if b < len(body) else "")


def pick(lines, rows):
    """Select lines such as 1-4,9 and show every gap."""
    out, last = [], 0
    for piece in rows.replace(" ", "").split(","):
        found = re.fullmatch(r"(\d+)(?:-(\d+))?", piece)
        if not found:
            raise ValueError(f'rows should look like "1-4,9", not {rows!r}')
        first, end = int(found[1]), int(found[2] or found[1])
        if not last < first <= end <= len(lines):
            raise ValueError(f"rows {rows!r} must go up and stay within {len(lines)} lines")
        if first > last+1:
            out.append("…")
        out += lines[first-1:end]
        last = end
    return out+(["…"] if last < len(lines) else [])


def clip(text):
    lines = text.split("\n")
    text = "\n".join(lines[:FULL]+([f"… {len(lines)-FULL} more lines"] if len(lines) > FULL else []))
    return text if len(text) <= MOST else text[:MOST]+"\n… cut here"


def text_of(stage, key, most, optional=False):
    value = stage.get(key)
    if value is None and optional:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Missing text in {key}")
    if len(value) > most:
        raise ValueError(f"Use up to {most} characters in {key}")
    return value


def origin_pane(run):
    """The command and the script behind captured values."""
    return dict(label=LABELS[2], source=f"exit 0 · {(run['commit'] or 'no commit')[:7]}",
                code=clip("$ "+run["command"]+("\n\n"+run["probe"]["text"].rstrip() if run.get("probe") else "")))


def one(stage, flow, run, before, repo):
    """Compile a single stage."""
    extra = set(stage)-STAGE
    if extra:
        raise ValueError(f"unknown field {sorted(extra)[0]!r}")
    name = text_of(stage, "name", 12)
    does = text_of(stage, "does", 36)
    if len(does.split()) > 6:
        raise ValueError("Use up to six words in does")
    text_of(stage, "say", 240)
    look = stage.get("look", "text")
    if look not in ("text", "tree"):
        raise ValueError("look is text or tree")
    if stage.get("tone", "good") not in ("good", "bad"):
        raise ValueError("tone is good or bad")
    if "text" in stage:
        if "state" in stage:
            raise ValueError("use either state, or text for a stage that was not run")
        full = text_of(stage, "text", 4000).expandtabs(4)
        evidence.refuse_secrets("text", full)
    else:
        states = run["states"] if run else {}
        key = text_of(stage, "state", 200, optional=True) or name
        if key not in states:
            have = f"It has: {', '.join(states)}. Set \"state\"" if run else 'Add "run" to the flow, or "text" if this stage was not run'
            raise ValueError(f"there is no state {key!r}. {have}")
        full = states[key]
    lines = evidence.dedent(full.rstrip())
    rows = pick(lines, text_of(stage, "rows", 80)) if "rows" in stage else lines
    if len(rows) > TALL:
        raise ValueError(f'{len(rows)} rows, but the picture holds {TALL}. Set "rows", or print less in the probe')
    follow = stage.get("follow", flow.get("follow"))
    if not isinstance(follow, str) or not 2 <= len(follow) <= 36:
        raise ValueError("follow is the value the viewer tracks, 2 to 36 characters")
    target = text_of(stage, "target", 38, optional=True)
    rows = [cut(row, (target, follow)) for row in rows]
    body = "\n".join(rows)
    if not 1 <= body.count(follow) <= 4:
        raise ValueError(f"{follow!r} is not visible here. Set \"follow\" to its new form" if follow not in body else
                         f"{follow!r} appears {body.count(follow)} times. Follow something more specific")
    if target:
        if body.count(target) != 1:
            raise ValueError(f"target {target!r} appears {body.count(target)} times in the picture, not once")
        if before and any(target in row for row in before["rows"]):
            raise ValueError(f"target {target!r} did not change here. Point at something that did")
    if before and [r.strip() for r in before["rows"]] == [r.strip() for r in rows] and before["look"] == look:
        raise ValueError(f"nothing changes here. Merge it with {before['name']}")
    if repo is None:
        raise ValueError("at needs the Git repository. Run this inside it")
    code = repo.quote(stage.get("at"), 20)
    code["label"] = "Code"
    mark = text_of(stage, "mark", 80, optional=True)
    if mark:
        if "\n" in mark or code["code"].count(mark) != 1:
            raise ValueError("mark: "+evidence.explain_count(mark, stage["at"], code["code"]))
        code["target"] = mark
    origin, fate = plan(before["rows"] if before else [], rows)
    seen = dict(name=name, does=does, source=code["source"], look=look, run="text" not in stage,
                rows=rows, origin=origin, fate=fate, follow=follow, target=target, tone=stage.get("tone"))
    panes = [code]
    if lines != rows:
        panes.append(dict(label=LABELS[0], source=f"{name} · {len(lines)} lines", code=clip("\n".join(lines))))
    if "text" in stage:
        panes.append(dict(label=LABELS[1], source="not run", code="This stage was not run.\nIts value was read from the code."))
    else:
        panes.append(origin_pane(run))
    detail = dict(panes=panes, **({"why": text_of(stage, "why", 300)} if "why" in stage else {}))
    beat = dict(target=target or follow, say=stage["say"], hold=HOLD, detail=detail)
    if "spoken" in stage:
        beat["spoken"] = text_of(stage, "spoken", 400)
    return seen, beat


def compile_scene(scene, run, repo):
    """Return the scene with rows, transitions and one ordinary beat per stage."""
    flow = scene["flow"]
    if "beats" in scene or "detail" in scene:
        raise ValueError("a flow has say and why on each stage, not beats or detail")
    stages = flow.get("stages") if isinstance(flow, dict) else None
    if not isinstance(stages, list) or not 3 <= len(stages) <= 9 or not all(isinstance(s, dict) for s in stages):
        raise ValueError("a flow has 3 to 9 stages")
    names = [s.get("name") for s in stages]
    problems, seen, beats, before = [], [], [], None
    for n, stage in enumerate(stages):
        try:
            if names.index(stage.get("name")) != n:
                raise ValueError("another stage has this name")
            result, beat = one(stage, flow, run, before, repo)
        except ValueError as exc:
            problems.append(f"Stage {stage.get('name', n+1)}: {exc}")
            before = None       # The next stage is still checked on its own.
            continue
        seen.append(result)
        beats.append(beat)
        before = result
    told = sum("text" in s for s in stages)
    if told*2 > len(stages):
        problems.append(f"{told} of {len(stages)} stages were not run. Use code scenes instead of a flow")
    if run and not problems:
        paths = {evidence.path_of(s["at"]) for s in stages if "text" not in s and not s["at"].startswith("base:")}
        changed = evidence.stale(run, paths, repo)
        if changed:
            problems.append(f"{', '.join(changed)} changed after the run was captured. Run again: {run['command']}")
    if problems:
        raise ValueError("\n".join(problems))
    return {**{k: v for k, v in scene.items() if k != "flow"}, "flow": seen, "beats": beats}
