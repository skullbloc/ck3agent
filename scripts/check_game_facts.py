#!/usr/bin/env python3
"""Hold every rule and price the toolkit states against the game's own files of the version it is for.

    python3 scripts/check_game_facts.py --game <install>/game

Runs each server test file that reads the game's files in a process of its own, on the folder named, whose version must be game_facts.FACTS_FOR.
Exit 0 only when all passed and none skipped for want of the files. A release build runs it first.
"""
import argparse
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "ck3agent" / "server"
sys.path.insert(0, str(SERVER))
import game_facts  # noqa: E402

#: no fact left unread: tests of the 1.18.3.1 binary's own bytes, and of a page written for that version
NO_FACT = re.compile(r"another build|not the pinned build|no binary|stands as it was declared")

#: how a test comes by the game's files: the folder's variable, the server's own finder, the mark of tests that need them, or
#: one of the server's modules that read them (every module that asks for the folder: test_ai_terms.py holds the list to that)
READERS = ("event_policy", "event_prices", "faction_letters", "opinion_text", "seat_events", "shown")
READS_THE_FILES = re.compile(r"CK3_GAME_DIR|game_dir\(|\bneeds_game\b|\b(" + "|".join(READERS) + r")\b")
#: and one that stands beside its script
BESIDE = [f for f in [ROOT / "scripts" / "test_read_order_effects.py"] if f.is_file()]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--game", required=True, type=Path)
    ap.add_argument("--jobs", type=int, default=6, help="how many test files run at a time")
    a = ap.parse_args()
    have = game_facts.version_of(a.game)
    if have != game_facts.FACTS_FOR:
        print(f"the files at {a.game} are of {have}, the tables are for {game_facts.FACTS_FOR}")
        return 2
    texts = {f: f.read_text(encoding="utf-8") for f in SERVER.glob("test_*.py")}
    # a helper that a test file runs may be named like one and hold no test
    files = sorted(f for f, t in texts.items() if READS_THE_FILES.search(t) and re.search(r"^\s*(async )?def test_", t, re.M)) + BESIDE
    env = {**os.environ, "CK3_GAME_DIR": str(a.game.resolve()), "PYTHONDONTWRITEBYTECODE": "1"}

    def one(f: Path) -> tuple:
        """(is every fact of the file read and right, how many tests passed); prints what is not."""
        r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-rfs", "--tb=line", str(f)],
                           cwd=ROOT, env=env, capture_output=True, text=True)
        out = r.stdout.splitlines()
        bad = [x for x in out if x.startswith(("FAILED", "ERROR")) or x.startswith("SKIPPED") and not NO_FACT.search(x)]
        if r.returncode and not bad:
            bad = [f"{f.name}: exit {r.returncode} {' '.join((out or r.stderr.splitlines())[-1:])}"]
        for x in bad:
            print(x[:220], flush=True)
        passed = re.search(r"(\d+) passed", out[-1] if out else "")
        return not bad, int(passed[1]) if passed else 0

    with ThreadPoolExecutor(a.jobs) as pool:
        got = list(pool.map(one, files))
    ok = all(good for good, _n in got) and any(n for _good, n in got)
    print(f"{len(files)} files, {sum(n for _good, n in got)} tests passed, game {have}: "
          f"{'every table agrees with the files' if ok else 'NOT GREEN'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
