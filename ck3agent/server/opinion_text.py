"""The words of an opinion's reasons, as the game's tooltip prints them.

The script's name for a reason can say more than its words: `lover_abandoned_me_opinion` reads "Abandoned Me", and
`murder_partner_opinion` "Mischievous". The words are read from the installed game's English text
(common/opinion_modifiers names each reason, localization/english gives its words).
"""
from __future__ import annotations

import re
from typing import Any, Optional

import game_text as _GT

UNREAD = "a reason whose words are not read here"
_LINE = re.compile(r'^\s*([\w.\-]+):\d*\s*"(.*)"', re.M)
_NAMES: Optional[dict] = None


def _plain(text: str, loc: dict, depth: int = 0) -> str:
    text = re.sub(r"\$([\w.\-]+)\$", lambda m: _plain(loc.get(m[1], ""), loc, depth + 1) if depth < 4 else "", text)
    text = re.sub(r"\[GetTrait\(\s*'(\w+)'\s*\)[^\]]*\]", lambda m: loc.get("trait_" + m[1], m[1].replace("_", " ")), text)
    text = re.sub(r"\[(\w+)\|\w+\]", lambda m: m[1].replace("_", " "), text)
    text = re.sub(r"\[[^\]]*\]|#!|#\w+ ", "", text)
    return " ".join(text.split())


def names() -> dict:
    """{a reason's script name: its words}; {} when the game's files do not read (asked again next time)."""
    global _NAMES
    if _NAMES is not None:
        return _NAMES
    import seat_events as _SE  # noqa: PLC0415
    root = _SE.game_dir()
    if root is None:
        return {}
    try:
        keys: set = set()
        for f in (root / "common" / "opinion_modifiers").glob("*.txt"):
            keys |= set(re.findall(r"^([\w\-]+)\s*=\s*\{", _GT.read(f), re.M))
        loc: dict = {}
        for f in (root / "localization" / "english").rglob("*.yml"):
            loc.update(_LINE.findall(_GT.read(f)))
    except OSError:
        return {}
    if not keys or not loc:
        return {}
    _NAMES = {k: w for k in keys if (w := _plain(loc.get(k, ""), loc))}
    return _NAMES


def words(key: Any) -> str:
    return names().get(str(key)) or UNREAD
