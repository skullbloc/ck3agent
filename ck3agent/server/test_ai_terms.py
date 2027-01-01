"""Acts the game's files make easier for a ruler its AI runs (ai_terms.py): the lists against the game's own files, the two
sides' tables against each other, and the calls themselves through the real MCP server with a recording stand-in bridge."""
import asyncio
import json
import os
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ai_terms as A  # noqa: E402
import mcp_server as M  # noqa: E402
import redesign as R  # noqa: E402

GAME = Path(os.environ.get("CK3_GAME_DIR") or Path.home() / ".local/share/Steam/steamapps/common/Crusader Kings III/game")
INCLUDE = Path(__file__).resolve().parents[2] / "bridge/include"
ME, HIM, THIRD, FOURTH = 39445, 38660, 70001, 70002


# -- the lists against the game -----------------------------------------------------------------------------------------

def _blocks(text):
    """{name: body} of the `name = { ... }` blocks at the top level of a script text."""
    text, at, out = re.sub(r"#.*", "", text), 0, {}
    for m in re.finditer(r"([\w:.\-]+)\s*=\s*\{", text):
        if m.start() < at:
            continue
        depth, at = 0, m.end() - 1
        while at < len(text):
            depth += (text[at] == "{") - (text[at] == "}")
            at += 1
            if not depth:
                break
        out[m[1]] = text[m.end():at - 1]
    return out


def _files(folder):
    out = {}
    for f in sorted((GAME / "common" / folder).rglob("*.txt")):
        out.update(_blocks(f.read_text(encoding="utf-8-sig", errors="replace")))
    return out


def _reads_ai(folder, skip):
    """The names in `folder` whose blocks other than `skip` read is_ai, themselves or by a trigger or a value they name."""
    named = {**_files("scripted_triggers"), **_files("script_values")}
    words = {n: set(re.findall(r"[A-Za-z_]\w*", b)) for n, b in named.items()}
    ai = {n for n, w in words.items() if "is_ai" in w} - NEUTRAL
    while True:
        more = {n for n, w in words.items() if n not in ai and n not in NEUTRAL and w & ai}
        if not more:
            break
        ai |= more
    out = set()
    for name, body in _files(folder).items():
        for key, block in _blocks(body).items():
            if not re.search(skip, key) and set(re.findall(r"[A-Za-z_]\w*", block)) & (ai | {"is_ai"}):
                out.add(name)
    return out


#: Triggers and values that read is_ai and give the seat's ruler nothing a player has not: the two hard-difficulty rules (a
#: seated game plays the normal one), the wars' border rule and what a war of expansion asks of an AI attacker alone.
NEUTRAL = {"common_cb_cost_multiplier_core", "neighboring_county_or_viking_conquest_trigger", "ai_aggressive_cb_constraints",
           "ai_land_expansion_cb_constraints", "ai_naval_expansion_cb_constraints"}

needs_game = pytest.mark.skipif(not (GAME / "common/decisions").is_dir(), reason="no game files here")


@needs_game
def test_every_decision_that_reads_who_runs_the_ruler_is_on_a_list():
    found = _reads_ai("decisions", r"^ai_|effect|picture|widget")
    assert len(found) > 60
    assert found - A.SHUT_DECISIONS - set(A.OPEN_DECISIONS) == set()
    assert not A.SHUT_DECISIONS & set(A.OPEN_DECISIONS)
    known = set(_files("decisions"))
    assert (A.SHUT_DECISIONS | set(A.OPEN_DECISIONS)) <= known, "a name the game does not have"


def _flat(body):
    """The words of a block outside its nested blocks."""
    out, depth = "", 0
    for c in body:
        depth += c == "{"
        out += c if not depth else ""
        depth -= c == "}"
    return " ".join(out.split())


