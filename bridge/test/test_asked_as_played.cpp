// test_asked_as_played.cpp -- the scope, the answer, the tickets, the tables (asked_as_played.h). No game.
#include "asked_as_played.h"
#include "played_acts.h"
#include <csetjmp>
#include <csignal>
#include <cstdio>
#include <initializer_list>
#include <setjmp.h>
#include <sys/time.h>
#include <unistd.h>
#include <thread>
using namespace bridge::played;
static int bad = 0;
#define CHECK(c) do { if (!(c)) { ++bad; std::printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); } } while (0)

// A scheme's `allow` as the script has it: is_ai = yes -> the hidden fact must be false; then what a player sees.
static bool allow(uint32_t actor, bool hidden, bool shown) {
    const bool is_ai = !answers_as_played(kScopeCharacter, actor);   // the engine's own answer is "yes"
    return (!is_ai || !hidden) && shown;
}

// ── a call that ends halfway, with the frames where ai_eval_hook.cpp and marriage_observation_hook.cpp have them ──
static sigjmp_buf inner, outer;
static sigjmp_buf* volatile landing = nullptr;
static void on_signal(int) { siglongjmp(*landing, 1); }              // as bridge_sigsegv_handler and the watchdog do
static int fake_tid() { return 41; }
static int other_tid() { return 42; }
static uint8_t slot(uint32_t id, uint8_t engine = 1) { return counted_answer(kScopeCharacter, id, &fake_tid, [=] { return engine; }); }

enum class End { Whole, RefusedEarly, Crash, CrashInTheCheck, Timeout, PastTheCaller };
static bool the_check(uint32_t ticket, uint32_t me, End how) {        // on_interaction_try_send
    PlayedScope as_played(ticket_or_current(ticket));
    BridgeCall mark(ticket ? Where::Ticket : where_state());
    if (slot(me) != 0) ++bad;
    if (how == End::CrashInTheCheck || how == End::PastTheCaller) raise(SIGSEGV);
    return true;
}
static bool pipeline(uint32_t me, End how) {                          // execute_tls_pipeline_dispatch
    PlayedScope as_played(me);
    if (how != End::PastTheCaller) landing = &inner;
    if (sigsetjmp(inner, 1) != 0) return false;
    if (slot(me) != 0) ++bad;
    if (how == End::RefusedEarly) return false;
    if (how == End::Crash) raise(SIGSEGV);
    if (how == End::Timeout) {
        itimerval t{{0, 0}, {0, 20000}};
        setitimer(ITIMER_REAL, &t, nullptr);
        for (;;) pause();
    }
    the_check(0, me, how);
    as_played.end();
    if (slot(me) != 1) ++bad;                                         // BUILD and DISPATCH: the engine's answer again
    return true;
}
static void drain(uint32_t me, End how) {                             // bridge_init.cpp
    landing = &outer;
    if (sigsetjmp(outer, 1) == 0) { BridgeCall in(Where::Pipeline); pipeline(me, how); }
}

static void halfway(uint32_t me) {
    std::signal(SIGSEGV, on_signal);
    std::signal(SIGALRM, on_signal);
    Witness& w = witness();
    w.watch.store(me & 0xFFFFFF);
    ThreadRow& r = thread_row(&fake_tid);
    CHECK(r.tid.load() == 41);
    for (End how : {End::Whole, End::RefusedEarly, End::Crash, End::CrashInTheCheck, End::Timeout}) {
        const uint64_t no = r.no[1].load(), asked = r.watched.load();
        drain(me, how);
        CHECK(r.no[1].load() > no);                                   // it was asked as played: the row can see one
        CHECK(slot(me) == 1);                                         // and is not any more
        CHECK(scope_state().actor == 0 && where_state() == Where::Outside && !sweep_stale());
        CHECK(r.watched.load() == asked + 1);
    }
    CHECK(r.no[0].load() == 0 && r.watched_no.load() == 0 && w.stale.load() == 0);
    // A jump past every frame that declared something: the one way that leaves the scope armed. The counters see
    // it (the control of the zeros above), and the sweep after the drain ends it.
    drain(me, End::PastTheCaller);
    CHECK(scope_state().actor == me && where_state() == Where::Pipeline);
    where_state() = Where::Outside;                                   // a scope that alone stays armed
    CHECK(slot(me) == 0 && r.no[0].load() == 1 && r.watched_no.load() == 1);
    CHECK(sweep_stale() && w.stale.load() == 1 && slot(me) == 1 && !sweep_stale());
    // the engine's own "no" about him outside our calls is seen as well, and is not counted as ours
    CHECK(slot(me, 0) == 0 && r.watched_no.load() == 2 && r.no[0].load() == 1);
    // a ticket's call, and one from another thread, each in its own place
    the_check(me, me, End::Whole);
    CHECK(r.no[2].load() == 1);
    std::thread([&] {
        CHECK(counted_answer(kScopeCharacter, me, &other_tid, [] { return uint8_t{1}; }) == 1);
        PlayedScope s(me);
        CHECK(counted_answer(kScopeCharacter, me, &other_tid, [] { return uint8_t{1}; }) == 0);
    }).join();
    CHECK(w.rows[1].tid.load() == 42 && w.rows[1].calls.load() == 2 && w.rows[1].no[0].load() == 1 && r.no[0].load() == 1);
    for (int i = 0; i < kRows; ++i)
        std::thread([&] { counted_answer(kScopeCharacter, 1, &other_tid, [] { return uint8_t{1}; }); }).join();
    CHECK(w.rows[kRows].calls.load() == 2 && w.rows[kRows].tid.load() == 0 && w.used.load() == kRows + 2);
}

