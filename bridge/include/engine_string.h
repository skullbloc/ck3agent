// engine_string.h: an empty std::string of the GAME's kind, for an engine function that writes its words
// into one. libstdc++: {ptr, length, 16 inline}; MSVC: {16 inline or ptr, length, capacity}, inline while the
// capacity is 15 or less. The game allocates with its own heap: on Linux that is operator delete's; on
// Windows it is not this module's, so a long text is left to it. Keep ONE of these across a loop there:
// empty_words() empties it and keeps what it holds.
#pragma once
#include <cstdint>
#include <cstring>
#include <new>
#include <string>

#include "bridge.h"   // safe_read_game_string

namespace bridge {

class EngineString {
public:
    EngineString() { fresh_words(); }
    EngineString(const EngineString&) = delete;
    EngineString& operator=(const EngineString&) = delete;
    void* engine_out() { return w_; }
    std::string engine_words(size_t max) const {
        std::string s = safe_read_game_string(reinterpret_cast<uintptr_t>(w_));
        return s.size() < max ? s : std::string();
    }
#if defined(_WIN32)
    void empty_words() {
        std::memset(w_[3] <= 15 ? static_cast<void*>(w_) : reinterpret_cast<void*>(w_[0]), 0, 1);
        w_[2] = 0;
    }
#else
    ~EngineString() { drop_words(); }
    void empty_words() { drop_words(); fresh_words(); }
#endif

private:
    alignas(16) uint64_t w_[4];
    void fresh_words() {
        std::memset(w_, 0, sizeof w_);
#if defined(_WIN32)
        w_[3] = 15;
#else
        w_[0] = reinterpret_cast<uintptr_t>(w_ + 2);
#endif
    }
#if !defined(_WIN32)
    void drop_words() {
        if (w_[0] && w_[0] != reinterpret_cast<uintptr_t>(w_ + 2)) ::operator delete(reinterpret_cast<void*>(w_[0]));
    }
#endif
};

}  // namespace bridge