@needs_game
def test_every_decision_no_call_can_ever_take_is_closed_and_no_other_is_said_to_be_so():
    """Two ways: the game's files against the two lists. The seat's take runs ai_potential."""
    rows = {n: _blocks(b) for n, b in _files("decisions").items()}
    never = {n for n, b in rows.items() if re.search(r"\balways = no\b", _flat(b.get("ai_potential", "")))}
    unshown = {n for n, b in rows.items() if re.search(r"\balways = no\b|\bdebug_only = yes\b", _flat(b.get("is_shown", "")))}
    assert never - A.CLOSED_DECISIONS == A.NEVER_DECISIONS
    assert unshown - A.CLOSED_DECISIONS - A.NEVER_DECISIONS == A.UNSHOWN_DECISIONS


@needs_game
def test_five_of_the_games_decisions_against_stress_are_closed():
    import ruler_health
    stress = set(ruler_health.STRESS_DECISIONS)
    assert (len(stress & A.SHUT_DECISIONS), len(stress)) == (5, 14) and stress <= set(_files("decisions"))


@needs_game
def test_the_declaration_counts_the_closed_decisions_as_the_code_does():
    import game_facts
    import ruler_health
    page = Path(__file__).resolve().parents[2] / "docs/declaration-munster-r4.md"
    if game_facts.FACTS_FOR != "1.18.3.1":
        pytest.skip("the page counts the lists of 1.18.3.1, and stands as it was declared")
    if not page.is_file():
        pytest.skip("the page is not in this tree")
    text = page.read_text()
    stress = set(ruler_health.STRESS_DECISIONS)
    said = (f"{len(A.SHUT_DECISIONS)} of the game's {len(_files('decisions'))} are closed: {len(A.CLOSED_DECISIONS)} whose terms",
            f"{len(A.NEVER_DECISIONS)} the game never lets a ruler its AI runs take",
            f"{len(A.UNSHOWN_DECISIONS)} it shows to no player")
    assert all(s in text for s in said), said
    assert (len(stress & A.SHUT_DECISIONS), len(stress)) == (5, 14) and "Five of the 14 against stress" in text


@pytest.mark.parametrize("name", sorted(A.NEVER_DECISIONS | A.UNSHOWN_DECISIONS))
def test_a_decision_that_can_never_be_taken_is_not_said_to_be_open_later(name):
    for said in (A.closed_decision(name), R._decision_row({"id": name, "valid": True, "failures": ["ai_potential_not_met"]})
                 ["blocked"]["summary"]):
        assert "not open" in said and "another time" not in said and "terms" not in said


@needs_game
def test_every_casus_belli_that_reads_who_runs_the_attacker_is_on_a_list():
    found = _reads_ai("casus_belli_types", r"^ai_|^on_|effect|desc|name|icon")
    assert len(found) > 30
    listed = A.CLOSED_CBS | A.PLAYER_TERM_CBS | set(A.OPEN_CBS)
    assert found - listed - A.SCRIPT_CBS == set()
    assert listed <= set(_files("casus_belli_types"))
    assert not A.CLOSED_CBS & (A.PLAYER_TERM_CBS | set(A.OPEN_CBS)) and not A.UNREAD_CBS & A.EASIER_CBS


@needs_game
def test_the_wars_that_ask_an_ai_attacker_for_more_ask_nothing_of_a_player_alone():
    """NEUTRAL's: every question stands behind `is_ai = yes`, so none is passed over for the seat's ruler."""
    named = _files("scripted_triggers")
    for name in sorted(n for n in NEUTRAL if n.startswith("ai_")):
        body = " ".join(named[name].split())
        assert re.match(r"trigger_if = \{ limit = \{ scope:attacker = \{ is_ai = yes (is_governor = yes )?\} \}", body), name
        assert set(_blocks(named[name])) == {"trigger_if"} and "is_ai = no" not in body, name


