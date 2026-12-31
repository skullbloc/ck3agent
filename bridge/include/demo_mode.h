// demo_mode.h — the demo product's runtime switch (ck3demo/, "play CK3 against
// a ruler driven by Claude").
//
// CK3_BRIDGE_DEMO=1 in the game's environment, read once, turns on two things
// and turns off two others. Nothing else reads it.
//
//   ON   the demo script templates (script_templates.h is_demo_template):
//        without the switch do_script_action refuses them `demo_mode_off`,
//        before any argument is read or any script composed.
//   OFF  the no-client fallback that releases the game's own EVENT pause every
//        daily tick (bridge_init.cpp, the `else if (s_ticked ...)` branch of the
//        drain's event handling, and event_handler.cpp auto_respond_pending_events'
//        unpause): a human reading a popup is never unpaused by the bridge.
//   OFF  every UI-input path (kDemoRefusedVerbs: synthetic clicks and the
//        observer-lobby unpause): refused `demo_mode_human_player` at the
//        dispatch choke point (dispatch_router.cpp dispatch_action).
//
// Exactly "1" turns it on; anything else (unset, "0", "yes", " 1") is off, so a
// typo leaves the bridge as it has always been rather than half-on.
//
// Header-only and engine-free: test_demo_templates.cpp checks every function.
#pragma once

#include <cstdlib>
#include <cstring>

namespace bridge::demo_mode {

inline constexpr const char* kEnv = "CK3_BRIDGE_DEMO";
inline constexpr const char* kRefusalOff = "demo_mode_off";
inline constexpr const char* kRefusalHuman = "demo_mode_human_player";

//: The value that turns the switch on.
inline bool env_on(const char* v) { return v != nullptr && std::strcmp(v, "1") == 0; }

//: The process's switch, read once (the environment does not change under a
//: running game).
inline bool on() {
    static const bool v = env_on(std::getenv("CK3_BRIDGE_DEMO"));   // kEnv, as a literal (the env census reads literals)
    return v;
}

//: The verbs that put input into the game's UI or release its pause on a
//: screen the human may be reading. Refused whenever the switch is on.
inline constexpr const char* kDemoRefusedVerbs[] = {
    "inject_mouse_click",       // XTest / uinput click at (x, y)
    "select_observe_default",   // XTest / uinput clicks on the lobby
    "enter_observe_mode",       // an unpause (ClockOrigin::ObserveMode) from the lobby view
};

inline bool verb_refused(bool demo, const char* verb) {
    if (!demo || !verb) return false;
    for (const char* v : kDemoRefusedVerbs)
        if (std::strcmp(v, verb) == 0) return true;
    return false;
}

//: Whether the no-client fallback may release the game's own event pause.
inline bool auto_respond_allowed(bool demo) { return !demo; }

}  // namespace bridge::demo_mode
