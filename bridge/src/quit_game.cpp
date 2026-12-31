// quit_game.cpp -- the engine's side of quit_game.h.
#include "quit_game.h"

#include "action_dispatch_internal.h"
#include "bridge.h"
#include "ck3_offsets.h"

#include <chrono>
#include <mutex>
#include <string>
#include <thread>

namespace bridge {

static bool refuse(std::string* out, const char* reason, const char* hint) {
    ResponseBuilder r; r.begin_object();
    r.key("success"); r.value_bool(false);
    r.key("action");  r.value_string("quit_game");
    r.key("reason");  r.value_string(reason);
    r.key("hint");    r.value_string(hint);
    r.end_object();
    if (out) *out = r.take();
    return false;
}

#ifdef CK3_TARGET_1_21_2
namespace {

using FrameFn = uintptr_t (*)(void* idler, uintptr_t arg);
using PostFn = void (*)(void* idler, int message, int value, void* payload);

quit_game::OneShot      g_shot;
std::mutex              g_quit_mutex;        // one request at a time
std::atomic<uintptr_t>  g_frame_orig{0};
std::atomic<uintptr_t>  g_frame_slot{0};

int64_t now_ms() {
    using namespace std::chrono;
    return duration_cast<milliseconds>(steady_clock::now().time_since_epoch()).count();
}

void put_back() {
    const uintptr_t slot = g_frame_slot.load(), orig = g_frame_orig.load();
    if (slot && orig) write_to_readonly(reinterpret_cast<void*>(slot), &orig, sizeof orig);
}

// The main thread, once a frame, while a request stands.
uintptr_t frame_with_quit(void* idler, uintptr_t arg) {
    const FrameFn orig = reinterpret_cast<FrameFn>(g_frame_orig.load(std::memory_order_acquire));
    if (g_shot.frame(now_ms())) {
        put_back();
        if (g_logfile) {
            fprintf(g_logfile, "[CK3-Bridge] quit_game: the menu's Exit to Desktop is sent\n");
            fflush(g_logfile);
        }
        const uintptr_t table = *reinterpret_cast<uintptr_t*>(idler);
        const PostFn post = *reinterpret_cast<PostFn*>(table + ::quit_menu::POST_SLOT);
        post(idler, static_cast<int>(::quit_menu::EXIT_MESSAGE), 1, nullptr);   // 1: the button's yes, with the exit save
    }
    return orig(idler, arg);
}

}  // namespace

bool quit_game_due() { return g_shot.now() == quit_game::State::Due || g_shot.now() == quit_game::State::Sent; }

bool do_quit_game(const char* /*params_json*/, std::string* out) {
    std::lock_guard<std::mutex> one(g_quit_mutex);
    safe_read_clear();
    if (g_shot.stale(now_ms()) && g_shot.move(quit_game::State::Due, quit_game::State::Idle)) put_back();

    const bool standing = g_shot.now() != quit_game::State::Idle;
    bool in_game = false;
    if (!standing) {
        const uintptr_t idler = safe_read_offset<uintptr_t>(ck3::globals::IDLER_SINGLETON);
        const uintptr_t table = idler ? safe_read<uintptr_t>(idler) : 0;
        in_game = table == g_base_addr + ::quit_menu::INGAME_IDLER_VTABLE;
        const bool frontend = table == g_base_addr + ::quit_menu::FRONTEND_IDLER_VTABLE;
        const uintptr_t slot = table + ::quit_menu::FRAME_SLOT;
        const uintptr_t orig = in_game || frontend ? safe_read<uintptr_t>(slot) : 0;
        if (safe_read_had_fault()) return answer_memory_access_fault("quit_game", out);
        if (!orig)
            return refuse(out, "not_in_a_menu_or_game",
                               "the game is starting or loading; ask again when its main menu or a game is up");
        if (in_game) {
            // As opening the menu does: the world stands still first, and the day that is running ends. The exit takes
            // the game-state guard and then the session's mutex; a day holds that mutex while it waits for the guard.
            clock_write(ClockWrite::Pause, ClockOrigin::Session);
            for (int i = 0; i < 2; ++i) {
                if (!run_on_game_thread([](std::string*) {}, kGameThreadReadWaitMs, nullptr))
                    return refuse(out, "game_busy",
                                  "the game is paused, but the day it was running has not ended; nothing was sent; ask again");
                std::this_thread::sleep_for(std::chrono::milliseconds(100));   // a day the clock had already asked for
            }
        }
        g_frame_slot.store(slot);
        g_frame_orig.store(orig, std::memory_order_release);
        g_shot.begin();
        const uintptr_t mine = reinterpret_cast<uintptr_t>(&frame_with_quit);
        if (!write_to_readonly(reinterpret_cast<void*>(slot), &mine, sizeof mine)) {
            g_shot.give_up();
            return refuse(out, "frame_not_reached", "the bridge could not reach the game's frame; nothing was sent");
        }
        for (int waited = 0; g_shot.now() == quit_game::State::Waiting && waited < quit_game::kFrameWaitMs; waited += 10)
            std::this_thread::sleep_for(std::chrono::milliseconds(10));
        if (g_shot.give_up()) {
            put_back();
            return refuse(out, "frame_not_reached",
                               "no frame of the game came by (it is busy or hangs); nothing was sent; ask again");
        }
        g_shot.schedule(now_ms());
    }
    ResponseBuilder r; r.begin_object();
    r.key("success"); r.value_bool(true);
    r.key("action");  r.value_string("quit_game");
    r.key("status");  r.value_string(standing ? "already_quitting" : "quitting");
    if (!standing) { r.key("in_game"); r.value_bool(in_game); }
    r.key("notes");
    r.value_string("The game's own Exit to Desktop goes out in under a second. With a game loaded it is paused, and writes its exit "
                   "save first; this connection closes when the process ends, which is the sign that it did.");
    r.end_object();
    if (out) *out = r.take();
    return true;
}
#else
bool quit_game_due() { return false; }
bool do_quit_game(const char* /*params_json*/, std::string* out) {
    return refuse(out, "unavailable_on_build", "the menu's exit has not been read in the CK3 this library is for");
}
#endif

}  // namespace bridge
