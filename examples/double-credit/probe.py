"""Run the real functions of examples/bonus.py and print the tables after each step.

From the repository root: python3 examples/double-credit/probe.py
"""
import os
import subprocess
import sys
from collections import namedtuple
from contextlib import nullcontext
from pathlib import Path
from sqlite3 import connect
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bonus import Ledger, award, before  # noqa: E402

Event = namedtuple("Event", "id user")
GROUP = {"old": "Old code", "fix": "Fixed code", "bare": "No transaction", "real": "Fixed code",
         "new": "Fixed code", "late": "Fixed code"}


def chip(n, key):
    """Name a delivery by its event ID, so the ID stays on screen."""
    return f"delivery {n}|{key} " + ("first" if n == 1 else "retry")


def show(name, path, db, waiting=(), handled=()):
    """Print one state. A second connection sees only what is saved, so it tells saved rows apart."""
    ids = "SELECT id FROM seen ORDER BY rowid"
    rows = "SELECT user, amount FROM points ORDER BY rowid"
    other = connect(path)
    saved_ids = other.execute(ids).fetchall()
    saved_rows = len(other.execute(rows).fetchall())
    other.close()
    settled = len(handled) == 2 and not waiting   # One payment must end as ten points.
    seen = [f"seen {i}|{i}=" + ("saved" if (i,) in saved_ids else "not saved yet !wait")
            for i, in db.conn.execute(ids)]
    points = db.conn.execute(rows).fetchall()
    print(f"@@codelm {name}")
    print("Deliveries:", ", ".join(waiting))
    if name.startswith("late"):                   # The first delivery came before the release.
        print("Old code:", ", ".join(handled[:1]))
        handled = handled[1:]
    print(f"{GROUP[name.split()[0]]}:", ", ".join(handled))
    print("Seen IDs:", ", ".join(seen))
    print("Points table:", ", ".join(f"row {n}|{user}=+{amount}" + (" !bad" if n > 1 else "" if n <= saved_rows else " !wait")
                                     for n, (user, amount) in enumerate(points, 1)))
    total = sum(amount for _, amount in points)
    print(f"Balance: points={total}" + (" !bad" if settled and total != 10 else ""), flush=True)


def deliver(kind, path, functions, ids):
    """Give each delivery to its function in turn. The wrappers only print."""
    db = Ledger(path)
    done = []
    show(f"{kind} start", path, db, [f"{chip(1, ids[0])}=waiting"])
    real_claim = db.claim
    for n, (function, key) in enumerate(zip(functions, ids), 1):
        if n > 1:
            show(f"{kind} again", path, db, [f"{chip(n, key)}=waiting !active"], done)

        def claim(value, n=n):
            new = real_claim(value)
            note = "new ID !active" if new else "seen before !dim"
            show(f"{kind} claim {n}", path, db, [], done + [f"{chip(n, value)}={note}"])
            return new

        db.claim = claim
        function(db, Event(key, "customer"))
        rows = db.conn.execute("SELECT COUNT(*) FROM points").fetchone()[0]
        done.append(f"{chip(n, key)}=" + ("added nothing !dim" if rows <= len(done) else "added 10 again !bad" if done else "added 10 !good"))
        show(f"{kind} done {n}", path, db, [], done)
    db.conn.close()


def die(kind, path):
    """In a child process: award() claims the ID, then the process ends before the points."""
    db = Ledger(path)
    if kind == "bare":
        db.transaction = nullcontext

    def add(user, amount):
        show(f"{kind} claimed", path, db, [], [f"{chip(1, 'B42')}=new ID !active"])
        os._exit(7)

    db.add = add
    award(db, Event("B42", "customer"))


def crash(kind, path):
    db = Ledger(path)
    show(f"{kind} start", path, db, [f"{chip(1, 'B42')}=waiting"])
    db.conn.close()
    child = subprocess.run([sys.executable, __file__, "die", kind, path], timeout=30)
    assert child.returncode == 7, child.returncode

    db = Ledger(path)
    crashed = f"{chip(1, 'B42')}=process died !bad"
    show(f"{kind} crashed", path, db, [], [crashed])
    show(f"{kind} again", path, db, [f"{chip(2, 'B42')}=waiting !active"], [crashed])
    if kind == "bare":
        db.transaction = nullcontext
    award(db, Event("B42", "customer"))
    rows = db.conn.execute("SELECT COUNT(*) FROM points").fetchone()[0]
    note = "added 10 !good" if rows else "added nothing !bad"
    show(f"{kind} retried", path, db, [], [crashed, f"{chip(2, 'B42')}={note}"])
    db.conn.close()


if __name__ == "__main__":
    if sys.argv[1:2] == ["die"]:
        die(*sys.argv[2:])
    with TemporaryDirectory() as folder:
        deliver("old", folder + "/old.sqlite", [before, before], ["B42", "B42"])
        deliver("fix", folder + "/fix.sqlite", [award, award], ["B42", "B42"])
        crash("bare", folder + "/bare.sqlite")
        crash("real", folder + "/real.sqlite")
        deliver("new", folder + "/new.sqlite", [award, award], ["B42", "B43"])
        deliver("late", folder + "/late.sqlite", [before, award], ["B42", "B42"])
