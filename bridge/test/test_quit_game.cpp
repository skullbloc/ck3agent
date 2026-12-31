// test_quit_game.cpp -- the one-shot of quit_game.h: one message, after the answer, and none after giving up.
#include "quit_game.h"

#include <cstdio>

using namespace bridge::quit_game;
static int g_failed = 0;
#define CHECK(c) do { if (!(c)) { std::printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); ++g_failed; } } while (0)

int main() {
    {   // the ordinary course: seen by a frame, answered, sent once and not before the lead is over
        OneShot s;
        CHECK(!s.frame(0));                                   // nothing asked for
        CHECK(s.begin() && !s.begin());                       // one request at a time
        CHECK(!s.frame(100) && s.now() == State::Seen);
        CHECK(!s.frame(100000));                              // however long the answer takes, nothing before it is scheduled
        CHECK(!s.give_up());                                  // too late to say no frame came by
        s.schedule(1000);
        CHECK(!s.frame(1000 + kReplyLeadMs - 1));
        CHECK(s.frame(1000 + kReplyLeadMs) && s.now() == State::Sent);
        CHECK(!s.frame(1000 + 2 * kReplyLeadMs) && !s.begin() && !s.stale(1 << 30));
    }
    {   // no frame came by: given up, a late frame sends nothing, another request may be made
        OneShot s;
        CHECK(s.begin() && s.give_up() && !s.frame(1 << 30) && s.now() == State::Idle && s.begin());
    }
    {   // scheduled, then the idler was replaced and no frame took it up
        OneShot s;
        s.begin(); s.frame(0); s.schedule(0);
        CHECK(!s.stale(kReplyLeadMs + kStaleMs) && s.stale(kReplyLeadMs + kStaleMs + 1));
        CHECK(s.move(State::Due, State::Idle) && !s.frame(1 << 30));
    }
    std::printf(g_failed ? "%d FAILED\n" : "quit_game: all passed\n", g_failed);
    return g_failed != 0;
}
