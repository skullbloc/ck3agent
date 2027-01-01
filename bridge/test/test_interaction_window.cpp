// test_interaction_window.cpp: interaction_window.h, whom and which title an interaction's window offers. Host-only.
#include <cstdio>

#include "interaction_window.h"

namespace iw = bridge::interaction_window;

static int g_fail = 0;
#define ROW(name, cond)                                                     \
    do {                                                                    \
        if (!(cond)) { ++g_fail; std::printf("FAIL %s\n", name); }          \
        else std::printf("ok   %s\n", name);                                \
    } while (0)

int main() {
    const uint32_t me = 100, him = 200;
    auto person = [](uint32_t id, uint32_t court = 0, uint32_t father = 0, uint32_t mother = 0) {
        iw::Person p; p.id = id; p.court_of = court; p.father = father; p.mother = mother; return p;
    };
    ROW("himself", iw::on_side(person(me), me));
    ROW("his courtier", iw::on_side(person(7, me), me));
    ROW("his child at another's court", iw::on_side(person(7, him, me), me));
    ROW("her child", iw::on_side(person(7, him, 9, me), me));
    ROW("a stranger", !iw::on_side(person(7, 8, 9, 10), me));
    ROW("the other side's courtier", !iw::on_side(person(7, him), me));
    ROW("nobody", !iw::on_side(person(0), me) && !iw::on_side(person(0), 0));
    ROW("no side read: a person with no court and no parents read is not on it", !iw::on_side(person(7), 0));

    ROW("a title is the actor's to grant", iw::title_of("grant_titles_interaction") == iw::TitleOf::kActor);
    ROW("a title is his to lose or sell", iw::title_of("revoke_title_interaction") == iw::TitleOf::kRecipient &&
                                              iw::title_of("buy_claim_interaction") == iw::TitleOf::kRecipient);
    ROW("the claim asked of the head of faith is on the named man's title",
        iw::title_of("hof_ask_for_claim_interaction") == iw::TitleOf::kNamed);
    ROW("no other interaction takes one", iw::title_of("gift_interaction") == iw::TitleOf::kNone &&
                                              iw::title_of("grant_titles") == iw::TitleOf::kNone &&
                                              iw::title_of("") == iw::TitleOf::kNone && iw::title_of(nullptr) == iw::TitleOf::kNone);
    ROW("a pair is a marriage's", iw::takes_pair("arrange_marriage_interaction") && !iw::takes_pair("ransom_interaction") &&
                                      !iw::takes_pair("end_war_attacker_white_peace_interaction") && !iw::takes_pair(nullptr));
    const char* const jail = "imprison_interaction";
    ROW("an adventurer's journey is not read: not arrested", iw::arrest_refused(jail, true, "landless_adventurer_government"));
    ROW("a ruler whose government did not read is not arrested", iw::arrest_refused(jail, true, ""));
    ROW("a feudal ruler and a courtier may be", !iw::arrest_refused(jail, true, "feudal_government") && !iw::arrest_refused(jail, false, ""));
    ROW("no other interaction asks it", !iw::arrest_refused("gift_interaction", true, "landless_adventurer_government") &&
                                            !iw::arrest_refused(nullptr, true, ""));
    std::printf("%s (%d failed)\n", g_fail ? "FAILED" : "PASSED", g_fail);
    return g_fail ? 1 : 0;
}
