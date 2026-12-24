"""Create the demonstration using exact excerpts from the tested example."""
from pathlib import Path
import json
from hashlib import sha256

root = Path(__file__).parent
src = root.joinpath("bonus.py").read_bytes()
lines = src.decode().splitlines()
tests = root.joinpath("test_bonus.py").read_text().splitlines()
scenes = []


def step(target, say):
    return dict(target=target, say=say)


def code(title, a, b, *beats):
    scenes.append(dict(title=title, source=f"bonus.py  ·  {a}–{b}",
                       code="\n".join(lines[a-1:b]), beats=beats))


def part(a, b, target, file="bonus.py", **fields):
    source = lines if file == "bonus.py" else tests
    span = f"{a}–{b}" if b > a else str(a)
    return dict(fields, source=f"{file}  ·  {span}",
                code="\n".join(source[a-1:b]), target=target)


def detail(*panes, why=None):
    """Attach the code behind the latest scene."""
    scenes[-1]["detail"] = dict(**({"why": why} if why else {}), panes=list(panes))


def tickets(title, end, *beats):
    scenes.append(dict(title=title, tickets=["B42", "+10", "points"],
                       resolved=end, beats=beats))

tickets('One payment. Two rewards.', False,
     step('1', 'I paid for one booking and got ten points.'),
     step('2', 'Then I got ten more. See that ID? Both say B42.'))
code('Where did the extra points come from?', 31, 32,
     step('db.add', 'The payment service sent the same event twice, and we added points both times.'))
detail(part(35, 39, 'db.claim(event.id)', label='Now'),
       part(24, 27, '20', 'test_bonus.py', label='Test of the old behavior'),
       why='The old handler had no memory of earlier events, so every delivery looked new.')
code('Why use the event ID?', 35, 39,
     step('event.id', "Here's what I changed. Before we add any points, we record the event ID."),
     step('return', "If we've already seen that ID, we stop right here."),
     step('event.user', 'Why not use the customer ID? Because the same person can make another booking.'))
detail(part(31, 32, 'db.add', label='Before'),
       part(29, 33, 'Event("B43", "Ivan")', 'test_bonus.py', label='Test'),
       why='A customer ID would also block the second legitimate booking. The test pays for B42 twice and B43 once, and expects 20 points.')
code('What if both copies arrive at once?', 22, 23,
     step('INSERT', 'Now, what if both copies arrive together? I let the database handle that.'),
     step('ON CONFLICT(id) DO NOTHING', 'Only the first insert succeeds. I ran two workers in parallel, and got ten points in total.'))
detail(part(20, 25, 'rowcount == 1', label='The whole method'),
       part(35, 50, 'ready.wait()', 'test_bonus.py', label='Test with two workers'),
       why='Checking first and inserting later would leave a moment when both copies look new. One INSERT decides the winner, and rowcount tells us who won.')
code('What if the points never land?', 35, 39,
     step('db.add', "There's one more catch. If we save the ID and this line fails, the retry gets skipped."),
     step('db.transaction()', "That's why both writes go in one transaction. If either one fails, we undo both."))
detail(part(14, 18, 'BEGIN IMMEDIATE', label='The transaction'),
       part(52, 57, 'side_effect=RuntimeError', 'test_bonus.py', label='Test'),
       why='The test makes the points update raise an error. It does not kill the process.')
tickets('One payment. One reward.', True,
     step('2', 'I tested that by forcing the points update to fail, then sending the same event again.'),
     step('1', 'The retry worked. Ten points, exactly once.'))
detail(part(52, 57, 'side_effect=RuntimeError', 'test_bonus.py', label='The test I ran'))
checks = [
    part(37, 37, 'event.id', kind='assumption',
         ask='Does the payment service reuse the same event ID when it sends an event again?',
         why='I assumed it does. When I sent a repeat with a new ID, the customer got 20 points instead of 10.'),
    part(31, 32, 'db.add', kind='gap',
         ask='Can an event paid before this release arrive again after it?',
         why='The old handler never recorded event IDs. I ran the old handler and then the new one on B42, and got 20 points.'),
    part(14, 18, 'yield', kind='untested',
         ask='Is a simulated error enough, or do you need a test that kills the process?',
         why='I only tested an exception between the two writes. SQLite should roll back after a crash, but I did not run that case.'),
]
scenes[0]["beats"][1]["spoken"] = "Then I got ten more. See that ID? Both say B forty-two."
data = dict(title="Booking rewards", lang="en-US",
            revision="Demo  /  bonus.py  ·  "+sha256(src).hexdigest()[:8],
            evidence="python3 examples/test_bonus.py -v · 4/4 passed · SQLite",
            scenes=scenes, checks=checks)
root.joinpath("bonus.json").write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n")
