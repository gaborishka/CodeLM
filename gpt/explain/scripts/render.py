"""Compile a CodeLM story using only the Python standard library."""
import json
import sys
from pathlib import Path


def check(obj, fields):
    if not isinstance(obj, dict):
        raise ValueError("Expected an object")
    for key in fields.split():
        if not isinstance(obj.get(key), str) or not obj[key].strip():
            raise ValueError(f"Missing text in {key}")


def render(data):
    check(data, "title revision summary question")
    scenes = data.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        raise ValueError("Expected scenes")
    if type(data.get("focus")) is not int or not 1 <= data["focus"] <= len(scenes):
        raise ValueError("Invalid focus")
    for scene in scenes:
        check(scene, "title text source code test")
        flow = scene.get("flow")
        if not isinstance(flow, list) or not 2 <= len(flow) <= 4 or any(
            not isinstance(x, str) or not x.strip() or len(x) > 16 for x in flow
        ):
            raise ValueError("Expected 2–4 short flow labels")
        marks = scene.get("highlight")
        if not isinstance(marks, list) or not marks or any(
            type(n) is not int or not 1 <= n <= scene["code"].count("\n")+1 for n in marks
        ):
            raise ValueError("Invalid highlight")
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
