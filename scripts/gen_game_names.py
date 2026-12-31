#!/usr/bin/env python3
"""Write the bridge's table of the game's interaction and decision names from the game's own files.

    python3 scripts/gen_game_names.py --game <install>/game            # writes bridge/include/game_names_<version>.inc
    python3 scripts/gen_game_names.py --game <install>/game --check    # exit 1 when the file differs from what it would write

The game keeps an entry by a hash of its name. The bridge reads the name itself from the entry; where that does not read, it
finds the hash in this table (bridge/src/name_tables.cpp), and a name that is missing there leaves the reply with a hash alone.
"""
import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ck3agent" / "server"))
import game_facts  # noqa: E402

TABLES = (("kInteractionNames", "character_interactions"), ("kDecisionNames", "decisions"))


def names(folder: Path) -> list:
    """The names of the blocks at the top of the folder's files."""
    out = set()
    for f in sorted(folder.rglob("*.txt")):
        depth = 0
        text = re.sub(r'"[^"\n]*"|#.*', "", f.read_text(encoding="utf-8-sig"))
        for m in re.finditer(r"[{}]|([\w.-]+)\s*=\s*(?=\{)", text):
            if m[1]:
                out |= {m[1]} if depth == 0 else set()
            else:
                depth += 1 if m[0] == "{" else -1
        if depth:
            raise SystemExit(f"{f}: a block that does not close")
    return sorted(out)


def render(game: Path, version: str) -> str:
    out = [f"// Written by scripts/gen_game_names.py from the files of CK3 {version}. Do not edit."]
    for table, folder in TABLES:
        found = names(game / "common" / folder)
        if not found:
            raise SystemExit(f"no names in {game / 'common' / folder}")
        out += [f"static const char* const {table}[] = {{", *(f'    "{n}",' for n in found), "};"]
    return "\n".join(out) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--game", required=True, type=Path)
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    version = game_facts.version_of(a.game)
    if not version:
        raise SystemExit(f"{a.game} does not say its version")
    target = ROOT / "bridge/include" / f"game_names_{version.replace('.', '_')}.inc"
    text = render(a.game, version)
    if a.check:
        same = target.is_file() and target.read_text(encoding="utf-8") == text
        print(f"{target.name}: {'same' if same else 'DIFFERS from the files'}")
        return 0 if same else 1
    target.write_text(text, encoding="utf-8")
    print(f"wrote {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
