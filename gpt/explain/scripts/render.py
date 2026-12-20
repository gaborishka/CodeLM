"""Compile a guided review with the Python standard library."""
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


def render(data):
    check(data, "title revision evidence lang")
    if not re.fullmatch(r"en(?:-[A-Z]{2})?", data["lang"]):
        raise ValueError("Choose an English locale, for example en-US")
    if re.search(r"[\u0400-\u052f]", json.dumps(data, ensure_ascii=False)):
        raise ValueError("Use English text and select a different verbatim source excerpt")
    for scene in sequence(data, "scenes"):
        check(scene, "title")
        if "tickets" in scene:
            ticket = sequence(scene, "tickets")
            if len(ticket) != 3 or not all(isinstance(x, str) and 0 < len(x) <= 8 for x in ticket):
                raise ValueError("Expected three short ticket labels")
            if "code" in scene:
                raise ValueError("Show one visual at a time")
        else:
            check(scene, "code source")
        for beat in sequence(scene, "beats"):
            check(beat, "say target")
            target = beat["target"]
            if "tickets" in scene:
                if target not in ("1", "2"):
                    raise ValueError("Invalid ticket")
            elif "\n" in target or scene["code"].count(target) != 1:
                raise ValueError(f"Expected one exact occurrence of {target!r}")
    template = Path(__file__).resolve().parents[1] / "assets/player.html"
    return template.read_text(encoding="utf8").replace(
        "__STORY__", json.dumps(data).replace("<", "\\u003c")
    )


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("Usage: render.py story.json review.html")
    result = render(json.loads(Path(sys.argv[1]).read_text(encoding="utf8")))
    with open(sys.argv[2], "x", encoding="utf8") as out:
        out.write(result)
