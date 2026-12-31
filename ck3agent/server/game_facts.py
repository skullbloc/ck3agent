"""Which game version the rules and prices written into this package are from.

What the toolkit says about the game's rules (a war's price, a decision that is closed, what a reparation costs) stands in
tables of this package and in bridge/include/script_templates.h. Each table has a test that reads the game's own files and
reds where they differ. Those tests ask for the files of FACTS_FOR and of no other version (conftest.py): with another
version, or none, they skip, and scripts/check_game_facts.py, which a release runs, counts a skip as a failure. A package
for a new game version changes FACTS_FOR, and then nothing passes that check until every table was held against the new
files.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

#: the version of the game's files the tables were last held against
FACTS_FOR = "1.21.2"


def version_of(game: Path) -> Optional[str]:
    """The version of the install whose `game` folder this is, None when it does not say."""
    try:
        v = json.loads((Path(game).parent / "launcher" / "launcher-settings.json").read_text(encoding="utf-8-sig")).get("rawVersion")
    except (OSError, ValueError, AttributeError):
        return None
    return v if isinstance(v, str) else None


def files_for_tests(asked: Optional[str], steam: Path) -> str:
    """The `game` folder the tests read: the one asked for or Steam's, if it is FACTS_FOR's; else one that does not exist."""
    game = Path(asked) if asked else steam
    return str(game) if version_of(game) == FACTS_FOR else str(Path("/no-game-files-of") / FACTS_FOR / "game")
