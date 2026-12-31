// partition_share.h: how the game shares a dead ruler's titles under a partition law, engine-free.
//
// Read from the program (game version 1.18.3.1): re/findings/re_succession_partition.md has the evidence and the grade of
// every step. ck3agent/server/partition_model.py is the same algorithm in Python; both are held to the same worked
// cases (test/test_partition_share.cpp, ck3agent/server/test_partition_model.py).
//
// The steps:
//   1. branch_heirs(): one heir from each child's branch, the first of the branch who can inherit; the player heir first.
//      An heir whose own rank is above the ruler's primary title takes no part.
//   2. creation(): under confederate partition an unheld title of the primary title's rank (duchy or higher) that the
//      ruler may create joins the titles to share.
//   3. The player heir gets the capital county and its baronies, the primary title, and every held title of a lower rank
//      than the primary one that the capital lies in de jure.
//   4. From the primary title's rank down to counties, the titles of that rank go one at a time to whoever has the fewest
//      (ties: the earlier heir); the player heir comes first while he is under the law's minimum share. The heir takes
//      the title with the best score: `own` for each county he already holds in it, less `other` for each county another
//      heir holds in it (ties: the earlier title). With a title a younger heir also takes everything not yet given that
//      lies in it de jure.
//   5. After each rank a younger heir who has something leaves the sharing.
//   6. What is left goes to the player heir.
#pragma once

#include <algorithm>
#include <cstdint>
#include <map>
#include <vector>

