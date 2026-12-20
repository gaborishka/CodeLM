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

tickets('One payment. Two rewards.', False,
     step('1', 'I paid for one booking and got ten points.'),
     step('2', 'Then I got ten more. See that ID? Both say B42.'))
code('Where did the extra points come from?', 31, 32,
     step('db.add', 'The payment service sent the same event twice, and we added points both times.'))
code('Why use the event ID?', 35, 39,
     step('event.id', "Here's what I changed. Before we add any points, we record the event ID."),
     step('return', "If we've already seen that ID, we stop right here."),
     step('event.user', 'Why not use the customer ID? Because the same person can make another booking.'))
code('What if both copies arrive at once?', 22, 23,
     step('INSERT', 'Now, what if both copies arrive together? I let the database handle that.'),
     step('ON CONFLICT(id) DO NOTHING', 'Only the first insert succeeds. I ran two workers in parallel, and got ten points in total.'))
code('What if the points never land?', 35, 39,
     step('db.add', "There's one more catch. If we save the ID and this line fails, the retry gets skipped."),
     step('db.transaction()', "That's why both writes go in one transaction. If either one fails, we undo both."))
tickets('One payment. One reward.', True,
     step('2', 'I tested that by forcing the points update to fail, then sending the same event again.'),
     step('1', 'The retry worked. Ten points, exactly once.'))
scenes[0]["beats"][1]["spoken"] = "Then I got ten more. See that ID? Both say B forty-two."
data = dict(title="Booking rewards", lang="en-US",
            revision="Demo  /  bonus.py  ·  "+sha256(src).hexdigest()[:8],
            evidence="python3 examples/test_bonus.py -v · 4/4 passed · SQLite",
            scenes=scenes)
root.joinpath("bonus.json").write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n")
