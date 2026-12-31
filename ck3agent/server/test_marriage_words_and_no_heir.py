"""A match refused without words tells no cause; a ruler nobody inherits is not told his realm passes intact."""
import re

import pytest

import news
from test_ready_calls_asked import GAME, HIM, ME, Rig

SON, BRIDE = 36303, 40001
FLAG = "has_been_offered_as_concubine"


# ── 1. the offer of a concubine to somebody else ────────────────────────────────────────────────────────────────────

def _block(text, name):
    at = text.index(f"\n{name} = {{") + 1
    depth = 0
    for i in range(text.index("{", at), len(text)):
        depth += {"{": 1, "}": -1}.get(text[i], 0)
        if not depth:
            return re.sub(r"#[^\n]*", "", text[at:i + 1])


@pytest.mark.skipif(not GAME.is_dir(), reason="the game's files are not here")
def test_control_the_game_asks_the_mark_of_an_ai_ruler_only():
    text = (GAME / "common/scripted_triggers/00_marriage_triggers.txt").read_text(encoding="utf-8-sig")
    said = re.sub(r"\s+", " ", _block(text, "marriage_interaction_valid_target_trigger"))
    assert ("trigger_if = { limit = { scope:actor = { is_ai = yes } } NOR = { scope:secondary_actor = { has_character_flag = "
            f"{FLAG} }} scope:secondary_recipient = {{ has_character_flag = {FLAG} }} }} }}") in said
    assert said.count(FLAG) == 2                    # nowhere else in it: a player's match is not asked about the mark


def _checked(monkeypatch, marked):
    """The listing in a world where BRIDE was (marked) or was not offered to a third ruler these five days: the bridge's
    query_interaction_check runs the interaction's whole validity as an AI ruler (ai_eval_hook.cpp CTX_VALIDATE)."""
    def check(p):
        rows = [{**{k: x[k] for k in ("target_id", "secondary_actor_id", "secondary_recipient_id")},
                 **({"sendable": False, "refused_by": "interaction_not_valid_for_target",
                     "failed_check": "is_valid_showing_failures_only"} if marked and x["secondary_recipient_id"] == BRIDE else
                    {"sendable": True, "answer": "yes", "accept_score": 20.0})} for x in p["pairs"]]
        return {"success": True, "status": "done", "result": {"results": rows}}

    def who(p):
        n = int(p.get("character_id") or ME)
        return {"success": True, "id": n, "alive": True, "name": f"N{n}", "gold": 500.0, "age": 20 if n in (SON, BRIDE) else 45,
                "is_female": n == BRIDE, "spouses": [{"id": 9, "alive": True}] if n in (ME, HIM) else [], "faith_key": "catholic",
                "children": [SON] if n == ME else [], "father_id": ME if n == SON else HIM if n == BRIDE else 0,
                "has_realm": n in (ME, HIM), "house_id": 7 if n in (ME, SON) else 8}
    return Rig(monkeypatch, {
        "query_character": who, "query_interaction_check": check,
        "query_marriage_candidates": {"success": True, "actor_id": ME, "sort": "military", "sex": "female", "candidates": [
            {"id": BRIDE, "age": 20, "is_ruler": False, "court_of": HIM, "court_tier": 3, "kin_of_court": "child"}]}}
    ).call("inspect", {"subject": "marriage"})["result"]


def test_control_the_match_is_listed_with_its_answer(monkeypatch):
    assert [c["id"] for c in _checked(monkeypatch, False)["candidates"]] == [BRIDE]


def test_a_match_refused_on_the_mark_reads_as_one_refused_on_anything_else_without_words(monkeypatch):
    """The game refuses him the match, so it cannot be offered; what the refusal was is one of many, never the mark."""
    import parity_reads as P
    said = _checked(monkeypatch, True)
    assert "concubine" not in str(said) and "is_valid_showing" not in str(said)
    for stage in ("hardcoded", "is_shown", "is_valid", "is_valid_showing_failures_only", "unattributed"):
        r = {"result": {"results": [{"sendable": False, "refused_by": "interaction_not_valid_for_target", "failed_check": stage}]}}
        got = P.received("query_interaction_check", {"actor_id": ME, "interaction_type": "arrange_marriage_interaction"}, r, [ME])
        assert got["result"]["results"][0]["failed_check"] == P.UNWORDED
    worded = [{"failed_check": "is_valid", "engine_reason": "too close kin"}, {"failed_check": "ai_accept"}]
    assert P.unworded(worded) == worded
    assert "detail" not in P.unworded({"failed_check": "is_valid", "detail": "NOT has_character_flag = has_been_offered_as_concubine"})


