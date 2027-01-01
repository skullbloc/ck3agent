"""Events that open in the same words are told by one name, and take no rule."""
import re

import pytest

import event_twins as ET
import faction_letters as FL
import opinion_text as OT
import parity_reads as P
from test_ai_terms import GAME

needs_game = pytest.mark.skipif(not GAME.is_dir(), reason="the game's files are not on this machine")


def test_every_member_is_told_by_the_groups_first_name_and_takes_no_rule():
    assert len(ET.GROUPS) > 100 and len(ET.TOLD_AS) == sum(len(g.split()) for g in ET.GROUPS)      # in one group only
    for g in ET.GROUPS:
        first, *rest = g.split()
        for k in rest:
            assert P.undisclosed({"event": k, "options": [k + ".a"]}) == P.undisclosed({"event": first, "options": [first + ".a"]})
            assert FL.window_shut(k) == FL.window_shut(first) == ET.SAME_WORDS


def test_control_an_event_of_its_own_words_keeps_its_name():
    for k in ("stress_threshold.1001", "health.10120", "x_health.1012", "1067.1.20"):
        assert ET.told(f"a {k}.a b") == f"a {k}.a b"


def test_control_an_event_of_its_own_words_keeps_options_written_with_anothers_name():
    row = {"event": "secrets.0108", "applied": {"index": 0, "option": "secrets.0106.likes_negative"}, "options": ["secrets.0106.likes_negative"]}
    assert "secrets.0106" in ET.TOLD_AS and P.undisclosed({"picks": [row]}) == {"picks": [row]}
    assert P.undisclosed(["secrets.0106"]) == ["secrets.0103"]


@needs_game
def test_the_list_holds_every_pair_the_games_files_have():
    words = {}
    for f in (GAME / "localization/english").rglob("*.yml"):
        words.update(re.findall(r'^ ([\w.\-]+):\d* "(.*)"', f.read_text(encoding="utf-8-sig", errors="replace"), re.M))

    def text(k, n=0):
        return re.sub(r"\$([\w.\-]+)\$", lambda m: text(m[1], n + 1) if n < 5 else m[0], words.get(k, k))

    def field(body, name):
        m = re.search(rf"^\t{name}\s*=\s*(\{{.*?^\t\}}|\S+)", body, re.M | re.S)
        keys = [] if not m else [m[1]] if m[1][0] != "{" else re.findall(r"desc\s*=\s*([\w.\-]+)", m[1])
        return frozenset(map(text, keys))

    seen, by = {}, {}
    for f in (GAME / "events").rglob("*.txt"):
        src = re.sub(r"#.*", "", f.read_text(encoding="utf-8-sig", errors="replace"))
        for key, body in re.findall(r"^([\w\-]+\.\d+)\s*=\s*\{(.*?)^\}", src, re.M | re.S):
            if key.startswith(("debug", "test_")) or re.search(r"^\thidden\s*=\s*yes", body, re.M):
                continue
            opts = "".join(re.findall(r"^\toption\s*=\s*\{.*?^\t\}", body, re.M | re.S))
            said = frozenset(map(text, re.findall(r"^\t\tname\s*=\s*([\w.\-]+)", opts, re.M) + re.findall(r"^\t\t\ttext\s*=\s*([\w.\-]+)", opts, re.M)))
            if said:
                seen[key] = (field(body, "title"), said)
                for d in field(body, "desc"):
                    by.setdefault(d, set()).add(key)
    pairs = {(a, b) for ks in by.values() for a in ks for b in ks if a < b
             and (seen[a][0] & seen[b][0] or not seen[a][0] | seen[b][0]) and seen[a][1] & seen[b][1]}
    assert ("intrigue_scheme_ongoing.5015", "yearly.4051") in pairs and len(pairs) > 200
    assert [p for p in sorted(pairs) if ET.TOLD_AS.get(p[0]) is None or ET.TOLD_AS.get(p[0]) != ET.TOLD_AS.get(p[1])] == []


@needs_game
def test_a_reason_is_told_in_the_tooltips_words():
    assert OT.words("murder_partner_opinion") == "Mischievous" and OT.words("lover_abandoned_me_opinion") == "Abandoned Me"
    assert OT.words("slept_with_spouse_discovered_opinion") == OT.words("slept_with_spouse_exposed_opinion")
    assert not [w for w in OT.names().values() if re.search(r"[\[\]$#]", w)]


def test_a_reason_whose_words_do_not_read_is_not_named(monkeypatch):
    monkeypatch.setattr(OT, "names", lambda: {})
    said = P.received("query_opinion_breakdown", {"actor_id": 5, "target_id": 6}, {"success": True, "total_opinion": -9, "active_modifiers": [
        {"modifier": "murder_partner_opinion", "value": -9}]}, [5])
    assert said["active_modifiers"] == [{"modifier": OT.UNREAD, "value": -9}]
