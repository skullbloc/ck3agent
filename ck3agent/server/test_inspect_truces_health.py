"""inspect(subject="truces") and inspect(subject="health"): the two seat reads the Munster 1066 runs lacked.

Bridge replies are given in the shapes the bridge writes them: query_relations as do_query_relations emits
it (bridge/src/query_handlers.cpp: truces[] {target_id, end_date, end_date_raw, result_code, war_name?,
source}, truces_on_him[] {by_id, ...}), the Athlone row as a seated game recorded it (test_truce_reads.py);
query_character's name/age/health/traits/top_liege_id/primary_title_* and query_lifestyle's current_focus
as build_char_profile and do_query_lifestyle write them. Rules read from the game's own files are checked
against the install when one is present (CK3_GAME_DIR, or the default Steam path) and skipped otherwise.
"""
import asyncio
import os
import re
from pathlib import Path

import pytest

import redesign as R
import ruler_health as RH
import tool_text as TT
import truces as TR

GAME = Path(os.environ.get("CK3_GAME_DIR") or
            Path.home() / ".local/share/Steam/steamapps/common/Crusader Kings III/game")
ME, ATHLONE_LORD, HIS_LIEGE, RAIDER = 36124, 14492, 9001, 7777


def run(c):
    return asyncio.run(c)


def game_file(rel: str) -> str:
    p = GAME / rel
    if not p.is_file():
        pytest.skip(f"no game install at {GAME}")
    return p.read_text(encoding="utf-8-sig", errors="replace")


#: a seated game's relation-slot row (test_truce_reads.ATHLONE_TRUCE)
ATHLONE_TRUCE = {"target_id": ATHLONE_LORD, "end_date": "1097.05.15", "end_date_raw": 400160,
                 "result_code": 2, "war_name": "Dyflinner Claim on the Earldom of Athlone",
                 "source": "relation_slot"}
ON_ME = {"by_id": RAIDER, "end_date": "1096.01.10", "end_date_raw": 399665, "result_code": 1,
         "source": "relation_slot"}

CHARS = {
    ME: {"id": ME, "name": "Domnall", "alive": True, "age": 47, "health": 2.6, "top_liege_id": ME,
         "primary_title_key": "k_ireland", "primary_title_name": "Ireland",
         "traits": [{"id": 1, "name": "ill", "category": "other"}, {"id": 2, "name": "brave",
                                                                    "category": "personality"}]},
    ATHLONE_LORD: {"id": ATHLONE_LORD, "name": "Conchobar", "alive": True, "top_liege_id": HIS_LIEGE,
                   "primary_title_key": "c_athlone", "primary_title_name": "Athlone"},
    HIS_LIEGE: {"id": HIS_LIEGE, "name": "Toirdelbach", "alive": True, "top_liege_id": HIS_LIEGE,
                "primary_title_key": "d_connacht", "primary_title_name": "Connacht"},
    RAIDER: {"id": RAIDER, "name": "Sigurd", "alive": True, "top_liege_id": RAIDER,
             "primary_title_key": "k_norway", "primary_title_name": "Norway"},
}


class Gw:
    health = "ok"

    def __init__(self, relations=None, lifestyle=None, date="1095.05.15"):
        self.relations = relations
        self.lifestyle = lifestyle if lifestyle is not None else {"current_focus": "martial_strategy_focus"}
        self.date = date
        self.reads = []
        self.writes = []

    async def actor_gate(self):
        return None

    async def read(self, action, params=None):
        p = dict(params or {})
        self.reads.append((action, p))
        if action == "query_character":
            return dict(CHARS.get(int(p.get("character_id") or ME), {"error": "character_not_found"}))
        if action == "query_relations":
            return self.relations
        if action == "query_lifestyle":
            return self.lifestyle
        return {}

    async def read_many(self, reqs):
        return [await self.read(a, p) for a, p in reqs]

    async def write(self, action, params=None):
        self.writes.append((action, params))
        return {}

    def game(self):
        return {"tick": 1, "date": self.date, "paused": True}


