"""Minimal SQLite example. Both tables use the same connection."""
from contextlib import contextmanager
from sqlite3 import connect


class Ledger:
    def __init__(self, path):
        self.conn = connect(path, isolation_level=None)
        self.conn.executescript("""
            CREATE TABLE IF NOT EXISTS seen(id TEXT PRIMARY KEY NOT NULL);
            CREATE TABLE IF NOT EXISTS points(user TEXT, amount INTEGER);
        """)

    @contextmanager
    def transaction(self):
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            yield

    def claim(self, key):
        sql = """
            INSERT INTO seen VALUES (?)
            ON CONFLICT(id) DO NOTHING
        """
        return self.conn.execute(sql, (key,)).rowcount == 1

    def add(self, user, amount):
        self.conn.execute("INSERT INTO points VALUES (?, ?)", (user, amount))


def before(db, event):
    db.add(event.user, 10)


def award(db, event):
    with db.transaction():
        if not db.claim(event.id):
            return
        db.add(event.user, 10)
