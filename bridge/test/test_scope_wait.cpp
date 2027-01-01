// The arm waits out another thread's random scope and displaces only a node of its own stack (scope_slot_policy.h). No game.
#include "../include/scope_slot_policy.h"

#include <cstdio>
#include <string>

using namespace bridge;

static int fails = 0;
static void ok(bool c, const char* what) {
    std::printf("%s %s\n", c ? "ok  " : "FAIL", what);
    if (!c) ++fails;
}

int main() {
    constexpr std::uint64_t FAKE = 0x7f0000001000, HERE = 0x7f1000000000, MAIN = 0x7ffd25f37d48;
    std::uint64_t slot = 0, slept = 0, gone_after = 0;
    auto load = [&] { return gone_after && slept >= gone_after ? std::uint64_t{0} : slot; };
    auto nap = [&](std::uint64_t us) { slept += us; };
    auto arm = [&](std::uint64_t held, std::uint64_t until) {
        slot = held; gone_after = until; slept = 0;
        return slot_free_or_waited(load, nap, FAKE, HERE);
    };
    ok(arm(0, 0) == 0 && slept == 0, "a free slot is armed at once");
    ok(arm(FAKE, 0) == FAKE && slept == 0, "our own fake is no scope to wait for");
    ok(arm(HERE + 0x400, 0) == HERE + 0x400 && slept == 0, "a scope we run inside of is displaced at once");
    ok(g_arm_waited == 0, "none of these is counted as a wait");
    ok(arm(MAIN, 100) == 0 && slept >= 100 && slept < 1000, "another thread's scope is waited out");
    ok(g_arm_waited == 1 && g_arm_wait_ran_out == 0, "the wait is counted");
    ok(arm(MAIN, 0) == MAIN && slept >= ARM_WAIT_US && slept < 2 * ARM_WAIT_US, "the wait has an end");
    ok(g_arm_wait_ran_out == 1, "and one that ran out is counted");
    ok(!on_own_stack(HERE - 8, HERE) && !on_own_stack(HERE + ARM_STACK_SPAN, HERE), "below us or far above is another's");
    char buf[4096];
    format_scope_slot_counters(buf, sizeof(buf));
    ok(std::string(buf).find("arm_waited=2 arm_wait_ran_out=1") != std::string::npos, "the heartbeat says both");
    return fails ? 1 : 0;
}
