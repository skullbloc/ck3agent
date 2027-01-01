// test_realm_tally.cpp — NO GAME. realm_tally.h against a loop that asks, for one ruler, of every holder: is he above him?
//
// THE CLAIM: for every ruler R, Tally::total(R, demesne(R)) is R's own counties plus those of every holder with R
// somewhere in the chain above him, a king's or a vassal's alike; Tally::unresolved_for(R) counts the holders whose chain
// could not be finished and did not reach R; and a Tally is ONE walk however many rulers it answers.

#include "county_rule.h"
#include "liege_walk.h"
#include "realm_tally.h"
#include "tier_and_id.h"

#include <cstdio>
#include <cstdint>
#include <map>
#include <random>
#include <string>
#include <vector>

static int g_checks = 0;
static int g_fails  = 0;

static void check(bool ok, const char* what, const std::string& detail = "") {
    g_checks++;
    if (!ok) g_fails++;
    printf("  %-4s %s%s%s\n", ok ? "ok" : "FAIL", what, detail.empty() ? "" : " — ", detail.c_str());
}

struct Ch {
    uint32_t id;
    int demesne;
    uint32_t liege;   // 0: none
};

static int g_walks = 0;

struct World {
    std::vector<Ch> pop;
    std::map<uint32_t, size_t> at;
    void add(Ch c) { at[c.id] = pop.size(); pop.push_back(c); }
    bool lieges(size_t i, std::vector<uint32_t>* up) const {
        return liege_walk::chain(pop[i].id, i + 1, [&](size_t h) { return pop[h - 1].liege; },
                                 [&](uint32_t id) { auto it = at.find(id); return it == at.end() ? size_t(0) : it->second + 1; }, up);
    }
    realm_tally::Tally tally() const {
        return realm_tally::build([&](auto cb) { g_walks++; for (size_t i = 0; i < pop.size(); i++) cb(i); },
                                  [&](size_t i) { return pop[i].demesne; },
                                  [&](size_t i, std::vector<uint32_t>* up) { return lieges(i, up); });
    }
    // One ruler's count by itself, hop by hop.
    int reference(uint32_t r, int* unresolved) const {
        int total = 0;
        for (size_t i = 0; i < pop.size(); i++) {
            if (pop[i].demesne <= 0) continue;
            uint32_t cur = pop[i].id;
            bool his = cur == r, whole = false;
            for (int d = 0; d < 30; d++) {
                auto it = at.find(cur);
                if (it == at.end()) break;
                const uint32_t up = pop[it->second].liege;
                if (up == 0) { whole = true; break; }
                if (at.find(up) == at.end()) break;
                cur = up;
                his = his || cur == r;
            }
            if (his) total += pop[i].demesne;
            else if (!whole) (*unresolved)++;
        }
        return total;
    }
};

