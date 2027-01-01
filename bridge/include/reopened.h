// reopened.h -- which of the acts closed to the seat's ruler come back, by switch. Each is off unless its variable is exactly
// "1", read once; with all of them off every reply is what it was before any of this. ck3agent/server/reopened.py reads the
// same variables of its own process (test_reopened.py compares the two tables).
//
//   CK3_BRIDGE_PLAYED_BEFRIEND  befriend_interaction
//   CK3_BRIDGE_PLAYED_COURT     court_interaction
//   CK3_BRIDGE_PLAYED_SEDUCE    seduce_interaction; also has the two places of played_places.h answered as for a player.
//                               Not yet proven in a game
//   CK3_BRIDGE_PLAYED_ACTS      the other interactions, and the decisions, wars, orders and answers to events that ask who
//                               runs their ruler
#pragma once
#include <cstdlib>
#include <cstring>

namespace bridge {
namespace reopened {

enum class Act : unsigned { Befriend = 0, Court = 1, Seduce = 2, Acts = 3 };
inline constexpr const char* kEnv[] = {"CK3_BRIDGE_PLAYED_BEFRIEND", "CK3_BRIDGE_PLAYED_COURT", "CK3_BRIDGE_PLAYED_SEDUCE",
                                       "CK3_BRIDGE_PLAYED_ACTS"};

inline bool switched_on(const char* v) { return v && v[0] == '1' && v[1] == '\0'; }
inline unsigned mask() {
    static const unsigned m = [] {
        // Each name spelled at its read, in kEnv's order, so a search for what the bridge reads finds all four.
        const char* const v[] = {std::getenv("CK3_BRIDGE_PLAYED_BEFRIEND"), std::getenv("CK3_BRIDGE_PLAYED_COURT"),
                                 std::getenv("CK3_BRIDGE_PLAYED_SEDUCE"), std::getenv("CK3_BRIDGE_PLAYED_ACTS")};
        static_assert(sizeof v == sizeof kEnv, "one read for each switch");
        unsigned b = 0;
        for (unsigned i = 0; i < sizeof v / sizeof v[0]; ++i) b |= switched_on(v[i]) ? 1u << i : 0u;
        return b;
    }();
    return m;
}
inline bool on(Act a) { return (mask() >> static_cast<unsigned>(a)) & 1u; }
inline bool any_on() { return mask() != 0; }

// The three schemes' menu entries by a switch of their own; every other interaction with a rule here by Acts.
inline Act act_of(const char* interaction) {
    if (interaction && !std::strcmp(interaction, "befriend_interaction")) return Act::Befriend;
    if (interaction && !std::strcmp(interaction, "court_interaction")) return Act::Court;
    if (interaction && !std::strcmp(interaction, "seduce_interaction")) return Act::Seduce;
    return Act::Acts;
}

}  // namespace reopened
}  // namespace bridge