def relations(truces, on_him):
    return {"action": "query_relations", "character_id": ME, "truces": truces, "truces_on_him": on_him,
            "truce_count": len(truces), "truce_on_him_count": len(on_him), "engine_list_ids": [],
            "engine_truce_probe": "ok"}


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.delenv("CK3_EPISODE_HORIZON_END", raising=False)
    TR.forget()
    yield
    TR.forget()


# ── truces ──────────────────────────────────────────────────────────────────────────────

def test_truces_is_an_inspect_subject_not_a_new_tool():
    assert "truces" in R.INSPECT_SUBJECTS and "health" in R.INSPECT_SUBJECTS
    assert "truces" in R._INSPECT_COMPOSED and "health" in R._INSPECT_COMPOSED


def test_truces_lists_both_directions_with_who_realm_and_days_left():
    gw = Gw(relations([ATHLONE_TRUCE], [ON_ME]))
    env = run(R.inspect_impl(gw, "truces"))
    assert env["ok"] is True, env
    res = env["result"]
    assert res["subject"] == "truces"
    [mine] = res["truces_held_by_you"]
    assert mine["with"]["id"] == ATHLONE_LORD and mine["with"]["name"] == "Conchobar"
    # his realm is his top liege's: Connacht, not his own county
    assert mine["with"]["realm"] == {"ruler_id": HIS_LIEGE, "ruler_name": "Toirdelbach",
                                     "title_key": "d_connacht", "title_name": "Connacht"}
    assert mine["held_by"] == "you" and mine["against"] == "him"
    assert mine["until"] == "1097.05.15" and mine["days_left"] == 730
    assert mine["from_war"]
    [theirs] = res["truces_on_you"]
    assert theirs["with"]["id"] == RAIDER and theirs["with"]["realm"]["title_key"] == "k_norway"
    assert theirs["held_by"] == "him" and theirs["against"] == "you"
    assert theirs["until"] == "1096.01.10" and theirs["days_left"] == 240
    assert res["counts"] == {"truces_held_by_you": 1, "truces_on_you": 1}
    assert ("query_relations", {"character_id": ME}) in gw.reads
    assert gw.writes == []


def test_truces_against_a_registered_episode_end(monkeypatch):
    monkeypatch.setenv("CK3_EPISODE_HORIZON_END", "1096.09.15")
    env = run(R.inspect_impl(Gw(relations([ATHLONE_TRUCE], [])), "truces"))
    [row] = env["result"]["truces_held_by_you"]
    assert row["outlasts_episode"] is True and row["episode_end"] == "1096.09.15"


def test_no_truces_is_two_empty_lists_not_unread():
    res = run(R.inspect_impl(Gw(relations([], [])), "truces"))["result"]
    assert res["truces_held_by_you"] == [] and res["truces_on_you"] == []
    assert "unread" not in res


@pytest.mark.parametrize("reply", [None, {}, {"error": "character_not_found"},
                                   {"truces": [{"target_id": 5}], "truce_count": 1}])
def test_a_reply_without_the_relation_slot_lists_is_unread_never_empty(reply):
    """No reply, an error, or an older bridge's reply (no truces_on_him: its list is not has_truce)."""
    res = run(R.inspect_impl(Gw(reply), "truces"))["result"]
    assert "unread" in res
    assert "truces_held_by_you" not in res and "truces_on_you" not in res


def test_engine_list_rows_are_not_truces():
    """Only relation-slot rows are the game's has_truce (truces.py's header); another source is dropped."""
    other = dict(ATHLONE_TRUCE, source="engine_list")
    res = run(R.inspect_impl(Gw(relations([other], [])), "truces"))["result"]
    assert res["truces_held_by_you"] == []


def test_the_rows_are_capped_and_the_rest_counted():
    rows = [dict(ATHLONE_TRUCE, target_id=100 + i) for i in range(TR.LIST_MAX + 3)]
    res = run(R.inspect_impl(Gw(relations(rows, [])), "truces"))["result"]
    assert len(res["truces_held_by_you"]) == TR.LIST_MAX
    assert res["truces_held_by_you_more"] == 3


# ── health ──────────────────────────────────────────────────────────────────────────────

