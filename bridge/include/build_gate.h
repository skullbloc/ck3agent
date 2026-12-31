// build_gate.h — what this library does not run on the CK3 build it was made for.
//
// A library for another build (cmake -DCK3_TARGET=<build>) is the same source against that
// build's values. Where a startup stage or an action can reach a value nobody has read there,
// the generated build_gates.h lists it (re/scripts/port_match/gen_build_offsets.py): the stage
// is not run, the action answers `unavailable_on_build` before its handler does. For the
// pinned build both lists are empty and every test below is a constant.
#pragma once

#include <cstring>

#ifdef CK3_TARGET_BUILD
#include "build_gates.h"
#endif

namespace bridge::build_gate {

#ifdef CK3_TARGET_BUILD
inline const char* find(const Row* r, const char* name) {
    for (; name && r->name; ++r)
        if (std::strcmp(r->name, name) == 0) return r->missing;
    return nullptr;
}
//: a value the stage or the action needs and this build has none for; nullptr = it runs
inline const char* stage_missing(const char* stage) { return find(kStagesOff, stage); }
inline const char* action_missing(const char* action) { return find(kActionsOff, action); }
inline const char* template_missing(const char* name) { return find(kTemplatesOff, name); }   // of script_action
#else
inline constexpr const char* kBuild = "";
inline constexpr const char* stage_missing(const char*) { return nullptr; }
inline constexpr const char* action_missing(const char*) { return nullptr; }
inline constexpr const char* template_missing(const char*) { return nullptr; }
#endif

inline bool runs(const char* stage) { return stage_missing(stage) == nullptr; }

}  // namespace bridge::build_gate
