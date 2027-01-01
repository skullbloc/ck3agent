// read_gaps.h — what a read could not see, said in its reply. Engine-free: ids, counts and words only.
//
// A list that does not read (a pointer that is not mapped, a count outside the limits a real one keeps, a row whose
// object does not resolve) is not an empty list, and a list stopped at the bridge's own limit is not a whole one. The
// handlers name both here while they read; the dispatch adds what was named to the reply it is about:
//   "incomplete": true, "unread": ["claims"], "cut": ["claims: the first 50 of 73"]
// A null pointer beside a count of 0 is the game's own empty list and names nothing.
#pragma once

#include <cstdint>
#include <cstdio>
#include <string>
#include <utility>
#include <vector>

namespace bridge::read_gaps {

struct Gaps {
    std::vector<std::string> unread;
    std::vector<std::string> cut;
    bool any() const { return !unread.empty() || !cut.empty(); }
};

inline thread_local Gaps t_gaps;
constexpr size_t kMaxNamed = 24;   // distinct names in one reply; a reply that has more is incomplete all the same

inline void add(std::vector<std::string>& to, std::string what) {
    for (const std::string& s : to) if (s == what) return;
    if (to.size() < kMaxNamed) to.push_back(std::move(what));
}

// `what` did not read, in part or in whole.
inline void unread(const char* what) { add(t_gaps.unread, what); }

// The words for a pointer that is not mapped, where the code names nothing better: the part being read now.
inline thread_local const char* t_part = nullptr;
struct Part {                                   // names it for a block; blocks nest
    const char* outer;
    explicit Part(const char* what) : outer(t_part) { t_part = what; }
    ~Part() { t_part = outer; }
    Part(const Part&) = delete;
    Part& operator=(const Part&) = delete;
};

// `mapped` as given; a pointer the game set (neither null nor all ones) that is not mapped is named.
inline bool seen(uintptr_t p, bool mapped) {
    if (!mapped && p != 0 && p != ~uintptr_t{0}) unread(t_part ? t_part : "a part of it");
    return mapped;
}

// `what` was stopped at `shown` rows; `of` is how many there are, or -1 when that is not known.
inline void cut(const char* what, int64_t shown, int64_t of = -1) {
    std::string s = std::string(what) + ": the first " + std::to_string(shown);
    if (of >= 0) s += " of " + std::to_string(of);
    add(t_gaps.cut, std::move(s));
}

// A count read from the game: itself within 0..limit, else 0 with `what` named unread.
template <typename Int>
inline Int count(Int n, int64_t limit, const char* what) {
    const int64_t v = static_cast<int64_t>(n);
    if (v >= 0 && v <= limit) return n;
    unread(what);
    return 0;
}

// The same for a list: a count above 0 whose storage is not readable is unread too.
template <typename Int>
inline Int list(bool readable, Int n, int64_t limit, const char* what) {
    n = count(n, limit, what);
    if (n > 0 && !readable) { unread(what); return 0; }
    return n;
}

// ,"incomplete":true,... before the closing brace of `reply`, when something was named and it is an object. A reply that
// says so already (a handler reached through another) keeps its own words and gains none.
inline void mark(std::string& reply, const Gaps& g) {
    if (!g.any() || reply.empty() || reply.back() != '}' || reply.find("\"incomplete\":true") != std::string::npos) return;
    reply.pop_back();
    const size_t k = reply.find_last_not_of(" \t\r\n");
    if (k != std::string::npos && reply[k] != '{') reply += ',';
    reply += "\"incomplete\":true";
    auto words = [&](const char* key, const std::vector<std::string>& v) {
        if (v.empty()) return;
        reply += std::string(",\"") + key + "\":[";
        for (size_t i = 0; i < v.size(); i++) reply += (i ? ",\"" : "\"") + v[i] + "\"";   // our own words: nothing to escape
        reply += ']';
    };
    words("unread", g.unread);
    words("cut", g.cut);
    reply += '}';
}

// One handler's reads: what they name goes into the reply in *out on the way out, by any return. Nested scopes (a handler
// that calls another by its action) keep their own.
class Scope {
public:
    explicit Scope(std::string* out)
        : out_(out), outer_(std::exchange(t_gaps, Gaps{})), part_(std::exchange(t_part, nullptr)) {}
    ~Scope() {
        if (out_) mark(*out_, t_gaps);
        t_gaps = std::move(outer_);
        t_part = part_;
    }
    Scope(const Scope&) = delete;
    Scope& operator=(const Scope&) = delete;
private:
    std::string* out_;
    Gaps outer_;
    const char* part_;
};

}  // namespace bridge::read_gaps