# ── 2. nobody to inherit ────────────────────────────────────────────────────────────────────────────────────────────

HELD = [(518, "d_munster", 3), (519, "c_thomond", 2)]


def _heirless(monkeypatch, tool, args, heir=0):
    """The bridge's replies for a ruler whose titles' lines are empty (query_handlers.cpp: the simulation answers "no heirs
    found on primary title", the map and the line name nobody), or whose line starts with `heir`."""
    news.reset()
    line = [{"position": 1, "character_id": heir, "name": "Brian"}] if heir else []

    def who(p):
        n = int(p.get("character_id") or ME)
        return {"success": True, "id": n, "alive": True, "name": f"N{n}", "gold": 90.0, "age": 41 if n == ME else 20,
                "children": [heir] if heir and n == ME else [], "father_id": ME if heir and n == heir else 0, "is_female": False,
                "ruler_tier": 3 if n == ME else 0, "primary_title_id": 518, "primary_title_key": "d_munster", "traits": [],
                "has_realm": n == ME, "liege_id": 0, "top_liege_id": n, "house_id": 7, "dynasty_id": 7, "health": 4.5}
    titles = [{"title_id": t, "title_key": k, "tier": n, "succession_law": "confederate_partition", "title_division": "partition",
               "projected_heir_id": heir or -1, "splits_away": False} for t, k, n in HELD]
    sim = {"success": True, "character_id": ME, "primary_title_id": 518, "primary_title_tier": 3, "partition_heirs": [heir],
           "player_heir": {"character_id": heir, "name": "Brian", "is_partition": True}, "not_settled": [], "heirs": [
        {"character_id": heir, "name": "Brian", "is_player_heir": True, "titles": [{"title_id": t, "key": k, "tier": n, "settled": True}
                                                                                    for t, k, n in HELD]}]}
    return Rig(monkeypatch, {
        "query_character": who,
        "query_succession_simulation": sim if heir else {"success": False, "error": "no heirs found on primary title"},
        "query_title_succession_map": {"success": True, "character_id": ME, "primary_title_id": 518, "primary_title_tier": 3,
                                       "primary_heir_id": heir or -1, "titles": titles, "any_splits": False, "status": "ok"},
        "query_title_succession": {"success": True, "title_id": 518, "title_key": "d_munster", "heir_count": len(line), "heirs": line,
                                   "title_laws": [], "succession_order": "inheritance", "title_division": "partition"},
        "query_succession": {"success": True, "character_id": ME, "primary_title_id": 518, "titles": [], "status": "ok"},
        "query_title_hierarchy": {"success": True, "character_id": ME, "held_titles": [
            {"title_id": t, "key": k, "name": k, "tier": n} for t, k, n in HELD]},
        "query_realm_laws": {"success": True, "character_id": ME, "active_laws": [
            {"law_id": 1, "name": "confederate_partition_succession_law", "group_name": "succession_order_laws"},
            {"law_id": 2, "name": "male_preference_law", "group_name": "succession_gender_laws"}]}}).call(tool, args)["result"]


PLACES = [("succession_plan", {}, lambda r: r), ("observe", {"depth": "brief"}, lambda r: r["succession"])]


@pytest.mark.parametrize("tool,args,part", PLACES)
def test_control_an_only_son_inherits_whole(monkeypatch, tool, args, part):
    said = part(_heirless(monkeypatch, tool, args, heir=SON))
    assert said["outcome"] == "intact" and said["primary_heir"]["id"] == SON


@pytest.mark.parametrize("tool,args,part", PLACES)
def test_a_realm_nobody_inherits_does_not_pass_intact(monkeypatch, tool, args, part):
    """succession_verdict.verdict says undetermined; partition_forecast.apply writes "intact" and one heir over it."""
    said = part(_heirless(monkeypatch, tool, args))
    assert said["outcome"] != "intact" and said["passes_intact"] is not True and said["eligible_heir_count"] == 0, said
