"""Turn a board scene into numbered frames. The author says what is where, and the player moves what differs."""
from pathlib import Path
import base64
import hashlib
import re
import struct

import evidence
import flow

TONES = ("normal", "active", "good", "bad", "wait", "dim", "struck")
LAYOUTS = ("column", "row", "tree", "bars", "lines", "number")
WORDS = {"on", "state", "upto", "send", "label", "lost", "focus"}
ITEM = {"in", "label", "note", "tone", "value", "points", "at", "mark", "image", "draw", "under"}
BOARD = {"run", "columns", "groups", "items", "wires", "time", "areas"}
VERDICTS = ("good", "bad", "struck")
SOURCES = dict(run="captured from a run", code="quoted from the code", shot="screenshot by the agent", hand="drawn by the agent")
MOST = dict(columns=5, stack=4, items=24, beats=9, cues=8, wires=12, rows=10, code=14)


def words(value, most, what):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{what} is missing its text")
    if len(value) > most:
        raise ValueError(f"{what} {value!r} has {len(value)} characters. Use up to {most}")
    if re.search(r"[\u0400-\u052f]", value):
        raise ValueError(f"Write {what} in English")
    return value


def known(obj, allowed, what):
    if not isinstance(obj, dict):
        raise ValueError(f"{what} is an object")
    extra = sorted(set(obj)-set(allowed))
    if extra:
        raise ValueError(f"unknown field {extra[0]!r} in {what}. Use {', '.join(sorted(allowed))}")


def number(value, what):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value or abs(value) > 1e12:
        raise ValueError(f"{what} is a number")
    return value


