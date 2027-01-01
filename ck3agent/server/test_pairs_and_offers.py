"""Two events the game shows alike and tells apart by their number alone (a genuine informant's plan and a planted one), and
an offer held longer than the game holds one for a player. The real server or gateway, with a recording stand-in bridge."""
import json
import re
from pathlib import Path

import pytest

import parity_reads
import proposals as P
import shown as SH
from test_ai_terms import GAME, ME, Rig, _blocks
from test_proposals import KING, SENDER, _one, do, sent

needs_game = pytest.mark.skipif(not GAME.is_dir(), reason="the game's files are not on this machine")
INFORMANT = "events/lifestyles/intrigue_lifestyle/intrigue_scheming_events.txt"
GENUINE, PLANTED = "intrigue_scheming.1802", "intrigue_scheming.1803"
SAID: dict = {}         # (option, one of them came) -> what was said of the two


@needs_game
def test_the_game_shows_the_two_informants_alike_to_a_ruler_of_little_intrigue():
    got = _blocks((GAME / INFORMANT).read_text(encoding="utf-8-sig"))
    words = {}
    for f in (GAME / "localization/english").rglob("*.yml"):
        words.update(re.findall(r'^ (intrigue_scheming\.180\d\.[ab]):\d* "(.*)"', f.read_text(encoding="utf-8-sig"), re.M))
    shown = []
    for key in (GENUINE, PLANTED):
        title = re.search(r"^\s*title = (\S+)", got[key], re.M)[1]
        shown.append((title, re.findall(r"desc = (\S+(?:decent_skill|fallback)_desc)", got[key]),
                      [words[o] for o in re.findall(r"^\t\tname = (\S+)", got[key], re.M)]))
    assert shown[0] == shown[1] and shown[0][1] and len(shown[0][2]) == 2, shown


@needs_game
@pytest.mark.parametrize("met", [(), (GENUINE,), (PLANTED,), (GENUINE, PLANTED)])
@pytest.mark.parametrize("option", ["a", "b"])
def test_no_rule_tells_a_planted_plan_from_a_genuine_one(monkeypatch, option, met):
    """Whichever of the two came, or neither, a rule on either name is answered in the same words, and the bridge is given
    none. Once one came the name told, which is the first's for both, has its own answer; it is the same whichever came."""
    said, wrote = [], []
    for event in (GENUINE, PLANTED):
        SH.reset()
        SH.note_picks({"picks": [{"character_id": ME, "event": e, "applied": {"key": e + ".a"}} for e in met]})
        rig = Rig(monkeypatch)
        text = json.dumps(rig.do("event_rule", {"op": "set", "event": event, "answer": "option", "option": f"{event}.{option}"}))
        said.append(text.replace(event, "EVENT"))
        sent = [p for a, p in rig.sent if a == "set_event_rule"]
        assert not [p for p in sent if p["op"] == "set"], sent
        wrote.append([p["op"] for p in sent])
    SH.reset()
    if not met:
        assert said[0] == said[1] and wrote[0] == wrote[1], (said, wrote)
    SAID.setdefault((option, bool(met)), set()).add((said[0], said[1]))
    assert len(SAID[(option, bool(met))]) == 1, SAID


def test_a_reply_names_the_planted_plan_as_it_names_the_genuine_one():
    def row(key):
        return {"event": key, "option": f"{key}.a", "options": [f"{key}.a", f"{key}.b"]}
    assert json.dumps(parity_reads.undisclosed(row(PLANTED))) == json.dumps(parity_reads.undisclosed(row(GENUINE)))


@needs_game
def test_no_offer_is_held_longer_than_the_game_holds_one():
    text = (GAME / "common/defines/00_defines.txt").read_text(encoding="utf-8-sig")
    days = int(re.search(r"CHARACTER_INTERACTION_EXPIRATION_DAYS = (\d+)", text)[1])
    mod = Path(__file__).resolve().parents[1] / "proposal_mod/ck3agent_proposals/common/script_values/ck3agent_proposal_values.txt"
    steps = int(re.search(r"ck3agent_proposal_lapse_steps = (\d+)", mod.read_text(encoding="utf-8-sig"))[1])
    assert P.HARD_LAPSE_DAYS <= days and steps * 10 <= days


def test_an_offer_past_the_games_sixty_days_is_not_accepted(monkeypatch, tmp_path):
    game, gw, pid, _ = _one(monkeypatch, tmp_path, "negotiate_alliance_interaction")
    game.date, game.offers[pid]["age_days_min"] = "1067.01.20", 370
    said = do(gw, "answer_proposal", proposal_id=pid, answer="accept")
    assert not sent(gw, P.T_ANSWER) and SENDER not in game.alliances.get(KING, ()), said["verdict"]
