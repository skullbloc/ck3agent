// test_offered_wars.cpp: a war is declared only when the game's own list for that casus belli on that ruler has it
// (offered_wars.h). NO GAME.
#include "offered_wars.h"

#include <cstdio>

using namespace bridge::offered_wars;

static int fails = 0;
static void is(Answer got, Answer want, const char* what) {
    if (got == want) return;
    ++fails;
    std::printf("FAIL %s\n", what);
}

int main() {
    const uint32_t me = 31762, son = 36303, stranger = 32421, mine = 445, his = 446, refused = 447;
    Offered claim;
    is(is_offered(claim, me, me, mine), Answer::kUnread, "a list not read is no answer");
    claim.read = true;
    is(is_offered(claim, me, me, mine), Answer::kNo, "a casus belli he has not");
    claim.valid = true;
    claim.mode = 6;
    claim.options = {{me | 0x5000000, {mine}}, {son, {his}}};     // the game's ids carry a high byte
    is(is_offered(claim, me, 0, mine), Answer::kYes, "his own claim, no claimant named");
    is(is_offered(claim, me, me, mine | 0x1000000), Answer::kYes, "his own claim");
    is(is_offered(claim, me, son, his), Answer::kYes, "his son's claim");
    is(is_offered(claim, me, me, his), Answer::kNo, "his son's title for himself");
    is(is_offered(claim, me, me, refused), Answer::kNo, "a title nobody claims");
    is(is_offered(claim, me, stranger, mine), Answer::kNo, "a stranger's");
    is(is_offered(claim, me, me, 0), Answer::kNo, "no title named");

    Offered county{true, true, 7, {{0, {mine}}, {0, {his}}}};
    is(is_offered(county, me, 0, his), Answer::kYes, "a county on the list");
    is(is_offered(county, me, 0, refused), Answer::kNo, "a county not on it");
    is(is_offered(county, me, 0, 0), Answer::kNo, "no county named");
    is(is_offered(county, me, stranger, his), Answer::kNo, "a claimant where none is taken");

    Offered whole{true, true, 0, {}};
    is(is_offered(whole, me, 0, 0), Answer::kYes, "a war for no title");
    is(is_offered(whole, me, 0, mine), Answer::kNo, "a title where none is taken");
    std::printf("%s\n", fails ? "FAILED" : "PASS");
    return fails ? 1 : 0;
}
