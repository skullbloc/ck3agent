"""How the game shares a dead ruler's titles under a partition law, as a pure model (game version 1.18.3.1).

Read from the program itself, not fitted to any recorded death. bridge/include/partition_share.h is the same algorithm in C++; test_partition_model.py holds
both to the same worked cases.

The steps (`share`):
  1. The heirs, the player heir first: one from each child's branch, the first of the branch who can inherit
     (`branch_heirs`). An heir who already holds a higher rank than the ruler's primary title takes no part.
  2. Confederate partition only, and a duchy or higher primary title: every unheld title of the primary title's rank that
     he may create joins the titles to share (`created`).
  3. The player heir gets the capital county and its baronies, the primary title, and the capital's own duchy and kingdom
     when held.
  4. From the primary title's rank down to counties: the titles of that rank go one at a time to whoever has the fewest
     (ties: the earlier heir), the player heir first while he is under the law's minimum share. The heir takes the title
     with the best score: 2 for each county he already holds in it, less 1 for each county another heir holds in it (ties:
     the earlier title). With a title a younger heir takes everything not yet given that lies in it de jure.
  5. After each rank every younger heir who has something leaves the sharing.
  6. What is left goes to the player heir.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

COUNTY, DUCHY = 2, 3
#: common/defines/00_defines.txt NCharacter.PARTITION_SCORE_PER_OWN_COUNTY / _OTHER_COUNTY
SCORE_PER_OWN_COUNTY, SCORE_PER_OTHER_COUNTY = 2, 1
FIXED = 100000


@dataclass
class Title:
    id: int
    tier: int
    parent: Optional[int] = None       # its de jure liege title
    landless: bool = False             # no county lies in it de jure (a titular title)
    kept_out: bool = False             # the title's own flag that keeps it out of the sharing


@dataclass
class Heir:
    id: int
    tier: int = 0                      # rank of his own highest title, 0 unlanded
    in_realm: bool = False             # a vassal, at any depth, of the ruler
    titles: list = field(default_factory=list)      # ids he holds, highest first
    counties: list = field(default_factory=list)    # ids of the counties he and his vassals hold
    may_take: bool = True              # False: his titles would leave a realm whose law forbids it


def in_title(titles: dict, t: int, whole: int) -> bool:
    """t lies in `whole` de jure (never of itself)."""
    if t == whole:
        return False
    seen = 0
    while t in titles and seen < 8:
        t, seen = titles[t].parent, seen + 1
        if t == whole:
            return True
    return False


def share(titles: dict, held: list, heirs: list, capital: Optional[int], realm_counties: list,
          created: list = (), minimum_share: int = 0, own: int = SCORE_PER_OWN_COUNTY,
          other: int = SCORE_PER_OTHER_COUNTY) -> dict:
    """{title id: heir id}. titles: every Title named here and their de jure lieges; held: his titles, the primary one
    first, in the game's order; heirs: Heir rows, the player heir first; minimum_share: fixed point, 50000 for a half.
    {} when the scores or the capital are not read."""
    if not heirs or not held or own <= 0 or other <= 0:
        return {}
    primary, top = held[0], titles[held[0]].tier
    order = list(held) + [c for c in created if c not in held]
    first = heirs[0]
    if capital is None:
        return {}
    got: dict = {t: None for t in order}
    pool = [h for i, h in enumerate(heirs) if i == 0 or h.tier <= top]
    lands = {h.id: list(h.counties) for h in pool}

    def give(t, h):
        if t in got:
            got[t] = h.id

    give(capital, first)
    for t in order:
        if titles[t].tier < COUNTY and titles[t].parent == capital:
            give(t, first)
    give(primary, first)
    up = titles[capital].parent
    while up in titles and titles[up].tier < top:
        give(up, first)
        up = titles[up].parent
    lands[first.id] += [t for t in order if titles[t].tier == COUNTY and got[t] == first.id]

    total = 0
    for tier in range(top, COUNTY - 1, -1):
        free = []
        for t in order:
            x = titles[t]
            if x.tier != tier or x.kept_out:
                continue
            if tier != COUNTY and (x.landless or not any(in_title(titles, c, t) for c in realm_counties)):
                continue
            total += 1
            if got[t] is None:
                free.append(t)
        pool = [h for i, h in enumerate(pool) if i == 0 or h.may_take or h.tier < tier]
        count = {}

        def counts(t):
            x = titles[t]
            return x.tier >= tier and not (tier == COUNTY and x.tier > COUNTY) and not x.landless

        for h in pool:
            n = sum(1 for t in h.titles if counts(t)) if h.in_realm else 0
            if h is first:
                n += sum(1 for t in order if got[t] == first.id and counts(t))
            count[h.id] = n
        while free:
            pick = first
            if minimum_share <= 0 or (total and count[first.id] * FIXED // total >= minimum_share):
                for h in pool[1:]:
                    if count[h.id] < count[pick.id]:
                        pick = h
            best, best_score = None, 0
            for t in free:
                s = 0
                for h in pool:
                    n = sum(1 for c in lands[h.id] if in_title(titles, c, t))
                    s += n * own if h is pick else -n * other
                if best is None or s > best_score:
                    best, best_score = t, s
            give(best, pick)
            free.remove(best)
            count[pick.id] += 1
            if pick is not first:
                for t in order:
                    if got[t] is None and in_title(titles, t, best):
                        got[t] = pick.id
        pool = [h for h in pool if h is first or count[h.id] <= 0]
    return {t: (h if h is not None else first.id) for t, h in got.items()}


# who shares -----------------------------------------------------------------------------------------------------------

MALE_ONLY, MALE_PREFERENCE, EQUAL, FEMALE_PREFERENCE, FEMALE_ONLY = range(5)


@dataclass
class Person:
    id: int
    alive: bool = True
    female: bool = False
    barred: bool = False               # a trait that blocks inheritance, or a realm priest: he and his branch are passed over
    birth: int = 0
    children: list = field(default_factory=list)


def branch_heirs(kids: list, gender: int, youngest_first: bool = False, chosen: int = 0) -> list:
    """One heir id from each child's branch, eldest child first; `chosen` (the designated heir) first of all. The branch
    of a dead child counts. Children of the less favoured sex share only when nobody of the favoured
    one can inherit."""
    line, out, opened = [], [], [True]
    if gender not in range(5):
        return out

    def rank(p):
        if chosen and p.id == chosen:
            return 1
        return {MALE_ONLY: -1 if p.female else 1, MALE_PREFERENCE: 0 if p.female else 1, EQUAL: 1,
                FEMALE_PREFERENCE: 1 if p.female else 0, FEMALE_ONLY: 1 if p.female else -1}[gender]

    def ordered(v):
        v = sorted(v, key=lambda p: p.birth)
        return v[::-1] if youngest_first else v

    def add(p):
        if p.alive and p.id not in line:
            line.append(p.id)
            if opened[0]:
                out.append(p.id)
                opened[0] = False

    def walk(v, favoured, top):
        for p in v:
            k = rank(p)
            if p.barred or k < 0 or (favoured and k == 0):
                continue
            if favoured or k == 0:
                add(p)
            walk(ordered(p.children), favoured, False)
            if top:
                opened[0] = True

    kids = sorted(ordered(kids), key=lambda p: not chosen or p.id != chosen)
    walk(kids, True, True)
    opened[0] = not line
    walk(kids, False, opened[0])
    return out


# titles made at the death (confederate partition) ----------------------------------------------------------------------

def counties_needed(n: int, share_fixed: int) -> int:
    """Counties needed out of n: more than the share."""
    return share_fixed * n // FIXED + 1


def creation(tier: int, have: int, n: int) -> str:
    """'yes', 'no' or 'depends' (on the ruler's legitimacy level, which takes up to 25 points off the half asked for a
    duchy or kingdom and up to 15 off the 80% asked above: script value create_title_counties_percentage)."""
    if n <= 0 or have <= 0 or tier < DUCHY:
        return "no"
    full, least = (80000, 65000) if tier >= 5 else (50000, 25000)
    if have >= counties_needed(n, full):
        return "yes"
    return "no" if have < counties_needed(n, least) else "depends"