int main() {
    printf("test_realm_tally\n");
    std::mt19937 rng(20261117);
    int rounds_ok = 0, compared = 0;
    for (int round = 0; round < 40; round++) {
        World w;
        const uint32_t n = 200 + rng() % 400;
        for (uint32_t id = 1; id <= n; id++) {
            // a liege of a higher id, so no loop; now and then one who does not look up
            const uint32_t liege = id == n || rng() % 5 == 0 ? 0 : rng() % 40 == 0 ? n + 1000 : id + 1 + rng() % (n - id);
            w.add({id, rng() % 3 == 0 ? 0 : int(rng() % 6), liege});
        }
        g_walks = 0;
        const realm_tally::Tally t = w.tally();
        bool all = g_walks == 1 && t.walks == 1;
        for (const Ch& c : w.pop) {
            int unresolved = 0;
            const int ref = w.reference(c.id, &unresolved);
            compared++;
            if (t.total(c.id, c.demesne) != ref || t.of(c.id) != ref || t.unresolved_for(c.id) != unresolved) {
                all = false;
                char buf[160];
                snprintf(buf, sizeof buf, "round %d ruler %u: by himself %d/%d, tally %d/%d", round, c.id, ref, unresolved,
                         t.total(c.id, c.demesne), t.unresolved_for(c.id));
                check(false, "a ruler's total and unresolved are what asking every holder gives", buf);
                break;
            }
        }
        if (all) rounds_ok++;
    }
    check(rounds_ok == 40, "every ruler of 40 populations, one walk each", std::to_string(compared) + " rulers compared");
    {
        using bridge::county_rule::is_county;
        check(is_county(2, 3), "a county with three baronies");
        check(!is_county(2, 0), "a nomad's or a noble family's title of the county's tier is none");
        check(!is_county(3, 4) && !is_county(1, 0), "nor is a duchy or a barony");
    }
    {
        using namespace bridge;
        check(is_tier(6) && std::string(tier_word(6)) == "hegemony", "a hegemony is a tier, and has its word");
        check(!is_tier(0) && !is_tier(7) && std::string(tier_word(7)).empty(), "0 and 7 are none");
        check(is_culture_or_faith(0) && !is_culture_or_faith(0xFFFFFFFFu), "the culture and the faith with the id 0 are real; none is all ones");
        check(is_house(0) && is_dynasty(0) && !is_house(kNoHouse) && !is_dynasty(kNoHouse), "so are the house and the dynasty with the id 0");
    }
    // The cases named, one each.
    {
        World w;
        w.add({10, 3, 0});    // the king
        w.add({11, 2, 10});   // his vassal, a duke
        w.add({12, 4, 11});   // the duke's own vassal
        w.add({13, 5, 99});   // his liege does not look up
        w.add({14, 6, 13});   // and one under him
        w.add({16, 0, 10});   // holds no county
        w.add({20, 7, 0});    // another king
        const realm_tally::Tally t = w.tally();
        check(t.total(10, 3) == 9, "the king: his own and everybody's below him");
        check(t.total(11, 2) == 6, "a vassal: his own and his vassal's (it was his own alone)");
        check(t.total(13, 5) == 11 && t.unresolved_for(13) == 0, "an unfinished walk counts for those it did reach");
        check(t.unresolved_for(10) == 2 && t.unresolved_for(20) == 2, "and is unresolved for the others");
        check(t.total(20, 7) == 7 && t.of(77) == 0, "the other king: his own; nobody: none");
    }
    // The batched read's ids (parse_batch): the whole list or a typed refusal.
    {
        std::vector<uint32_t> ids;
        auto code = [&](const char* json) {
            const char* c = realm_tally::parse_batch(json, &ids);
            return std::string(c ? c : "ok");
        };
        check(code(R"({"action":"query_realm","params":{"character_ids":[37067,"41",7]},"request_id":"r"})") == "ok"
              && ids == std::vector<uint32_t>{37067, 41, 7}, "ids under params, in order (numeric strings too)");
        check(code(R"({"character_ids":[5]})") == "ok" && ids == std::vector<uint32_t>{5}, "ids at the top level");
        check(code(R"({"params":{"character_ids":[5],"character_id":5}})") == "ambiguous_character_ids",
              "character_id beside character_ids is refused");
        check(code(R"({"params":{"character_ids":[]}})") == "invalid_character_ids" && ids.empty(), "an empty list is refused");
        check(code(R"({"params":{"character_ids":7}})") == "invalid_character_ids", "a non-list is refused");
        check(code(R"({"params":{"character_ids":[3,0,4]}})") == "invalid_character_ids" && ids.empty(),
              "a list with a non-positive id is refused whole");
        check(code(R"({"params":{"character_ids":[3,"x"]}})") == "invalid_character_ids", "a non-numeric id is refused");
        check(code(R"({"params":{"character_ids":[16777216]}})") == "invalid_character_ids", "an id over 24 bits is refused");
        std::string many = R"({"params":{"character_ids":[)";
        for (int i = 1; i <= realm_tally::kBatchMax + 1; i++) many += (i > 1 ? "," : "") + std::to_string(i);
        many += "]}}";
        check(code(many.c_str()) == "too_many_character_ids" && ids.empty(), "a list over kBatchMax is refused whole");
        std::string full = R"({"params":{"character_ids":[)";
        for (int i = 1; i <= realm_tally::kBatchMax; i++) full += (i > 1 ? "," : "") + std::to_string(i);
        full += "]}}";
        check(code(full.c_str()) == "ok" && int(ids.size()) == realm_tally::kBatchMax, "kBatchMax ids are read");
    }
    printf("%d checks, %d failed\n", g_checks, g_fails);
    return g_fails ? 1 : 0;
}
