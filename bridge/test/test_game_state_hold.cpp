// The console call under the game's own guard (game_state_hold.h), against a small model of the engine:
// a frame that holds the guard and waits for a worker's job, and a console function that clears the
// "readers need no lock" byte before it holds anything. Called bare, the three wait for one another (the
// control); called under the hold, they do not.
#include <atomic>
#include <chrono>
#include <cstdio>
#include <mutex>
#include <thread>

#include "game_state_hold.h"

using namespace std::chrono_literals;
static int g_fail = 0;
#define CHECK(c) do { if (!(c)) { std::printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); ++g_fail; } } while (0)

// ── the engine, in small ──
struct Engine {
    std::timed_mutex state;                    // GameStateMutex (normal)
    std::recursive_timed_mutex app;            // the application's, at +0x1f8 (recursive)
    std::atomic<bool> no_lock_needed{false};   // 0x0c5b2269
    std::atomic<int> owner{0};
};
static Engine* g_e = nullptr;
static thread_local bool t_holds = false;      // fs:-0x2e0f
static thread_local int t_id = 0;
struct G { bool took; bool old; };
static std::atomic<int> g_ctor{0}, g_dtor{0};
static void ctor(void* p, int mode, const char*) {
    G* g = static_cast<G*>(p);
    if (!t_holds) { g_e->state.lock(); g_e->owner = t_id; g_e->app.lock(); t_holds = true; g->took = true; }
    g->old = g_e->no_lock_needed.exchange(mode == 1 || g_e->no_lock_needed.load());
    ++g_ctor;
}
static void dtor(void* p) {
    G* g = static_cast<G*>(p);
    g_e->no_lock_needed = g->old;
    if (g->took) { t_holds = false; g_e->app.unlock(); g_e->owner = 0; g_e->state.unlock(); }
    ++g_dtor;
}
// A reader under the byte; false when the lock never came (the model's stand-in for a hang).
static bool read_registry() {
    if (g_e->no_lock_needed) return true;
    if (!g_e->app.try_lock_for(400ms)) return false;
    g_e->app.unlock();
    return true;
}
static bool console_effect() {
    const bool old = g_e->no_lock_needed.exchange(false);
    const bool ok = read_registry();
    alignas(16) unsigned char inner[bridge::GameStateHold::kSize] = {};
    if (ok) { ctor(inner, 2, "console"); dtor(inner); }
    g_e->no_lock_needed = old;
    return ok;
}

// One frame with a job in it, and one script call that arrives while the frame is in progress.
static void meet(bool held, bool* job_ok, bool* call_ok) {
    Engine e; g_e = &e;
    std::atomic<bool> in_frame{false};
    std::thread main_thread([&] {
        t_id = 1;
        alignas(16) unsigned char g[bridge::GameStateHold::kSize] = {};
        ctor(g, 1, "frame");
        in_frame = true;
        std::this_thread::sleep_for(100ms);                 // the call arrives here
        std::thread worker([&] { *job_ok = read_registry(); });
        worker.join();                                      // the frame waits for its job
        dtor(g);
    });
    std::thread session([&] {
        t_id = 2;
        while (!in_frame) std::this_thread::yield();
        bridge::GameStateHold hold(ctor, dtor);
        if (held) hold.take("test");
        *call_ok = console_effect();
        hold.release();
    });
    main_thread.join(); session.join();
    CHECK(!e.no_lock_needed);
    CHECK(e.owner == 0);
}

int main() {
    bool job = true, call = true;
    meet(false, &job, &call);
    CHECK(!job);                       // the control: the frame's job never gets the lock
    job = call = false;
    meet(true, &job, &call);
    CHECK(job); CHECK(call);

    // Given back once, only when it was taken whole; nothing without the two functions.
    Engine e; g_e = &e; t_id = 3; g_ctor = g_dtor = 0;
    {
        bridge::GameStateHold h(ctor, dtor);
        CHECK(!h.held()); CHECK(!h.release());
        h.take("a"); h.take("b"); CHECK(h.held()); CHECK(g_ctor == 1);
        CHECK(h.release()); CHECK(!h.release()); CHECK(g_dtor == 1);
        bridge::GameStateHold none(nullptr, nullptr);
        none.take("x"); CHECK(!none.held()); CHECK(!none.release());
    }

    // The wait: free, mine, freed in time, never freed.
    std::int64_t clock = 0; int owner = 0;
    auto now = [&] { return clock; };
    auto wait = [&](auto pause) { return bridge::wait_free([&] { return owner; }, 7, now, pause, 1000); };
    CHECK(wait([&] { clock += 50; })); CHECK(clock == 0);
    owner = 7; CHECK(wait([&] { clock += 50; })); CHECK(clock == 0);
    owner = 9; CHECK(wait([&] { clock += 50; if (clock == 200) owner = 0; })); CHECK(clock == 200);
    owner = 9; clock = 0; CHECK(!wait([&] { clock += 50; })); CHECK(clock == 1000);

    // Where a call was stuck: the image's words only, no more than fit.
    bridge::StuckAt s;
    const std::uintptr_t st[] = {5, 1000, 1999, 2000, 999, 1500};
    bridge::stuck_read(&s, 1234, st, 6, 1000, 2000);
    CHECK(s.pc == 1234); CHECK(s.n == 3); CHECK(s.ret[2] == 1500);
    std::uintptr_t many[40]; for (auto& m : many) m = 1001;
    bridge::stuck_read(&s, 1, many, 40, 1000, 2000); CHECK(s.n == 24);
    bridge::stuck_read(&s, 1, many, 0, 1000, 2000); CHECK(s.n == 0);

    if (!g_fail) std::printf("game_state_hold: all passed\n");
    return g_fail != 0;
}
