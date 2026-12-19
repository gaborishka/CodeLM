from bonus import Ledger, award, before
from collections import namedtuple
from concurrent.futures import ThreadPoolExecutor
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest import TestCase, main
from unittest.mock import patch

Event = namedtuple("Event", "id user")
payment = Event("B42", "Ivan")


class BonusTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = temp.name + "/ledger.sqlite"
        self.db = Ledger(self.path)
        self.addCleanup(self.db.conn.close)

    def total(self):
        return self.db.conn.execute("SELECT SUM(amount) FROM points").fetchone()[0]

    def test_before(self):
        before(self.db, payment)
        before(self.db, payment)
        self.assertEqual(self.total(), 20)

    def test_same_user(self):
        award(self.db, payment)
        award(self.db, payment)
        award(self.db, Event("B43", "Ivan"))
        self.assertEqual(self.total(), 20)

    def test_parallel(self):
        ready = Barrier(2, timeout=5)

        def deliver():
            db = Ledger(self.path)
            try:
                ready.wait()
                award(db, payment)
            finally:
                db.conn.close()

        with ThreadPoolExecutor(2) as pool:
            jobs = [pool.submit(deliver) for _ in range(2)]
            for job in jobs:
                job.result()
        self.assertEqual(self.total(), 10)

    def test_retry(self):
        with patch.object(self.db, "add", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                award(self.db, payment)
        award(self.db, payment)
        self.assertEqual(self.total(), 10)


if __name__ == "__main__":
    main()
