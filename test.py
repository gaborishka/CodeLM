"""Run every test at once: python3 test.py"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import re
import subprocess
import sys
import time

root = Path(__file__).resolve().parent
jobs = [["examples/test_bonus.py"], *([p.name] for p in sorted(root.glob("test_*.py")) if p.name != "test_film.py")]
# The browser tests are the slow ones, so each runs in its own process.
film = (root/"test_film.py").read_text(encoding="utf8")
jobs = [["test_film.py", "FilmTests."+name] for name in re.findall(r"def (test_\w+)", film)]+jobs


def run(job):
    start = time.monotonic()
    done = subprocess.run([sys.executable, "-B", *job], cwd=root, capture_output=True, text=True)
    return done, time.monotonic()-start


with ThreadPoolExecutor(max(2, min(8, (os.cpu_count() or 4)//2))) as pool:
    failed = unseen = 0
    for job, (done, seconds) in zip(jobs, pool.map(run, jobs)):
        skipped = "skipped" in done.stderr.splitlines()[-1]
        print(f"{'FAILED' if done.returncode else 'skipped' if skipped else 'passed'}  {' '.join(job)}  {seconds:.1f} s")
        unseen += skipped
        if done.returncode:
            failed += 1
            print(done.stderr)
if unseen:
    print(f"{unseen} skipped, because no Chrome was found. The player and the film were not tested.")
sys.exit(1 if failed else 0)
