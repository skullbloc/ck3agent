"""The sharing of a dead ruler's titles (partition_model.py) against what the game itself says of the same rulers.

The model comes from the program; fixtures/partition_cases.json only judges it. bridge/test/test_partition_share.cpp
holds the bridge's copy (bridge/include/partition_share.h) to the same file."""
from __future__ import annotations

import json
import os

import partition_model as M

CASES = json.load(open(os.path.join(os.path.dirname(__file__), "fixtures", "partition_cases.json")))

#: The cases the model does not reproduce, by index. 42: a clan ruler whose stored line fits the share of a law he no
#: longer has. 79: a death some time after the save it is judged against, where two counties went otherwise; why is not known.
MISSES = {42, 79}


def _case(c):
    titles = {i: M.Title(i, tier, liege, bool(landless), bool(out)) for i, tier, liege, landless, out in c["titles"]}
    heirs = [M.Heir(i, tier, bool(inside), titles_, counties) for i, tier, inside, titles_, counties in c["heirs"]]
    return titles, c["held"], heirs, c["capital"], c["realm"], c["created"], c["minimum_share"]


def _old(titles, held, heirs, own, other):
    """The sharing the bridge had before: scores by whether two titles are liege and vassal or siblings de jure."""
    dist = {h.id: [] for h in heirs}
    taken = {held[0]}
    dist[heirs[0].id].append(held[0])
    for t in held:
        if t not in taken and titles[t].parent == held[0]:
            dist[heirs[0].id].append(t)
            taken.add(t)

    def related(a, b):
        pa, pb = titles[a].parent, titles[b].parent
        return pa == b or pb == a or (pa is not None and pa == pb)

    for tier in range(titles[held[0]].tier, 1, -1):
        free = [t for t in held if titles[t].tier == tier and t not in taken]
        count = {h: sum(titles[t].tier == tier for t in v) for h, v in dist.items()}
        while free:
            to = min(dist, key=lambda h: count[h])
            best = max(free, key=lambda t: own * sum(related(t, a) for a in dist[to])
                       - other * sum(related(t, a) for h, v in dist.items() if h != to for a in v))
            dist[to].append(best)
            count[to] += 1
            taken.add(best)
            free.remove(best)
    return {t: h for h, v in dist.items() for t in v}


def test_the_model_names_the_heirs_the_game_names():
    wrong = {}
    for i, c in enumerate(CASES["cases"]):
        titles, held, heirs, capital, realm, created, minimum = _case(c)
        got = M.share(titles, held, heirs, capital, realm, created, minimum)
        bad = [t for t, h in c["want"] if got[t] != h]
        if bad:
            wrong[i] = bad
    assert set(wrong) == MISSES, wrong


def test_the_former_sharing_fails_the_same_cases():
    """The control: with the weights it read (6 and 1) and with the true ones (2 and 1), a quarter of the titles are wrong,
    so the cases tell the two algorithms apart and the weights alone were not the defect."""
    for own in (6, 2):
        n = bad = 0
        for c in CASES["cases"]:
            titles, held, heirs, *_ = _case(c)
            got = _old(titles, held, heirs, own, 1)
            want = [(t, h) for t, h in c["want"] if t in held]
            n += len(want)
            bad += sum(got[t] != h for t, h in want)
        assert bad > 0.2 * n, (own, bad, n)


def test_an_unread_score_gives_no_answer():
    titles, held, heirs, capital, realm, created, minimum = _case(CASES["cases"][0])
    assert M.share(titles, held, heirs, capital, realm, created, minimum, own=0) == {}
    assert M.share(titles, held, heirs, None, realm, created, minimum) == {}


def _person(d):
    return M.Person(d["id"], bool(d["alive"]), bool(d["female"]), bool(d["barred"]), d["birth"],
                    [_person(k) for k in d["children"]])


def test_who_shares():
    for c in CASES["branches"]:
        got = M.branch_heirs([_person(k) for k in c["children"]], c["gender"], bool(c["youngest_first"]), c["chosen"])
        assert got == c["heirs"], c["name"]


def test_what_the_law_may_create():
    for tier, have, n, want in CASES["creation"]:
        assert M.creation(tier, have, n) == want, (tier, have, n)


def test_the_recorded_creations():
    """Kings under confederate partition: each unheld kingdom of their realms, and whether it was created at the death.
    `yes` was created every time and `no` never; one of the four `depends` was (6 counties of 17: more than 35%)."""
    here = os.path.join(os.path.dirname(__file__), "fixtures")
    kings = json.load(open(os.path.join(here, "three_kings_to_their_deaths.json")))["kings"]
    seen = []
    for king, rec in kings.items():
        for c in rec["after"]["creation"]:
            events = [(what, who) for _, what, who in c["events"]]
            if ("inheritance", rec["forecast"]["primary_heir_id"]) in events:
                continue                                     # his primary title: held, not created
            seen.append((M.creation(4, c["n"], c["N"]), ("created", int(king)) in events))
    deaths = json.load(open(os.path.join(here, "recorded_partition_deaths_1079.json")))["deaths"]
    held = {"k_karnata", "k_ruthenia", "k_norway", "k_galicia-volhynia"}
    for rec in deaths.values():
        seen += [(M.creation(4, c["n"], c["N"]), c["created_at_death"]) for c in rec["creation"] if c["title"] not in held]
    assert {made for can, made in seen if can == "yes"} == {True}, seen
    assert {made for can, made in seen if can == "no"} == {False}, seen
    assert sorted(made for can, made in seen if can == "depends") == [False, False, False, True], seen
