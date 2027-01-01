// war_total.h — the one total a reply on a war tells, and the side it favours. Engine-free.
//
// The engine's own total (its clamped sum, attacker's side positive) is told when the war-score hook has a fresh one.
// Without it the total is what can be read: battles and ticking, clamped as the engine clamps. favored_side is always
// read off the total told beside it, so the two cannot disagree.
#pragma once

namespace bridge {

inline int war_score_estimate(int battle, int ticking) {
    const long s = static_cast<long>(battle) + ticking;
    return s > 100 ? 100 : s < -100 ? -100 : static_cast<int>(s);
}

inline const char* war_favored_side(int score) {
    return score > 0 ? "attacker" : score < 0 ? "defender" : "even";
}

}  // namespace bridge