// ── an event put off, as ai_eval_hook.cpp's two hooks have it: marked when queued, held when it fires ──
struct Queued { SavedScope scopes[4]; int n; };
static constexpr uint32_t kMarkId = 77;
static void queue(Queued& q) {                                        // on_enqueue
    const uint32_t a = scope_state().actor;
    if (a) q.scopes[q.n++] = SavedScope{kMarkId, 0, kScopeCharacter, {}, a};
}
template <class Body> static void fire(const Queued& q, Body body) {  // on_run_due
    const uint32_t a = marked_ruler(q.scopes, q.n, kMarkId);
    if (!a) { body(); return; }
    PlayedScope s(a);
    BridgeCall in(Where::Later);
    body();
}
static void later(uint32_t me, uint32_t him) {
    Queued mine{{{5, 0, 4, {}, him}}, 1}, his{{{5, 0, 4, {}, me}}, 1}, second{{}, 0}, third{{}, 0};
    { PlayedScope act(me); queue(mine); }
    queue(his);                                                       // of the ruler's own AI: no act of ours is open
    CHECK(mine.n == 2 && his.n == 1);
    fire(mine, [&] { CHECK(slot(me) == 0 && slot(him) == 1); queue(second); });   // days later, and it queues another
    fire(second, [&] { CHECK(slot(me) == 0); queue(third); });
    fire(third, [&] { CHECK(slot(me) == 0); });
    fire(his, [&] { CHECK(slot(me) == 1); queue(his); });             // the control: his own events go on as they were
    CHECK(his.n == 1 && slot(me) == 1);
    CHECK(marked_ruler(mine.scopes, mine.n, 0) == 0 && marked_ruler(nullptr, 3, kMarkId) == 0);
    mine.scopes[1].type = 5;                                          // a title under the mark's name names nobody
    CHECK(marked_ruler(mine.scopes, mine.n, kMarkId) == 0);
}

static void answers(uint32_t me) {
    CHECK(take_answer(1, 2, 0) == 0);
    pending_answer() = {1, 2, 0, me};
    CHECK(take_answer(1, 2, 1) == 0 && take_answer(1, 2, 0) == 0);    // another option: not ours, and the note is spent
    pending_answer() = {1, 2, 0, me};
    CHECK(take_answer(1, 2, 0) == me && take_answer(1, 2, 0) == 0);   // once
    pending_answer() = {1, 2, 0, me};
    CHECK(!sweep_stale() && take_answer(1, 2, 0) == 0);               // a note nobody took does not outlive the drain
}

static void acts() {
    CHECK(decision_needs("stress_loss_irritable_decision") == Needs::Played);
    CHECK(decision_needs("stress_loss_athletic_decision") == Needs::PlayedLater);
    CHECK(decision_needs("recruit_court_position_decision") == Needs::PlayedLater);
    CHECK(decision_needs("found_kingdom_decision") == Needs::Nothing);
    CHECK(choice_closed("recruit_court_position_decision", "invite_a_linguist_self"));
    CHECK(!choice_closed("recruit_court_position_decision", "hire_physician_decision"));
}