def test_the_check_of_the_games_facts_runs_every_test_of_a_module_that_reads_them():
    here = Path(__file__).resolve().parent
    script = here.parents[1] / "scripts/check_game_facts.py"
    if not script.is_file():
        pytest.skip("the script is not in this tree")
    listed = re.search(r"^READERS = \((.*)\)", script.read_text(encoding="utf-8"), re.M)[1]
    readers = {f.stem for f in here.glob("*.py") if not f.name.startswith("test_") and f.name != "conftest.py"
               and "game_dir(" in f.read_text(encoding="utf-8")}
    assert readers == set(re.findall(r"\w+", listed))


@needs_game
@pytest.mark.parametrize("name", ["gen_ai_term_lists.py", "gen_game_names.py"])
def test_the_generated_lists_are_what_the_generator_finds(name):
    """--check of the scripts: the decisions and wars that ask who runs a ruler and are on no list read by hand; and the names
    the bridge gives an interaction or decision whose own name does not read."""
    script = Path(__file__).resolve().parents[2] / "scripts" / name
    if not script.is_file():
        pytest.skip("the script is not in this tree")
    import subprocess
    r = subprocess.run([sys.executable, str(script), "--game", str(GAME), "--check"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


@needs_game
def test_the_wars_a_player_may_wage_on_a_neighbour_only_are_the_ones_asked_it():
    found = set()
    for name, body in _files("casus_belli_types").items():
        b = " ".join(_blocks(body).get("allowed_against_character", "").split())
        if "is_ai = no" in b and "any_neighboring_top_liege_realm_owner" in b:
            found.add(name)
    asked = set(re.findall(r'\{"(\w+)", "NOT_BORDERING"', (INCLUDE / "script_templates.h").read_text()))
    assert found == asked


@needs_game
def test_every_casus_belli_only_a_script_starts_is_refused():
    groups = {g for g, body in _files("casus_belli_groups").items()
              if re.search(r"can_only_start_via_script\s*=\s*yes", body)} | {"debug"}
    found = {cb for cb, body in _files("casus_belli_types").items() if set(re.findall(r"\n\s*group\s*=\s*(\w+)", body)) & groups}
    assert len(found) == 37 and found - A.CLOSED_CBS == A.SCRIPT_CBS
    assert not A.SCRIPT_CBS & (A.PLAYER_TERM_CBS | set(A.OPEN_CBS))


def test_the_bridge_and_the_server_keep_the_same_lists():
    h = (INCLUDE / "script_templates.h").read_text()
    body = h[h.index("kAiTermCbs[] = {"):]
    assert set(re.findall(r'"(\w+)"', body[:body.index("};")])) == A.CLOSED_CBS
    body = h[h.index("kScriptOnlyCbs[] = {"):]
    assert set(re.findall(r'"(\w+)"', body[:body.index("};")])) == A.SCRIPT_CBS
    body = h[h.index("kPlayerTerms[] = {"):]
    rows = re.findall(r'\{"(\w+)", "(\w+)"', body[:body.index("};")])
    assert {cb for cb, _w in rows} == A.PLAYER_TERM_CBS
    assert {w for _cb, w in rows} <= set(R.CB_PROBE_WHY)
    w = (INCLUDE / "interaction_window.h").read_text()
    body = w[w.index("kTitleRows[] = {"):]
    assert set(re.findall(r'\{"(\w+)"', body[:body.index("};")])) == set(R.TITLE_INTERACTIONS)
    assert re.search(r'kPairInteraction = "(\w+)"', w)[1] == R.PAIR_INTERACTION


# -- the calls ----------------------------------------------------------------------------------------------------------

class Rig:
    def __init__(self, monkeypatch):
        self.sent = []

        async def raw(state, action, params, timeout=0):
            p = dict(params or {})
            self.sent.append((action, p))
            if action == "get_bridge_state":
                return {"success": True, "sessions": [{"session_id": "s", "primary_character_id": ME, "claimed_character_ids": [ME]}]}
            if action == "query_character":
                who = int(p.get("character_id") or ME)
                return {"success": True, "id": who, "alive": True, "name": f"N{who}", "gold": 500.0, "faith_key": "catholic",
                        "primary_title_id": who % 1000, "house_id": 7, "dynasty_id": 8, "has_realm": True, "age": 30, "liege_id": 0, "top_liege_id": who}
            if action == "script_action" and p.get("template") == "own_standing":
                return {"success": True, "guard": "ran", "marks": ["READ"], "token": ""}
            return {"success": True}
        state = M.BridgeState()
        state.connected = True
        state._client = type("Client", (), {"session_id": "s"})()
        self.state = state
        monkeypatch.setattr(M, "_send_raw", raw)
        monkeypatch.setattr(M, "_get_state", lambda: state)

    def call(self, tool, args):
        out = asyncio.run(M.mcp.call_tool(tool, args))
        return json.loads("".join(getattr(x, "text", "") for x in (out[0] if isinstance(out, tuple) else out)))

    def do(self, intent, args):
        return self.call("do", {"intent": intent, "character_id": ME, "args": args})

    def writes(self):
        return [a for a, _p in self.sent if not a.startswith(("query_", "get_", "search_", "list_"))]


@pytest.mark.parametrize("args,reason", [
    ({"interaction": "ransom_interaction", "target_id": HIM, "secondary_recipient_id": THIRD}, "secondary_not_offered"),
    ({"interaction": "end_war_attacker_white_peace_interaction", "target_id": HIM, "secondary_actor_id": THIRD}, "secondary_not_offered"),
    ({"interaction": "gift", "target_id": HIM, "secondary_actor_id": THIRD}, "secondary_not_offered"),
    ({"interaction": "gift_interaction", "target_id": HIM, "title_id": 5}, "title_not_offered"),
    ({"interaction": "buy_claim_interaction", "target_id": HIM}, "title_required"),
    ({"interaction": "arrange_marriage_interaction", "target_id": HIM}, "pair_required"),
    ({"interaction": "arrange_marriage_interaction", "target_id": HIM, "secondary_actor_id": ME}, "pair_required"),
])
def test_a_person_or_title_the_window_does_not_ask_for_is_not_sent(monkeypatch, args, reason):
    rig = Rig(monkeypatch)
    said = rig.do("interact", args)
    assert said["blocked"]["raw_reason"] == reason
    assert rig.writes() == []


@pytest.mark.parametrize("args", [
    {"interaction": "arrange_marriage_interaction", "target_id": HIM, "secondary_actor_id": THIRD, "secondary_recipient_id": FOURTH},
    {"interaction": "buy_claim_interaction", "target_id": HIM, "title_id": 5},
    {"interaction": "ransom_interaction", "target_id": HIM},
])
def test_one_it_does_ask_for_goes_to_the_bridge_which_asks_whose_it_is(monkeypatch, args):
    rig = Rig(monkeypatch)
    rig.do("interact", args)
    assert "send_interaction" in rig.writes()


@pytest.mark.parametrize("decision", sorted(A.CLOSED_DECISIONS))
def test_a_closed_decision_is_not_sent_and_not_offered(monkeypatch, decision):
    rig = Rig(monkeypatch)
    for spelled in (decision, decision.upper(), f" {decision} "):
        said = rig.do("take_decision", {"decision": spelled})
        assert said["blocked"]["raw_reason"] == "decision_terms_for_ai"
    assert rig.writes() == []
    row = R._decision_row({"id": decision, "available": True})
    assert row["blocked"]["raw_reason"] == "decision_terms_for_ai"


def test_an_open_decision_is_sent(monkeypatch):
    rig = Rig(monkeypatch)
    rig.do("take_decision", {"decision": "convert_to_local_culture_decision"})
    assert "send_decision" in rig.writes()
    assert R._decision_row({"id": "convert_to_local_culture_decision", "available": True})["blocked"] is None


@pytest.mark.parametrize("cb", sorted(A.CLOSED_CBS | A.SCRIPT_CBS))
def test_a_closed_casus_belli_is_not_declared_and_not_offered(monkeypatch, cb):
    rig = Rig(monkeypatch)
    said = rig.call("declare_war", {"character_id": ME, "declare_args": {"target_id": HIM, "cb": cb}})
    assert said["blocked"]["raw_reason"] == "cb_terms_for_ai"
    assert rig.writes() == []
    assert R._cb_dispatch_shape({"cb_key": cb, "target_mode": 0})["dispatch_supported"] is False


def test_the_door_refuses_both_whatever_tool_asks(monkeypatch):
    rig = Rig(monkeypatch)
    for action, params in (("send_decision", {"character_id": ME, "decision_type": "create_holy_order_decision"}),
                           ("script_action", {"actor_id": ME, "template": "declare_war", "cb": "imperial_expedition_cb"}),
                           ("declare_war", {"actor_id": ME, "casus_belli": "imperial_expedition_cb"})):
        assert asyncio.run(M._send_and_wait(rig.state, action, params))["error"] == "not_a_player_action"
    assert rig.writes() == []
    asyncio.run(M._send_and_wait(rig.state, "list_decisions_annotated", {"character_id": ME, "decisions": ["create_holy_order_decision"]}))
    assert rig.sent[-1][0] == "list_decisions_annotated"


def test_the_game_s_word_for_a_war_on_one_who_does_not_border_is_told():
    said = R.declare_game_says(["PROBED", "PROBE_BARE_OK", "WHY_NOT_BORDERING"])
    assert said["failed"][0]["gate"] == "cb_invalid_for_target" and "border" in said["failed"][0]["game_says"]


@pytest.mark.parametrize("action", ["query_opinion", "query_opinion_breakdown"])
def test_an_opinion_without_its_other_side_is_of_the_seats_ruler_not_of_character_0(monkeypatch, action):
    rig = Rig(monkeypatch)
    asyncio.run(M._send_and_wait(rig.state, action, {"actor_id": HIM, "target_id": 0}))
    asyncio.run(M._send_and_wait(rig.state, action, {"target_id": HIM}))
    assert [(p["actor_id"], p["target_id"]) for a, p in rig.sent if a == action] == [(HIM, ME), (ME, HIM)]


def test_a_check_spelled_as_a_text_sends_nothing(monkeypatch):
    rig = Rig(monkeypatch)
    said = rig.do("men_at_arms", {"action": "recruit", "maa_type": "light_horsemen", "check": "true"})
    assert said["blocked"]["raw_reason"] == "check_not_boolean" and rig.writes() == []


@pytest.mark.parametrize("sign", ["\x7f", "\x85", "\u200b", "\u202e", "\ufeff", "\x00"])
def test_a_name_with_a_sign_that_does_not_show_is_not_sent(monkeypatch, sign):
    rig = Rig(monkeypatch)
    rig.do("take_decision", {"decision": "create_holy_order_decision" + sign})
    assert rig.writes() == []


def test_a_title_of_minus_five_is_no_title(monkeypatch):
    rig = Rig(monkeypatch)
    said = rig.do("interact", {"interaction": "buy_claim_interaction", "target_id": HIM, "title_id": -5})
    assert said["blocked"]["raw_reason"] == "title_required" and rig.writes() == []


@needs_game
def test_the_bridge_arrests_no_adventurer_whose_journey_the_game_asks_only_a_player_about():
    can_send = _blocks(_files("character_interactions")["imprison_interaction"])["can_send"]
    m = re.search(r"trigger_if\s*=\s*\{\s*limit\s*=\s*\{\s*scope:actor\s*=\s*\{\s*is_ai\s*=\s*no\s*\}\s*\}(.*?)trigger_else\s*=",
                  can_send, re.S)
    gov = re.search(r"has_government\s*=\s*(\w+)", m[1])[1]
    assert re.search(r"is_travelling\s*=\s*no", m[1]) and "is_travelling" not in can_send[m.end():]
    assert f'government == "{gov}"' in (INCLUDE / "interaction_window.h").read_text()
    assert R.map_raw_reason("adventurer_arrest_not_checked")["gate"] == "target_ineligible"
