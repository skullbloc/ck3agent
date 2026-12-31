#pragma once
// game_state_hold.h: the engine's own game-state guard, held by the bridge around a call of the
// console's effect function.
//
// Why (read in the 1.18.3 Linux binary, ELF addresses). The guard's constructor (0x075fbc00) takes the
// acquisition mutex, the game-state mutex and the application's recursive mutex at +0x1f8, and in mode 1
// sets the byte 0x0c5b2269: "whoever reads under this guard need not take +0x1f8" (0x075f7ed0 asks it).
// The main thread holds the guard in mode 1 for its frame and waits, inside it, for jobs its workers run.
// The console's effect function (0x040f52d0) CLEARS that byte first (0x075f7f80), reads the script, and
// takes the guard only then. The engine calls it on the main thread, under the frame's guard. Called from
// the session thread with nothing held, it cleared the byte under a frame in progress: a worker's job
// then waited for +0x1f8, held by the main thread, which waited for the job; the script call waited for
// the same mutex. Nothing moved again.
//
// With the guard held first the byte is only touched while no frame is in progress, and the function's
// own guard nests: the thread's flag has it take no mutex twice, and +0x1f8 is recursive.
//
// The hold waits for a frame to end before it takes anything (`wait_free`), bounded: a main thread that
// never lets go gets a refusal with no lock taken, not a jump out of a half-taken guard.

#include <cstddef>
#include <cstdint>
#include <cstring>

namespace bridge {

class GameStateHold {
public:
    using Ctor = void (*)(void* guard, int mode, const char* where);
    using Dtor = void (*)(void* guard);
    static constexpr int kModeWrite = 2;
    static constexpr std::size_t kSize = 0x48;

    GameStateHold(Ctor c, Dtor d) : ctor_(c), dtor_(d) {}
    GameStateHold(const GameStateHold&) = delete;
    GameStateHold& operator=(const GameStateHold&) = delete;

    void take(const char* where) {
        if (!ctor_ || state_ != kNone) return;
        std::memset(guard_, 0, sizeof guard_);
        state_ = kTaking;
        ctor_(guard_, kModeWrite, where);
        state_ = kHeld;
    }
    // Give back what was taken whole. After a jump out of the call too: the guard is ours, and its
    // destructor puts back what its constructor swapped. One jumped out of while being taken is left
    // alone (which mutexes it had is not known); the caller's log says which are still owned.
    bool release() {
        if (state_ != kHeld) return false;
        state_ = kNone;
        dtor_(guard_);
        return true;
    }
    bool held() const { return state_ == kHeld; }

private:
    enum { kNone, kTaking, kHeld };
    Ctor ctor_;
    Dtor dtor_;
    volatile int state_ = kNone;      // read after a siglongjmp
    alignas(16) unsigned char guard_[kSize];
};

// Wait until `owner()` names nobody or this thread: true. False when `now_us()` has moved `limit_us` on.
template <class Owner, class Now, class Pause>
inline bool wait_free(Owner owner, int my_tid, Now now_us, Pause pause, std::int64_t limit_us) {
    const std::int64_t t0 = now_us();
    for (;;) {
        const int o = owner();
        if (o == 0 || o == my_tid) return true;
        if (now_us() - t0 >= limit_us) return false;
        pause();
    }
}
// Windows: the game-state lock is an SRWLOCK, which names no owner (0 when free, on Windows and on Wine). The guard
// takes the application's recursive mutex last and holds it as long, and that one keeps its thread (-1 for none).
// 0 free, `my_tid` held by this thread, -1 by another or by one not known yet.
inline int srw_guard_owner(std::uint64_t srw, std::uint32_t app_owner, int my_tid) {
    if (srw == 0) return 0;
    return app_owner == static_cast<std::uint32_t>(my_tid) ? my_tid : -1;
}
//: Long beside a frame, short beside the 5 s watchdog.
inline constexpr std::int64_t kGameStateWaitUs = 2000000;

// ── where a call was when the watchdog fired ──
// The signal handler interrupts the thread inside the stuck call: the instruction and the words of its
// stack that point into the game's image name the wait. Written by the handler, read by the site it
// jumps to, on the same thread.
struct StuckAt {
    std::uintptr_t pc = 0;
    int n = 0;
    std::uintptr_t ret[24] = {};
};
inline void stuck_read(StuckAt* s, std::uintptr_t pc, const std::uintptr_t* sp, std::size_t words,
                       std::uintptr_t lo, std::uintptr_t hi) {
    s->pc = pc;
    s->n = 0;
    for (std::size_t i = 0; i < words && s->n < 24; ++i)
        if (sp[i] >= lo && sp[i] < hi) s->ret[s->n++] = sp[i];
}
StuckAt& stuck_at();   // this thread's (bridge_init.cpp)

}  // namespace bridge
