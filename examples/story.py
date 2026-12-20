"""Create the demonstration using exact excerpts from the tested example."""
from pathlib import Path
import json
from hashlib import sha256

root = Path(__file__).parent
src = root.joinpath("bonus.py").read_bytes()
lines = src.decode().splitlines()
scenes = []


def step(target, say):
    return dict(target=target, say=say)


def code(title, a, b, *beats):
    scenes.append(dict(title=title, source=f"bonus.py  ·  {a}–{b}",
                       code="\n".join(lines[a-1:b]), beats=beats))


def tickets(title, end, *beats):
    scenes.append(dict(title=title, tickets=["B42", "+10", "points"],
                       resolved=end, beats=beats))

tickets("One payment. Two rewards.", False,
        step("1", "I paid for one booking and got ten points."),
        step("2", "Then I got ten more. See that ID? Both say B42."))
code("Where did the extra points come from?", 31, 32,
     step("db.add", "The payment service sent the same event twice. We added points both times."))
code("Why use the event ID?", 35, 39,
     step("event.id", "Here's what I changed. We now record the event ID before we add any points."),
     step("return", "If we've already seen that ID, we stop here."),
     step("event.user", "The same customer can still earn points on another booking. That payment gets a new ID."))
code("What if both copies arrive at once?", 22, 23,
     step("INSERT", "I let the database decide who gets to write the ID. It has to be unique."),
     step("ON CONFLICT(id) DO NOTHING", "The second insert does nothing. I ran two workers in parallel and got ten points total."))
code("What if the points never land?", 35, 39,
     step("db.add", "If we saved the ID and this line failed, we'd skip the retry. The customer would get nothing."),
     step("db.transaction()", "So I put both writes in one transaction. If this fails, the database rolls back the ID too."))
tickets("One payment. One reward.", True,
        step("2", "I forced the points update to fail, then sent the same event again."),
        step("1", "The retry worked. Ten points, exactly once."))
data = dict(title="Booking rewards", lang="en-US",
            revision="Demo  /  bonus.py  ·  "+sha256(src).hexdigest()[:8],
            evidence="python3 examples/test_bonus.py -v · 4/4 passed · SQLite",
            scenes=scenes)
root.joinpath("bonus.json").write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n")