namespace bridge::partition_share {

constexpr int COUNTY = 2, DUCHY = 3, KINGDOM = 4, EMPIRE = 5;
constexpr int64_t FIXED = 100000;
constexpr uint32_t NO_TITLE = 0xFFFFFFFF;   // 0 is a title's id, so it cannot stand for none

struct Title {
    int tier = 0;
    uint32_t parent = NO_TITLE;   // its de jure liege title
    bool landless = false;     // no county lies in it de jure
    bool kept_out = false;     // the title's own flag that keeps it out of the sharing
};
using Titles = std::map<uint32_t, Title>;

struct Heir {
    uint32_t id = 0;
    int tier = 0;                       // rank of his own highest title, 0 unlanded
    bool in_realm = false;              // a vassal of the ruler, at any depth
    std::vector<uint32_t> titles;       // titles he holds
    std::vector<uint32_t> counties;     // counties he and his vassals hold
    bool may_take = true;
};

struct Case {
    Titles titles;                      // every title named below, and their de jure lieges
    std::vector<uint32_t> held;         // the ruler's titles in the game's order, the primary one first
    std::vector<uint32_t> created;      // titles made at the death (creation)
    std::vector<Heir> heirs;            // the player heir first
    uint32_t capital = NO_TITLE;        // capital county
    std::vector<uint32_t> realm_counties;
    int64_t minimum_share = 0;          // the law's share for the player heir, fixed point (50000: a half)
    int32_t own = 0;                    // score for a county the heir holds; 0: unread
    int32_t other = 0;                  // score for a county another heir holds; 0: unread
};

inline const Title* find(const Titles& t, uint32_t id) {
    auto it = t.find(id);
    return it == t.end() ? nullptr : &it->second;
}

// t lies in `whole` de jure; never of itself
inline bool in_title(const Titles& titles, uint32_t t, uint32_t whole) {
    if (t == whole) return false;
    for (int depth = 0; depth < 8; depth++) {
        const Title* x = find(titles, t);
        if (!x || x->parent == NO_TITLE) return false;
        t = x->parent;
        if (t == whole) return true;
    }
    return false;
}

// title id -> heir id. Empty when an input the sharing needs is unread: the scores, the capital, the primary title.
inline std::map<uint32_t, uint32_t> share(const Case& in) {
    std::map<uint32_t, uint32_t> got;
    if (in.heirs.empty() || in.held.empty() || in.capital == NO_TITLE || in.own <= 0 || in.other <= 0) return got;
    const Titles& T = in.titles;
    const Title* prim = find(T, in.held[0]);
    if (!prim) return got;
    const int top = prim->tier;

    std::vector<uint32_t> order = in.held;
    for (uint32_t c : in.created)
        if (std::find(order.begin(), order.end(), c) == order.end()) order.push_back(c);
    for (uint32_t t : order) {
        if (!find(T, t)) return {};
        got[t] = 0;
    }

    struct Taker { const Heir* h; std::vector<uint32_t> counties; int count = 0; };
    std::vector<Taker> pool;
    for (size_t i = 0; i < in.heirs.size(); i++)
        if (i == 0 || in.heirs[i].tier <= top) pool.push_back({&in.heirs[i], in.heirs[i].counties});
    const uint32_t first = in.heirs[0].id;

    auto give = [&](uint32_t t, uint32_t h) { auto it = got.find(t); if (it != got.end()) it->second = h; };
    give(in.capital, first);
    for (uint32_t t : order)
        if (find(T, t)->tier < COUNTY && find(T, t)->parent == in.capital) give(t, first);
    give(in.held[0], first);
    if (const Title* cap = find(T, in.capital))
        for (uint32_t up = cap->parent; up != NO_TITLE;) {
            const Title* x = find(T, up);
            if (!x || x->tier >= top) break;
            give(up, first);
            up = x->parent;
        }
    for (uint32_t t : order)
        if (find(T, t)->tier == COUNTY && got[t] == first) pool[0].counties.push_back(t);

    int64_t total = 0;   // runs over all ranks, as in the game
    for (int tier = top; tier >= COUNTY; tier--) {
        std::vector<uint32_t> free;
        for (uint32_t t : order) {
            const Title& x = *find(T, t);
            if (x.tier != tier || x.kept_out) continue;
            if (tier != COUNTY) {
                bool any = false;
                for (uint32_t c : in.realm_counties) any = any || in_title(T, c, t);
                if (x.landless || !any) continue;
            }
            total++;
            if (!got[t]) free.push_back(t);
        }
        for (size_t i = pool.size(); i-- > 1;)
            if (!pool[i].h->may_take && pool[i].h->tier >= tier) pool.erase(pool.begin() + static_cast<long>(i));
        auto counts = [&](uint32_t t) {
            const Title* x = find(T, t);
            return x && x->tier >= tier && !(tier == COUNTY && x->tier > COUNTY) && !x->landless;
        };
        for (size_t i = 0; i < pool.size(); i++) {
            pool[i].count = 0;
            if (pool[i].h->in_realm)
                for (uint32_t t : pool[i].h->titles) pool[i].count += counts(t) ? 1 : 0;
            if (i == 0)
                for (uint32_t t : order) pool[i].count += got[t] == first && counts(t) ? 1 : 0;
        }
        while (!free.empty()) {
            size_t pick = 0;
            if (in.minimum_share <= 0 || (total && pool[0].count * FIXED / total >= in.minimum_share))
                for (size_t i = 1; i < pool.size(); i++)
                    if (pool[i].count < pool[pick].count) pick = i;
            size_t best = 0;
            int64_t best_score = 0;
            for (size_t f = 0; f < free.size(); f++) {
                int64_t s = 0;
                for (size_t i = 0; i < pool.size(); i++) {
                    int64_t n = 0;
                    for (uint32_t c : pool[i].counties) n += in_title(T, c, free[f]) ? 1 : 0;
                    s += i == pick ? n * in.own : -n * in.other;
                }
                if (f == 0 || s > best_score) { best = f; best_score = s; }
            }
            const uint32_t t = free[best], h = pool[pick].h->id;
            give(t, h);
            free.erase(free.begin() + static_cast<long>(best));
            pool[pick].count++;
            if (pick)
                for (uint32_t x : order)
                    if (!got[x] && in_title(T, x, t)) got[x] = h;
        }
        for (size_t i = pool.size(); i-- > 1;)
            if (pool[i].count > 0) pool.erase(pool.begin() + static_cast<long>(i));
    }
    for (auto& [t, h] : got)
        if (!h) h = first;
    return got;
}

// ── who shares ──────────────────────────────────────────────────────────────

// SSuccessionRule gender values
enum Gender : uint8_t { MALE_ONLY = 0, MALE_PREFERENCE = 1, EQUAL = 2, FEMALE_PREFERENCE = 3, FEMALE_ONLY = 4 };

struct Person {
    uint32_t id = 0;
    bool alive = false;
    bool female = false;
    bool barred = false;            // a trait that blocks inheritance, or a realm priest: he and his branch are passed over
    int32_t birth = 0;              // any number that grows with the birth date
    std::vector<Person> children;
};

// One heir from each child's branch, eldest child first (`youngest_first`: the reverse); `chosen`: the designated heir,
// first of all. The branch of a dead child counts: its first member who can inherit takes the share.
// Children of the less favoured sex share only when nobody of the favoured one can inherit.
inline std::vector<uint32_t> branch_heirs(std::vector<Person> kids, uint8_t gender, bool youngest_first = false,
                                          uint32_t chosen = 0) {
    std::vector<uint32_t> line, out;
    if (gender > FEMALE_ONLY) return out;
    bool open = true;
    // 1 favoured, 0 admitted after them, -1 shut out
    auto rank = [&](const Person& p) {
        if (chosen && p.id == chosen) return 1;
        switch (gender) {
            case MALE_ONLY: return p.female ? -1 : 1;
            case MALE_PREFERENCE: return p.female ? 0 : 1;
            case FEMALE_PREFERENCE: return p.female ? 1 : 0;
            case FEMALE_ONLY: return p.female ? 1 : -1;
            default: return 1;
        }
    };
    auto sorted = [&](std::vector<Person> v) {
        std::stable_sort(v.begin(), v.end(), [](const Person& a, const Person& b) { return a.birth < b.birth; });
        if (youngest_first) std::reverse(v.begin(), v.end());
        return v;
    };
    auto add = [&](const Person& p) {
        if (!p.alive || std::find(line.begin(), line.end(), p.id) != line.end()) return;
        line.push_back(p.id);
        if (open) { out.push_back(p.id); open = false; }
    };
    auto walk = [&](auto& self, const std::vector<Person>& v, bool favoured, bool top) -> void {
        for (const Person& p : v) {
            const int k = rank(p);
            if (p.barred || k < 0 || (favoured && k == 0)) continue;
            if (favoured || k == 0) add(p);
            self(self, sorted(p.children), favoured, false);
            if (top) open = true;
        }
    };
    kids = sorted(kids);
    if (chosen)
        std::stable_partition(kids.begin(), kids.end(), [&](const Person& p) { return p.id == chosen; });
    walk(walk, kids, true, true);
    open = line.empty();
    walk(walk, kids, false, open);
    return out;
}

// ── titles made at the death (confederate partition) ────────────────────────

enum class Creation { yes, no, depends };

// Counties needed out of `n` at a share in fixed point: more than the share.
inline int counties_needed(int n, int64_t share) { return static_cast<int>(share * n / FIXED) + 1; }

// Whether he has the counties to create a title of `tier` with `n` de jure counties, `have` of them his or his vassals'.
// The share is the script value create_title_counties_percentage: a half for a duchy or kingdom and 80% above, less up to
// 25 points (15 above a kingdom) for a high legitimacy level. The level is not an input: between the two it `depends`.
inline Creation creation(int tier, int have, int n) {
    if (n <= 0 || have <= 0 || tier < DUCHY) return Creation::no;
    const int64_t full = tier >= EMPIRE ? 80000 : 50000, least = tier >= EMPIRE ? 65000 : 25000;
    if (have >= counties_needed(n, full)) return Creation::yes;
    return have < counties_needed(n, least) ? Creation::no : Creation::depends;
}

}  // namespace bridge::partition_share