int main() {
    const uint32_t ME = 0x0100B0E3, HIM = 0x01001A2B;
    // Unarmed: the hidden fact shows in the answer (the control: this is the leak).
    CHECK(allow(ME, false, true) != allow(ME, true, true));
    {
        PlayedScope s(ME);
        CHECK(allow(ME, false, true) && allow(ME, true, true));       // the hidden fact flips, the answer does not
        CHECK(!allow(ME, false, false) && !allow(ME, true, false));   // what a player sees still decides
        CHECK(s.answered() == 4);
        CHECK(!answers_as_played(kScopeCharacter, HIM));              // the recipient keeps the engine's answer
        CHECK(!answers_as_played(kScopeCharacter, ME & 0xFFFFFF));    // another generation is another character
        CHECK(!answers_as_played(5, ME));                             // a title with the same number
        bool other = true;
        std::thread([&] { other = answers_as_played(kScopeCharacter, ME); }).join();
        CHECK(!other);                                                // this thread only
        { PlayedScope none(0); CHECK(!answers_as_played(kScopeCharacter, ME)); }
        CHECK(answers_as_played(kScopeCharacter, ME));                // the outer one is back
        { PlayedScope in(ticket_or_current(0)); CHECK(allow(ME, true, true)); }     // the check inside the pipeline
        { PlayedScope in(ticket_or_current(HIM)); CHECK(!answers_as_played(kScopeCharacter, ME)); }
        s.end();
        CHECK(!answers_as_played(kScopeCharacter, ME));
        s.end();
    }
    CHECK(!answers_as_played(kScopeCharacter, ME) && ticket_or_current(0) == 0);
    {   // a jump out of the engine's call: the scope ends when the function that declared it returns
        [&] { PlayedScope s(ME); static jmp_buf j; if (setjmp(j) == 0) std::longjmp(j, 1); }();
        CHECK(!answers_as_played(kScopeCharacter, ME));
    }
    {
        TicketRing r;
        const Ticket t{0x1000, ME, HIM, 7, 0, 0};
        CHECK(r.take(t) == 0);
        r.add(t);
        Ticket o = t; o.recipient = ME; CHECK(r.take(o) == 0);
        o = t; o.sec_actor = 8;         CHECK(r.take(o) == 0);
        o = t; o.itype = 0x2000;        CHECK(r.take(o) == 0);
        o = t; o.actor = HIM;           CHECK(r.take(o) == 0);
        for (int i = 0; i < kTicketUses; ++i) CHECK(r.take(t) == ME);
        CHECK(r.take(t) == 0);                                        // spent
        // the ticket ends with its command, uses left or not, and only its own command takes it
        r.add(t); CHECK(r.any() && r.take(t) == ME && !r.drop(o) && r.live() == 1);
        CHECK(r.drop(t) && r.live() == 0 && !r.any() && r.take(t) == 0 && !r.drop(t));
        constexpr uintptr_t VT = 0xbb73e38, RAN = 0x61e8057;
        CHECK(send_step(VT, VT, 0x1, RAN) == SendStep::Check && send_step(VT, VT, RAN, RAN) == SendStep::Execute);
        CHECK(send_step(0x5, VT, RAN, RAN) == SendStep::Other && send_step(0, 0, RAN, RAN) == SendStep::Other);
        CHECK(!ticket_over(SendStep::Check, true) && ticket_over(SendStep::Check, false) && !ticket_over(SendStep::Other, false));
        CHECK(ticket_over(SendStep::Execute, true) && ticket_over(SendStep::Execute, false));
        r.add(t); CHECK(r.live() == 1); r.clear(); CHECK(r.take(t) == 0 && r.live() == 0);
        r.add(t);
        for (size_t i = 0; i < kTickets; ++i) { o = t; o.recipient = 100 + (uint32_t)i; r.add(o); }
        CHECK(r.take(t) == 0 && r.take(o) == ME);                     // the oldest is overwritten
        r.add(Ticket{}); CHECK(r.take(Ticket{}) == 0);
    }
    later(ME, HIM);
    answers(ME);
    acts();
    halfway(ME);
    CHECK(rule_for("gift_interaction") == nullptr && rule_for(nullptr) == nullptr);
    CHECK(rule_for("befriend_interaction")->as_played && !rule_for("educate_child_interaction")->as_played);
    const Rule& g = *rule_for("grant_vassal_interaction");
    CHECK(!std::strcmp(missing_argument(g, ME, HIM, 0, 0, false, false), "secondary_actor_required"));
    CHECK(!missing_argument(g, ME, HIM, 5, 0, false, false));
    const Rule& e = *rule_for("educate_child_interaction");
    CHECK(!std::strcmp(missing_argument(e, ME, HIM, 5, 6, false, false), "target_must_be_yourself"));
    CHECK(!std::strcmp(missing_argument(e, ME, ME, 5, 0, false, false), "secondary_recipient_required"));
    CHECK(!missing_argument(e, ME, ME & 0xFFFFFF, 5, 6, false, false));
    CHECK(!std::strcmp(missing_argument(*rule_for("call_house_member_to_war_interaction"), ME, HIM, 0, 0, false, true), "war_id_required"));
    CHECK(!std::strcmp(missing_argument(*rule_for("vassal_claim_liege_title_interaction"), ME, HIM, 0, 0, true, false), "title_id_required"));
    CHECK(!title_not_offered(HIM, HIM & 0xFFFFFF) && !std::strcmp(title_not_offered(ME, HIM), "title_not_held_by_target"));
    CHECK(title_not_offered(0, HIM) && title_not_offered(0xFFFFFFFFu, 0xFFFFFFFFu) && title_not_offered(0, 0));
    CHECK(listed(Second::OwnVassal, ME, 5, ME, 0) && !listed(Second::OwnVassal, ME, 5, HIM, ME) && !listed(Second::OwnVassal, ME, ME, ME, 0));
    CHECK(listed(Second::OwnCourt, ME, 5, 0, ME) && listed(Second::OwnCourt, ME, ME, 0, 0) && !listed(Second::OwnCourt, ME, 5, ME, 0));
    CHECK(!listed(Second::OwnCourt, ME, 5, 0, 0) && !listed(Second::OwnVassal, 0, 5, 0, 0));
    std::printf(bad ? "test_asked_as_played: %d FAILED\n" : "test_asked_as_played: ok\n", bad);
    return bad ? 1 : 0;
}