def test_health_reads_health_traits_the_windows_word_and_the_medicine_lever():
    gw = Gw(relations([], []))
    env = run(R.inspect_impl(gw, "health"))
    assert env["ok"] is True, env
    res = env["result"]
    assert res["subject"] == "health" and res["character_id"] == ME
    assert "health" not in res and res["age"] == 47
    assert res["health_traits"] == ["ill"]
    assert "death_estimate" not in res, "player parity: no fitted death band"
    assert res["health_in_words"] == "Poor" and "warning" not in res
    assert res["lifestyle_focus"] == "martial_strategy_focus"
    lever = res["levers"]["medicine_focus"]
    # the envelope writes every do_call in the house shape {tool, args}
    assert lever["do_call"] == {"tool": "do", "args": {"intent": "lifestyle",
                                                       "args": {"focus": "learning_medicine_focus"}}}
    assert lever["effect"] == "health: Small Boost, learning +1 while it is the focus"
    assert lever["already_set"] is False and lever["replaces"] == "martial_strategy_focus"
    assert "for" not in lever
    assert res["levers"]["court_physician"]["writable"] is False
    assert gw.writes == []


def test_health_lever_already_set_and_focus_not_read():
    res = run(R.inspect_impl(Gw(lifestyle={"current_focus": "learning_medicine_focus"}), "health"))["result"]
    assert res["levers"]["medicine_focus"]["already_set"] is True
    res = run(R.inspect_impl(Gw(lifestyle={}), "health"))["result"]
    assert res["lifestyle_focus"] == "not read"
    assert res["levers"]["medicine_focus"]["already_set"] is None


def test_health_of_another_character_says_the_lever_is_your_rulers():
    res = run(R.inspect_impl(Gw(), "health", character_id=RAIDER))["result"]
    assert res["character_id"] == RAIDER
    assert "for" in res["levers"]["medicine_focus"]


def test_the_lever_is_the_existing_lifestyle_write():
    """The do call the read prints maps onto the bridge's set_lifestyle_focus with the focus key."""
    import tools as T
    lever = RH.medicine_lever(None, True, True)["do_call"]
    assert lever["intent"] in R.INTENTS
    act = R._intent_to_act_params(lever["intent"], lever["args"], ME)
    assert T.resolve_act(act) == ("set_lifestyle_focus", {"actor_id": ME, "focus": RH.MEDICINE_FOCUS})


def test_tool_text_names_both_subjects():
    assert "truces:" in TT.INSPECT and "health:" in TT.INSPECT
    assert RH.MEDICINE_FOCUS in TT.INSPECT


# ── the game's own files ────────────────────────────────────────────────────────────────

def test_medicine_focus_health_is_the_games():
    src = game_file("common/focuses/00_lifestyle_focuses.txt")
    block = src[src.index(f"{RH.MEDICINE_FOCUS} = {{"):]
    block = block[:block.index("auto_selection_weight")]
    m = re.search(r"health\s*=\s*([0-9.]+)", block)
    assert m and float(m.group(1)) == RH.MEDICINE_HEALTH


def test_what_the_physician_gives_and_the_recruit_route_are_the_games():
    src = game_file("common/court_positions/types/00_court_positions.txt")
    block = src[src.index("court_physician_court_position = {"):]
    block = block[:block.index("\n}")]
    scale = block[block.index("scaling_employer_modifiers = {"):block.index("scaling_employer_court_modifiers = {")]
    got = [int(x) for x in re.findall(r"epidemic_resistance = ([0-9]+)", scale)]
    assert tuple(got[:5]) == RH.PHYSICIAN_EPIDEMIC_RESISTANCE and "health" not in scale
    assert "+1 / 3 / 5 / 7 / 10" in RH.PHYSICIAN["effect"] and "health" not in RH.PHYSICIAN["effect"]
    dec = game_file("common/decisions/90_minor_decisions.txt")
    assert "recruit_court_position_decision = {" in dec and "value = hire_physician_decision" in dec
    assert "id = health.3001" in dec


def test_health_traits_are_the_games_health_category():
    src = game_file("common/traits/00_traits.txt")
    names, cur = set(), None
    for line in src.splitlines():
        m = re.match(r"^([a-z_0-9]+) = \{", line)
        if m:
            cur = m.group(1)
        elif line.startswith("\tcategory = health") and cur:
            names.add(cur)
    assert names == RH.HEALTH_TRAITS
