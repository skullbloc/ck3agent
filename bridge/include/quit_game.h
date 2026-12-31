// quit_game.h -- the game's own Exit to Desktop, asked for over the socket.
//
// The pause menu's button sends one message to the current idler. The in-game logic answers it by writing the exit save,
// then the base logic has the application leave its loop. Both run inside that call, on the main thread, and the save takes
// the session's command mutex: sent from the bridge's game-thread queue, which holds that mutex, it would wait for itself.
// So the message goes out from the idler's own call of the application's frame, the place a click is answered from. The
// menu also pauses the game when it opens, and the exit needs that: sent into a running day it waits for the day, and the
// day for it, without end. So does the request here, and it lets the day that is running end.
//
// One request is a one-shot: a wrapper takes the frame's slot in the idler's table, the first frame that comes by it says so
// (the caller is answered then), and the message goes out on a frame some time after, so the answer leaves first.
#pragma once
#include <atomic>
#include <cstdint>

namespace bridge::quit_game {

inline constexpr int64_t kReplyLeadMs = 750;       // from the answer to the message
inline constexpr int     kFrameWaitMs = 5000;      // for one frame to come by
inline constexpr int64_t kStaleMs     = 15000;     // a request no frame took up (the idler was replaced): another may be made

enum class State : int { Idle, Waiting, Seen, Due, Sent };

struct OneShot {
    std::atomic<int>     state{static_cast<int>(State::Idle)};
    std::atomic<int64_t> due_ms{0};

    State now() const { return static_cast<State>(state.load(std::memory_order_acquire)); }
    bool move(State from, State to) {
        int f = static_cast<int>(from);
        return state.compare_exchange_strong(f, static_cast<int>(to), std::memory_order_acq_rel);
    }
    // The caller's side.
    bool begin() { return move(State::Idle, State::Waiting); }
    bool give_up() { return move(State::Waiting, State::Idle); }      // false: a frame came by after all
    void schedule(int64_t now_ms) {
        due_ms.store(now_ms + kReplyLeadMs, std::memory_order_release);
        move(State::Seen, State::Due);
    }
    bool stale(int64_t now_ms) const {
        return now() == State::Due && now_ms > due_ms.load(std::memory_order_acquire) + kStaleMs;
    }
    // The frame's side: true exactly once, on the frame that sends the message.
    bool frame(int64_t now_ms) {
        if (move(State::Waiting, State::Seen)) return false;
        return now() == State::Due && now_ms >= due_ms.load(std::memory_order_acquire) && move(State::Due, State::Sent);
    }
};

// Whether this library can do it: the places were read on this build only.
#ifdef CK3_TARGET_1_21_2
inline constexpr bool kAvailable = true;
#else
inline constexpr bool kAvailable = false;
#endif

}  // namespace bridge::quit_game

namespace bridge {
// The message is due or out: the game-thread queue runs nothing more, so that nothing of ours holds the session's mutex or
// wants the game-state guard while the exit takes both.
bool quit_game_due();
}  // namespace bridge