def png(raw):
    """The size of a PNG, and its bytes without notes about the computer it was made on."""
    at, out, size = 8, raw[:8], None
    while True:
        length, kind = struct.unpack(">I4s", raw[at:at+8])
        chunk = raw[at:at+12+length]
        if len(chunk) != 12+length:
            raise ValueError
        size = size or struct.unpack(">II", chunk[8:16])
        if kind in (b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS", b"gAMA", b"sRGB"):
            out += chunk
        if kind == b"IEND":
            return out, *size
        at += 12+length


def jpeg(raw):
    at, out, size = 2, raw[:2], None
    while True:
        if raw[at] != 0xff:
            raise ValueError
        kind = raw[at+1]
        if kind == 0xd9:
            if not size:
                raise ValueError
            return out+raw[at:at+2], *size
        length = struct.unpack(">H", raw[at+2:at+4])[0]
        end = at+2+length
        if kind in (0xc0, 0xc1, 0xc2):
            size = struct.unpack(">HH", raw[at+5:at+9])[::-1]
        if kind == 0xda:                # The picture itself runs to the next marker.
            while not (raw[end] == 0xff and raw[end+1] not in (0, 0xff, *range(0xd0, 0xd8))):
                end += 1
        if not (0xe1 <= kind <= 0xef and kind != 0xee) and kind != 0xfe:
            out += raw[at:end]
        at = end


def picture(path, folder):
    """Embed a screenshot that lies beside the story, with its size."""
    file = (folder/path).resolve() if isinstance(path, str) else None
    if not file or folder.resolve() not in file.parents or not file.is_file():
        raise ValueError(f"image {path!r} is a PNG or JPEG file in the folder of the story")
    raw = file.read_bytes()
    if len(raw) > 1_500_000:
        raise ValueError(f"{path} has {len(raw)/1e6:.1f} MB. Use an image under 1.5 MB")
    kind = "png" if raw[:8] == b"\x89PNG\r\n\x1a\n" else "jpeg" if raw[:2] == b"\xff\xd8" else None
    if not kind:
        raise ValueError(f"{path} is not a PNG or JPEG image")
    try:
        clean, wide, tall = (png if kind == "png" else jpeg)(raw)
    except (ValueError, IndexError, struct.error):
        raise ValueError(f"{path} is damaged. Take the screenshot again") from None
    return dict(src=f"data:image/{kind};base64,"+base64.b64encode(clean).decode(), wide=wide, tall=tall, name=Path(path).name), hashlib.sha256(raw).hexdigest()


class Board:
    def __init__(self, spec, folder, run, repo):
        known(spec, BOARD, "board")
        self.spec, self.folder, self.run, self.repo = spec, folder, run, repo
        self.cards, self.pictures, self.panes, self.plans = [], [], {}, {}
        # Who stands behind each tone of a group, and behind what happened since the last captured state.
        self.toned, self.claims, self.loaded, self.over = {}, set(), None, {}
        self.time = spec.get("time", False)
        if type(self.time) is not bool:
            raise ValueError("time is true or false")
        self.columns = [x if isinstance(x, list) else [x] for x in spec["columns"]] if isinstance(spec.get("columns"), list) else []
        names = [name for column in self.columns for name in column]
        if not 1 <= len(self.columns) <= MOST["columns"] or not all(1 <= len(c) <= MOST["stack"] for c in self.columns):
            raise ValueError(f"columns lists 1 to {MOST['columns']} columns, each a group name or a list of up to {MOST['stack']} names")
        for name in names:
            words(name, 28, "a group name")
            if name in TONES or name in WORDS or name == "gone" or names.count(name) > 1:
                raise ValueError(f"{name!r} cannot name a group here. It is reserved or used twice")
        if self.time and any(len(c) > 1 for c in self.columns):
            raise ValueError("with time, each column is one lane")
        groups = spec.get("groups", {})
        known(groups, names, "groups")
        self.groups = {name: self.group(name, groups.get(name, {})) for name in names}
        self.areas = self.zones(spec.get("areas", {}))
        self.items, self.tones, self.looks = {}, {}, {}
        for key, value in self.entries(spec.get("items", {}), "items"):
            self.change(key, value, True)
        self.frames = [self.frame()]

    def zones(self, given):
        """A frame around neighbouring columns, such as everything that runs on the server."""
        if not isinstance(given, dict) or len(given) > 3 or given and self.time:
            raise ValueError("areas maps up to 3 names to lists of groups, on a board without time")
        found, taken = [], set()
        for name, groups in given.items():
            words(name, 28, "an area name")
            inside = [n for n, c in enumerate(self.columns) if isinstance(groups, list) and set(c) & {str(x) for x in groups}]
            if not inside or inside != list(range(inside[0], inside[-1]+1)) or {str(x) for x in groups} != {x for n in inside for x in self.columns[n]} or taken & set(inside):
                raise ValueError(f"the area {name} lists every group of one or more neighbouring columns")
            taken |= set(inside)
            found.append(dict(name=name, first=inside[0], last=inside[-1]))
        return found

    def group(self, name, given):
        given = dict(layout=given) if isinstance(given, str) else given
        known(given, ("layout", "x", "unit"), f"group {name}")
        look = dict(given, layout=given.get("layout", "column"))
        if look["layout"] not in LAYOUTS:
            raise ValueError(f"the layout of {name} is one of {', '.join(LAYOUTS)}")
        if "x" in look and (not isinstance(look["x"], list) or not 2 <= len(look["x"]) <= 12):
            raise ValueError(f"x of {name} lists 2 to 12 labels")
        look["x"] = [words(str(x), 10, "an x label") for x in look.get("x", [])]
        if "unit" in look:
            words(look["unit"], 12, "unit")
        return look

    def entries(self, value, what):
        if not isinstance(value, dict):
            raise ValueError(f"{what} is an object that maps each name to a group, a tone or fields")
        return value.items()

    def change(self, key, value, first=False):
        """Apply one change. A text is a group to move to, a tone, or "gone"."""
        words(key, 28, "an item name")
        if key in self.groups:
            if isinstance(value, list):
                self.fill(key, value)
            elif isinstance(value, str) and value in TONES:
                if value in VERDICTS or self.tones.get(key) in VERDICTS and self.toned.get(key) == "run":
                    self.toned[key] = "hand"
                self.tones[key] = value
            else:
                raise ValueError(f"group {key} takes a tone or a list of its items")
            return
        if key in WORDS or key in TONES or key == "gone":
            raise ValueError(f"{key!r} cannot name an item")
        if isinstance(value, bool):
            raise ValueError(f"{key} takes a group, a tone, a number or fields")
        if isinstance(value, (int, float)):
            value = dict(value=value)
        if isinstance(value, str):
            if value == "gone" and key in self.items:
                if "run" in self.items.pop(key)["by"]:
                    self.claims.add("hand")
                return
            if value not in self.groups and value not in TONES:
                raise ValueError(f"{key} goes to {value!r}, which is no group and no tone. Groups: {', '.join(self.groups)}. "
                                 f"Tones: {', '.join(TONES)}. To change its text use {{\"label\": …}}")
            value = {"in" if value in self.groups else "tone": value}
        known(value, ITEM, f"item {key}")
        old = self.items.get(key) or self.looks.get(key) or dict(label=key, tone="normal", by=frozenset())
        kinds = {"at", "image", "draw", "points", "value"}
        if kinds & set(value) and not kinds & set(value) & set(old):        # It becomes another kind of thing.
            old = {k: v for k, v in old.items() if k not in kinds | {"mark", "card", "picture"}}
            old["by"] = old["by"]-{"code", "shot"}
        item = {**old, **value}
        if key not in self.items and "in" not in value:
            if first:
                self.looks[key] = self.checked(key, dict(item))     # Known, but not on the board yet.
                return
            if "in" not in item:
                raise ValueError(f"{key} is not on the board. Say which group it is in")
        # A verdict, a value and a place are claims. The other tones only guide the eye.
        own = set(value)-{"tone", "in", "at", "mark", "image"}
        told = "tone" in value and (value["tone"] in VERDICTS or old["tone"] in VERDICTS and "run" in old["by"])
        moved = "in" in value and value["in"] != old.get("in") and (key in self.items or not {"at", "image"} & set(item))
        item = self.checked(key, item)
        if own-{"label"} or own and not {"at", "image"} & set(item) or told or moved:
            item["by"] = item["by"] | {"hand"}
        # A thing that moves joins the end of its new group.
        if key in self.items and self.items[key]["in"] != item["in"]:
            del self.items[key]
        self.items[key] = item

    def checked(self, key, item):
        words(item["label"], 34, f"the label of {key}")
        if "note" in item:
            words(item["note"], 24, f"the note of {key}")
        if not isinstance(item["tone"], str) or item["tone"] not in TONES:
            raise ValueError(f"the tone of {key} is one of {', '.join(TONES)}")
        if "in" in item and (not isinstance(item["in"], str) or item["in"] not in self.groups):
            raise ValueError(f"{key} is in {item['in']!r}, which is no group. Groups: {', '.join(self.groups)}")
        if sum(x in item for x in ("at", "image", "draw", "points", "value")) > 1:
            raise ValueError(f"{key} is one thing: at, image, draw, points or value")
        layout = self.groups[item["in"]]["layout"] if "in" in item else None
        if layout in ("bars", "number") and "value" not in item:
            raise ValueError(f"{key} needs a value, because {item['in']} has the layout {layout}")
        if layout == "lines" and "points" not in item:
            raise ValueError(f"{key} needs points, because {item['in']} has the layout lines")
        if "value" in item:
            number(item["value"], f"the value of {key}")
            if layout == "bars" and item["value"] < 0:
                raise ValueError(f"the bar {key} is below zero")
        if "points" in item:
            wanted = len(self.groups[item["in"]]["x"]) if layout == "lines" else 0
            if not isinstance(item["points"], list) or not 2 <= len(item["points"]) <= 40 or any(number(p, f"a point of {key}") < 0 for p in item["points"]):
                raise ValueError(f"{key} has 2 to 40 points, none below zero")
            if wanted and len(item["points"]) != wanted:
                raise ValueError(f"{key} has {len(item['points'])} points, but {item['in']} has {wanted} x labels")
        if "draw" in item and (not isinstance(item["draw"], str) or not re.fullmatch(r"[MLHVCSQTAZmlhvcsqtaz0-9eE\s,.+-]{4,1500}", item["draw"])):
            raise ValueError(f"draw of {key} is the d of one SVG path, on a field of 100 by 100")
        if "under" in item and not isinstance(item["under"], str):
            raise ValueError(f"under of {key} names another item")
        if "at" in item:
            code = self.quote(item["at"])
            mark = item.get("mark")
            if mark is not None and (not isinstance(mark, str) or "\n" in mark or code["code"].count(mark) != 1):
                if "at" not in (self.items.get(key) or {}) or self.items[key]["at"] == item["at"]:
                    raise ValueError(f"mark of {key}: "+evidence.explain_count(str(mark), item["at"], code["code"]))
                item.pop("mark")            # It belonged to the lines shown before.
            card = dict(source=code["source"], rows=evidence.dedent(code["code"]))
            if card not in self.cards:
                self.cards.append(card)
            item["card"] = self.cards.index(card)
            item["by"] = item["by"] | {"code"}
            self.panes[item["at"]] = dict(code, label=item["label"] if item["label"] != key else Path(evidence.path_of(item["at"])).name, **{"from": key})
        elif "image" in item:
            shot, print_ = picture(item["image"], self.folder)
            ran = self.run and print_ in (self.run.get("images") or {}).values()
            item["by"] = item["by"]-{"run", "shot"} | {"run" if ran else "shot"}
            if shot not in self.pictures:
                self.pictures.append(shot)
            if len(self.pictures) > 6:
                raise ValueError("Use up to 6 images")
            item["picture"] = self.pictures.index(shot)
            mark = item.get("mark")
            if mark is not None and not (isinstance(mark, list) and len(mark) == 4 and all(0 <= number(x, "mark") <= 100 for x in mark)
                                         and mark[0]+mark[2] <= 100 and mark[1]+mark[3] <= 100):
                raise ValueError(f"mark of {key} is [left, top, width, height] in percent of the image, and stays inside it")
        elif "mark" in item:
            raise ValueError(f"{key} has a mark, but no at or image")
        return item

    def quote(self, at):
        if self.repo is None:
            raise ValueError("at needs the Git repository. Run this inside it")
        return self.repo.quote(at, MOST["code"])

    def entry(self, text, group, by, known_as=None):
        """Read "key|label=note !tone", the form a probe prints. Everything but the label is optional."""
        body, _, tone = str(text).strip().partition(" !")
        name, _, note = body.partition("=")
        key, bar, label = name.partition("|")
        key, label = key.strip(), (label if bar else name).strip()
        key = key if bar or known_as is None else known_as
        if not key:
            raise ValueError(f"cannot read {text!r} in {group}. Write name, name=note or key|name=note !tone, with a comma and a space between items")
        known_look = self.looks.get(key) or {}
        layout = self.groups[group]["layout"]
        under = None
        if layout == "tree" and "<" in label:       # "F<C" hangs F under C.
            label, _, under = (x.strip() for x in label.partition("<"))
            key = key if bar else label
        kept = known_look and ({"note", "value", "points", "draw", "under"} & set(known_look) or not bar and known_look["label"] != key)
        item = {**known_look, "by": frozenset({by} | ({"hand"} if kept else set())), "label": label if bar or known_as else known_look.get("label", label), "tone": tone.strip() or "normal", "in": group}
        if under:
            item["under"] = under
        if note and layout in ("bars", "number", "lines"):
            try:
                found = [float(x) if "." in x or "e" in x else int(x) for x in note.split()]
            except ValueError:
                found = []
            if not found or layout != "lines" and len(found) != 1:
                raise ValueError(f"{key} in {group} needs " + ("plain numbers" if layout == "lines" else "one plain number, such as 2601") + f", not {note!r}")
            item.update(points=found) if layout == "lines" else item.update(value=found[0])
        elif note:
            item["note"] = note.strip()
        return key, self.checked(key, item)

    def fill(self, group, entries):
        """Give a group exactly these items, in this order."""
        found = dict(self.entry(x, group, "hand") for x in entries)
        if len(found) != len(entries):
            raise ValueError(f"{group} lists one item twice")
        self.items = {k: v for k, v in self.items.items() if v["in"] != group and k not in found}
        self.items.update(found)

    def load(self, name, upto):
        """Take the whole picture from a captured state, one line for each group."""
        if not self.run or not isinstance(name, str) or name not in self.run["states"]:
            raise ValueError(f"there is no state {name!r}. " + (f"It has: {', '.join(self.run['states'])}" if self.run else 'Add "run" to the board'))
        lines = [x for x in self.run["states"][name].split("\n") if x.strip()]
        if upto is not None:
            if type(upto) is not int or not 0 <= upto <= len(lines):
                raise ValueError(f"upto is a line of {name!r}, from 0 to {len(lines)}")
            lines = lines[:upto]
        groups, found = set(), {}
        for n, line in enumerate(lines, 1):
            head, colon, rest = line.strip().partition(":")
            group, _, tone = head.partition(" !")
            group = group.strip()
            if not colon or group not in self.groups or tone and tone not in TONES:
                raise ValueError(f"state {name!r}, line {n} should look like \"Group: item, item=note !tone\". Groups: {', '.join(self.groups)}")
            if group in groups and not self.time:
                raise ValueError(f"state {name!r} names {group} twice")
            groups.add(group)
            self.tones[group] = tone or "normal"
            self.toned[group] = "run"
            for text in [x for x in rest.split(", ") if x.strip()] if not self.time else [rest]:
                key, item = self.entry(text, group, "run", str(n) if self.time else None)
                if key in found:
                    raise ValueError(f"{key!r} is in {found[key]['in']} and in {group}. Print them as a|{key} and b|{key}")
                found[key] = item
        keep = {} if self.time else {k: v for k, v in self.items.items() if v["in"] not in groups and k not in found}
        self.items = {**keep, **found}
        # More lines of the same state keep what was changed by hand since its first line.
        self.over = self.over if self.loaded == name else {}
        self.loaded, self.claims = name, {"run"}
        for key, value in list(self.over.items()):
            if key in self.groups and not isinstance(value, list) or key in self.items or not self.time and isinstance(value, dict) and "in" in value:
                self.change(key, value)

    def frame(self):
        count = len(self.items)
        if count > MOST["items"]:
            raise ValueError(f"{count} items at once. Show up to {MOST['items']}")
        if self.time and count > MOST["rows"]:
            raise ValueError(f"{count} moments in time. The picture holds {MOST['rows']}")
        for key, item in self.items.items():
            if "under" in item and item["under"] not in self.items:
                raise ValueError(f"{key} is under {item['under']!r}, which is not on the board")
            above, seen = key, set()
            while above is not None and above not in seen:
                seen.add(above)
                above = self.items[above].get("under") if above in self.items else None
            if above is not None:
                raise ValueError(f"{key} is under itself")
        drop = ("at", "image", "by")
        by = set().union(*(v["by"] for v in self.items.values()), {v for k, v in self.toned.items() if self.tones.get(k, "normal") != "normal" or v == "hand"})
        by |= self.claims-({"run"} if self.items else set())
        return dict(proof=proof(by), tones={k: v for k, v in self.tones.items() if v != "normal"},
                    items=[dict({a: b for a, b in v.items() if a not in drop}, id=k) for k, v in self.items.items()])

    def ends(self, text, what, places):
        a, arrow, b = text.partition(">") if isinstance(text, str) else ("", "", "")
        a, b = a.strip(), b.strip()
        if not arrow or a == b or not {a, b} <= places:
            raise ValueError(f'{what} looks like "A > B", between two different groups or items, not {text!r}')
        return a, b

    def cue(self, step, say):
        """One moment inside a sentence."""
        if not isinstance(step, dict) or not step:
            raise ValueError("each step of do is an object, for example {\"job\": \"Queue\"}")
        cue = {}
        if "on" in step:
            place = say.lower().find(step["on"].lower()) if isinstance(step["on"], str) and step["on"].strip() else -1
            if place < 0:
                raise ValueError(f"on {step['on']!r} is not in the sentence {say!r}")
            cue["on"] = round(place/len(say), 4)
        places = set(self.groups) | set(self.items)
        if "state" in step:
            self.load(step["state"], step.get("upto"))
        elif "upto" in step:
            raise ValueError("upto belongs to a state")
        for key, value in step.items():
            if key not in WORDS:
                self.change(key, value)
                old = self.over.get(key)
                self.over[key] = {**old, **value} if isinstance(old, dict) and isinstance(value, dict) else value
        places |= set(self.items)
        if "send" in step:
            sends = step["send"] if isinstance(step["send"], list) else [step["send"]]
            cue["send"] = [dict(zip("ab", self.ends(x, "send", places))) for x in sends]
            if "label" in step or step.get("lost") is True:
                self.claims.add("hand")
            if "label" in step:
                for x in cue["send"]:
                    x["label"] = words(step["label"], 24, "the label of send")
            if step.get("lost", False) is True:
                for x in cue["send"]:
                    x["lost"] = True
        elif "label" in step or "lost" in step:
            raise ValueError("label and lost belong to a send")
        if "focus" in step:
            cue["focus"] = step["focus"] if isinstance(step["focus"], list) else [step["focus"]]
            for x in cue["focus"]:
                if not isinstance(x, str) or x not in places:
                    raise ValueError(f"focus on {x!r}, which is not on the board")
        frame = self.frame()
        last = self.frames[-1]
        if (frame["tones"], frame["items"]) == (last["tones"], last["items"]) and not {"send", "focus"} & set(cue):
            raise ValueError("this step changes nothing on the board")
        if frame != self.frames[-1]:
            self.compare(self.frames[-1], frame)
            self.frames.append(frame)
        cue["f"] = len(self.frames)-1
        return cue

    def compare(self, old, new):
        """Match the lines of a code card that is about to show other lines."""
        was = {x["id"]: x for x in old["items"]}
        for item in new["items"]:
            before = was.get(item["id"], {})
            if "card" in item and "card" in before and before["card"] != item["card"]:
                a, b = before["card"], item["card"]
                self.plans[f"{a}>{b}"] = flow.plan(self.cards[a]["rows"], self.cards[b]["rows"])

    def point(self, target):
        """The cursor may go to a group, an item, or a piece of a visible code card."""
        if isinstance(target, str) and (target in self.groups or target in self.items):
            return dict(id=target)
        hits = [(k, sum(row.count(target) for row in self.cards[v["card"]]["rows"])) for k, v in self.items.items() if "card" in v] \
            if isinstance(target, str) and target.strip() else []
        hits = [x for x in hits if x[1]]
        if len(hits) != 1 or hits[0][1] != 1:
            raise ValueError(f"target {target!r} is " + ("in several places" if hits else "not on the board") +
                             f". Name one of {', '.join([*self.groups, *self.items])}, or text that appears once in a code card")
        return dict(id=hits[0][0], text=target)


def proof(by):
    """Where a picture comes from, in the words the viewer sees. Names of groups and wires are always the agent's."""
    text = " + ".join(told for name, told in SOURCES.items() if name in by)
    return text[:1].upper()+text[1:]


def compile_scene(scene, folder, run, repo, detail):
    """Return the scene with frames, and one ordinary beat for each sentence."""
    beats = scene.get("beats")
    if not isinstance(beats, list) or not 1 <= len(beats) <= MOST["beats"]:
        raise ValueError(f"a board has 1 to {MOST['beats']} beats")
    board, problems, out = Board(scene["board"], folder, run, repo), [], []
    for n, beat in enumerate(beats, 1):
        try:
            say = beat.get("say")
            if not isinstance(say, str) or not say.strip():
                raise ValueError("Missing text in say")
            steps = beat.get("do", [])
            steps = [steps] if isinstance(steps, dict) else steps
            if not isinstance(steps, list) or len(steps) > MOST["cues"]:
                raise ValueError(f"do holds up to {MOST['cues']} steps")
            cues = [board.cue(step, say) for step in steps]
            marks = [c["on"] for c in cues if "on" in c]
            if marks != sorted(marks):
                raise ValueError("the words in on follow the order of the sentence")
            point = board.point(beat["target"]) if "target" in beat else None
            result = {k: v for k, v in beat.items() if k != "do"}
            out.append(dict(result, target=beat.get("target", ""), cues=cues, point=point, last=len(board.frames)-1,
                            hold=round(max(2.2, 1.6+.75*len(cues)+.5*sum("send" in c for c in cues)), 2)))
        except ValueError as exc:
            problems += [f"beat {n}: {x}" for x in str(exc).split("\n")]
    if problems:
        raise ValueError("\n".join(problems))
    for near in (board.frames[::-1], board.frames):        # An empty board waits for what comes next.
        for frame, other in zip(near[1:], near):
            frame["proof"] = frame["proof"] or other["proof"]
    whole = {name for name, told in SOURCES.items() if any(told in f["proof"].lower() for f in board.frames)} or {"hand"}
    places = set(board.groups) | {x["id"] for f in board.frames for x in f["items"]} | {x["name"] for x in board.areas}
    wires = scene["board"].get("wires", [])
    if not isinstance(wires, list) or len(wires) > MOST["wires"]:
        raise ValueError(f"wires lists up to {MOST['wires']} connections")
    found = []
    for wire in wires:
        path, colon, label = wire.partition(":") if isinstance(wire, str) else ("", "", "")
        a, b = board.ends(path or wire, "a wire", places)
        found.append(dict(a=a, b=b, **({"label": words(label.strip(), 24, "the label of a wire")} if colon else {})))
    panes = [dict(pane) for pane in board.panes.values()]
    names = [x["label"] for x in panes]
    for pane in panes:
        if names.count(pane["label"]) > 1:            # Two parts of one file need two names.
            pane["label"] = f"{pane['label']} · {pane['source'].split(' · ')[-1]}"
    if run:
        paths = {evidence.path_of(x["at"]) for x in [*panes, *(detail or {}).get("panes", []), *[p for b in out for p in (b.get("detail") or {}).get("panes", [])]] if "at" in x and not x["at"].startswith("base:")}
        changed = evidence.stale(run, paths, repo) if repo else []
        if changed:
            raise ValueError(f"{', '.join(changed)} changed after the run was captured. Run again: {run['command']}")
        panes.append(flow.origin_pane(run))
    result = dict({k: v for k, v in scene.items() if k not in ("board", "detail")}, beats=out,
                  board=dict(columns=board.columns, groups=board.groups, wires=found, time=board.time, frames=board.frames,
                             cards=board.cards, plans=board.plans, pictures=board.pictures, proof=proof(whole), areas=board.areas, places=sorted(places)))
    panes = [*(detail or {}).get("panes", []), *panes]
    if panes:
        result["detail"] = dict(detail or {}, panes=panes)
    return result


def quoted(board, frames, known):
    """The code cards of these frames that the reader of the sheet has not seen yet."""
    out = []
    for n in dict.fromkeys(x["card"] for f in frames for x in board["frames"][f]["items"] if "card" in x):
        if n not in known:
            known.add(n)
            out += [board["cards"][n]["source"], *("  "+row for row in board["cards"][n]["rows"])]
    return out


def lines(board, frame):
    """A frame as text, for the second reader."""
    out, now = [], board["frames"][frame]

    def told(x):
        return (x["label"]+(f"={x['note']}" if "note" in x else "")+(f"={x['value']}" if "value" in x else "")+(f"={x['points']}" if "points" in x else "")
                + (f" [{board['cards'][x['card']]['source']}]" if "card" in x else "")+(f" [{board['pictures'][x['picture']]['name']}]" if "picture" in x else "")
                + (f" !{x['tone']}" if x["tone"] != "normal" else ""))
    if board["time"]:
        return [f"{n}. {x['in']}: {told(x)}" for n, x in enumerate(now["items"], 1)]
    for group in board["groups"]:
        tone = now["tones"].get(group)
        out.append(f"{group}{' !'+tone if tone else ''}: {', '.join(told(x) for x in now['items'] if x['in'] == group)}")
    return out


def size(board):
    """About how large the words are on a laptop screen of 1280 by 720, in pixels."""
    items = [x for f in board["frames"] for x in f["items"]]

    def wide(group):
        look = board["groups"][group]["layout"]
        words_ = [max(len(r) for r in board["cards"][x["card"]]["rows"])*.8+2 if "card" in x else 34 if "picture" in x or look == "lines" else
                  len(x["label"])+(len(x["note"])+1.4 if "note" in x else 0)+(len(str(x["value"]))+1.4 if "value" in x and look == "column" else 0)+2 for x in items if x["in"] == group]
        many = max((sum(x["in"] == group for x in f["items"])+1)//2 for f in board["frames"]) if look == "tree" else 1
        return max([len(group)*.95+1, *words_])*many*.61+1.5

    def tall(group):
        def one(x):
            look = board["groups"][group]["layout"]
            return len(board["cards"][x["card"]]["rows"])*1.5+2.3 if "card" in x else 12 if "picture" in x else dict(bars=2.5, number=4.7).get(look, 1.85)
        look = board["groups"][group]["layout"]
        most = max(sum(one(x)+.45 for x in f["items"] if x["in"] == group) for f in board["frames"])
        rows = max(len([x for x in f["items"] if x["in"] == group]) for f in board["frames"])
        return 2.8+max(1.85, 9 if look == "lines" else rows.bit_length()*2.95 if look == "tree" else 1.85 if look == "row" else most)
    if board["time"]:
        return min(34, 400/(5+2.1*max(len(f["items"]) for f in board["frames"])))
    gap = 1 if not board["wires"] else max(3.6, *(len(w.get("label", ""))*.5+1.6 for w in board["wires"]))
    across = sum(max(map(wide, c)) for c in board["columns"])+gap*(len(board["columns"])-1)+1.8
    down = max(sum(map(tall, c))+1.5*(len(c)-1) for c in board["columns"])+2.4+(1.8 if board["areas"] else 0)
    return min(30, 1150/across, 400/down)
