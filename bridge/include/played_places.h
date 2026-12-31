// played_places.h -- the places of the game's script where `is_ai` of the seat's ruler is answered as for a player, whoever
// asks and on whatever thread. A scheme asks again for months after the send, where no scope of ours is armed
// (asked_as_played.h), and two of seduce's questions then treat a ruler the AI runs unlike a player:
//
//   kFaithful  in the success chance: a married target who would not cheat is -1000 to an AI's ruler; a player's penalty goes
//              by how the target likes the spouse
//   kGoOnOrStop  at the end: an AI's ruler gets the roll at once, a player the event that asks him to go on or to stop
//
// The council task task_find_secrets asks twice too, when it is set and again every 30 days while it runs:
//
//   kSpyShown    is it shown: an AI's ruler needs low honour and a spymaster of intrigue 15; a player nothing
//   kSpyTarget   whose court: an AI's ruler a rival's or a vassal's; a player any of count's rank or more in diplomatic range
//
// These are one group per file, each looked for, found and switched on by itself. The ruler's own AI, weighing the task, is
// answered so too.
//
// A trigger object carries where the script wrote it (ck3_offsets.h trigger_struct), so a place is one object. The objects are
// looked for once, among the live CIsAITrigger objects, by file and line, beside the text the file has there; anything but
// exactly one object per place, with the file's other `is_ai` where they are known to stand, is not found, and seduce is not
// started. A match is an address compared, then the object's own line: nothing is locked, and nothing of the world is written.
//
// PURE but for the scan at the end (Linux), which reads this process's own memory. Host test: test_played_places.cpp.
#pragma once
#include <atomic>
#include <cstdint>
#include <cstring>
#include <string>
#include <string_view>
#include <vector>

namespace bridge {
namespace played {

inline constexpr const char* kPlacesFile = "common/schemes/scheme_types/seduce_scheme.txt";
inline constexpr const char* kSpyFile = "common/council_tasks/00_spymaster_tasks.txt";
enum PlaceId : int { kFaithful = 0, kGoOnOrStop = 1, kSpyShown = 2, kSpyTarget = 3 };
enum GroupId : int { kSeducePlaces = 0, kSpyPlaces = 1 };
struct Place {
    int group;
    int line;                   // 1-based, as the trigger object has it
    const char* here;           // that line, comments and white space taken out
    const char* before;         // the nearest line with text above it, likewise
    const char* after;          // and below it
};
inline constexpr Place kPlaces[] = {
    {kSeducePlaces, 486, "limit={scope:owner={is_ai=yes}}", "if={", "add=-1000"},
    {kSeducePlaces, 1063, "is_ai=no", "limit={", "use_seduce_secrecy_trigger={"},
    {kSpyPlaces, 587, "is_ai=yes", "limit={", "}"},
    {kSpyPlaces, 603, "is_ai=yes", "limit={", "}"},
};
inline constexpr int kPlaceCount = sizeof kPlaces / sizeof kPlaces[0];
// A file, and every line of it that asks `is_ai`.
struct Group { const char* file; int n; int is_ai[6]; };
inline constexpr Group kGroups[] = {
    {kPlacesFile, 6, {43, 99, 104, 117, 486, 1063}},
    {kSpyFile, 2, {587, 603}},
};
inline constexpr int kGroupCount = sizeof kGroups / sizeof kGroups[0];

// A line of script without its comment and its white space.
inline std::string bare(std::string_view line) {
    std::string o;
    for (char c : line) {
        if (c == '#') break;
        if (static_cast<unsigned char>(c) > ' ' && static_cast<unsigned char>(c) < 0x80) o += c;
    }
    return o;
}

// Why the file's text is not the one the places were read from, or nullptr.
inline const char* text_differs(std::string_view text, int group = kSeducePlaces) {
    std::vector<std::string> l{""};                      // l[n] is line n
    for (size_t p = 0; p <= text.size();) {
        size_t e = text.find('\n', p);
        if (e == std::string_view::npos) e = text.size();
        l.push_back(bare(text.substr(p, e - p)));
        p = e + 1;
    }
    const int n = static_cast<int>(l.size());
    for (const Place& w : kPlaces) {
        if (w.group != group) continue;
        if (w.line >= n || l[w.line] != w.here) return "text_not_at_the_line";
        int a = w.line - 1, b = w.line + 1;
        while (a > 0 && l[a].empty()) --a;
        while (b < n && l[b].empty()) ++b;
        if (l[a] != w.before || b >= n || l[b] != w.after) return "text_around_the_line_differs";
    }
    const Group& g = kGroups[group];
    int k = 0;
    for (int i = 1; i < n; ++i) {
        if (l[i].find("is_ai=") == std::string::npos) continue;
        if (k >= g.n || g.is_ai[k] != i) return "is_ai_asked_elsewhere_too";
        ++k;
    }
    return k == g.n ? nullptr : "is_ai_asked_elsewhere_too";
}

// A live `is_ai` trigger of a group's file.
struct Hit { uintptr_t obj = 0; int line = 0; int group = kSeducePlaces; };
struct Found { const char* why = nullptr; uintptr_t obj[kPlaceCount] = {}; };
inline Found judge(const std::vector<Hit>& hits, int group = kSeducePlaces) {
    Found f;
    bool any = false;
    for (const Hit& h : hits) {
        if (h.group != group) continue;
        any = true;
        bool known = false;
        for (int k = 0; k < kGroups[group].n; ++k) known = known || kGroups[group].is_ai[k] == h.line;
        if (!known) { f.why = "object_at_an_unknown_line"; return f; }
        for (int i = 0; i < kPlaceCount; ++i) {
            if (kPlaces[i].group != group || kPlaces[i].line != h.line) continue;
            if (f.obj[i]) { f.why = "two_objects_for_one_place"; return f; }
            f.obj[i] = h.obj;
        }
    }
    for (int i = 0; i < kPlaceCount; ++i)
        if (kPlaces[i].group == group && !f.obj[i]) { f.why = !any ? "no_object_of_the_file" : "no_object_at_the_line"; return f; }
    return f;
}

// ── what the hook reads, on any thread ───────────────────────────────────────────────────────
inline constexpr int kHeldMax = 8;
struct alignas(64) PlaceTable {
    std::atomic<uintptr_t> obj[kPlaceCount] = {};       // 0: not found, or switched off; no trigger is at 0
    std::atomic<uint32_t> held[kHeldMax] = {};          // the full ids of the rulers sessions hold
    alignas(64) std::atomic<uint64_t> asked[kPlaceCount] = {};   // about anyone
    std::atomic<uint64_t> ours[kPlaceCount] = {};       // about a held ruler, answered as for a player
    std::atomic<uint64_t> moved{0};                     // the address matched and the object was another by then
};
inline PlaceTable& place_table() { static PlaceTable t; return t; }

inline constexpr size_t kTriggerFileLen = 0x18, kTriggerFile = 0x10, kTriggerLine = 0x20;   // ck3_offsets.h trigger_struct

inline void publish_places(const Found& f, int group = kSeducePlaces) {
    for (int i = 0; i < kPlaceCount; ++i)
        if (kPlaces[i].group == group) place_table().obj[i].store(f.why ? 0 : f.obj[i], std::memory_order_release);
}
inline bool places_published(int group = kSeducePlaces) {
    for (int i = 0; i < kPlaceCount; ++i)
        if (kPlaces[i].group == group && !place_table().obj[i].load(std::memory_order_acquire)) return false;
    return true;
}
// The rulers held now; more than the table has room for are left out, and place_holds() says no of them.
inline void set_held(const std::vector<uint32_t>& ids) {
    for (int i = 0; i < kHeldMax; ++i)
        place_table().held[i].store(i < static_cast<int>(ids.size()) ? ids[i] : 0, std::memory_order_release);
}
inline bool place_holds(uint32_t id) {
    if (!id) return false;
    for (const auto& h : place_table().held)
        if (h.load(std::memory_order_relaxed) == id) return true;
    return false;
}

// `self` is the trigger being evaluated, `type`/`id` whom it asks about (4: a character). Is the answer ours, "no"?
inline bool answers_by_place(const void* self, uint16_t type, uint32_t id) {
    constexpr auto rx = std::memory_order_relaxed;
    const uintptr_t me = reinterpret_cast<uintptr_t>(self);
    PlaceTable& t = place_table();
    for (int i = 0; i < kPlaceCount; ++i) {
        if (me != t.obj[i].load(rx) || !me) continue;
        // The game is calling this object, so it can be read. After a reload of the script the address may be another's.
        if (*reinterpret_cast<const int32_t*>(me + kTriggerLine) != kPlaces[i].line ||
            *reinterpret_cast<const uint64_t*>(me + kTriggerFileLen) < std::strlen(kGroups[kPlaces[i].group].file)) {
            t.moved.fetch_add(1, rx);
            return false;
        }
        t.asked[i].fetch_add(1, rx);
        if (type != 4 || !place_holds(id)) return false;
        t.ours[i].fetch_add(1, rx);
        return true;
    }
    return false;
}

}  // namespace played
}  // namespace bridge

#ifndef _WIN32
#include <cstdio>
#include <fcntl.h>
#include <sys/mman.h>
#include <sys/uio.h>
#include <unistd.h>

namespace bridge {
namespace played {

struct ScanStats { uint64_t bytes = 0, unread = 0; int regions = 0, objects = 0; };

// Every live object whose first word is `vtable` and whose file ends in a group's, from this process's writable private
// memory. All that is read lands in one mapping of its own, which is not scanned: a copy there would count as an object.
// Reads go through the kernel, so memory that goes away meanwhile is a gap in `unread` and no fault.
inline bool scan_is_ai(uintptr_t vtable, std::vector<Hit>* out, ScanStats* st) {
    constexpr size_t kChunk = 1u << 20, kSide = 4096;
    uint8_t* const buf = static_cast<uint8_t*>(mmap(nullptr, kChunk + kSide, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0));
    if (buf == MAP_FAILED) return false;
    const uintptr_t mine = reinterpret_cast<uintptr_t>(buf);
    const pid_t pid = getpid();
    auto read = [&](uintptr_t from, void* to, size_t n) -> size_t {
        iovec l{to, n}, r{reinterpret_cast<void*>(from), n};
        const ssize_t got = process_vm_readv(pid, &l, 1, &r, 1, 0);
        return got > 0 ? static_cast<size_t>(got) : 0;
    };
    struct Region { uintptr_t lo, hi; };
    std::vector<Region> regions;
    std::FILE* f = std::fopen("/proc/self/maps", "r");
    if (!f) { munmap(buf, kChunk + kSide); return false; }
    char line[1024];
    while (std::fgets(line, sizeof line, f)) {
        unsigned long lo = 0, hi = 0, ino = 0;
        char perm[8] = {};
        if (std::sscanf(line, "%lx-%lx %7s %*s %*s %lu", &lo, &hi, perm, &ino) != 4) continue;
        if (perm[0] != 'r' || perm[1] != 'w' || perm[3] != 'p' || ino != 0) continue;
        // a mapping of the kernel's joined to a neighbour's: cut ours out of it
        if (mine >= lo && mine < hi) {
            if (mine > lo) regions.push_back({lo, mine});
            if (mine + kChunk + kSide < hi) regions.push_back({mine + kChunk + kSide, hi});
        } else {
            regions.push_back({lo, hi});
        }
    }
    std::fclose(f);
    uint8_t* const side = buf + kChunk;
    // Reserved memory nobody wrote to is passed over: reading it would only make the kernel map it.
    const int pages = open("/proc/self/pagemap", O_RDONLY | O_CLOEXEC);
    const size_t page = static_cast<size_t>(sysconf(_SC_PAGESIZE));
    auto touched = [&](uintptr_t a, size_t n) {
        if (pages < 0) return true;
        uint64_t e[kChunk / 4096 + 1];
        const size_t want_n = (n + page - 1) / page * 8;
        if (want_n > sizeof e || pread(pages, e, want_n, static_cast<off_t>(a / page * 8)) != static_cast<ssize_t>(want_n)) return true;
        for (size_t i = 0; i < want_n / 8; ++i)
            if (e[i] >> 62) return true;                      // present, or in swap
        return false;
    };
    for (const Region& g : regions) {
        ++st->regions;
        for (uintptr_t a = g.lo; a < g.hi; a += kChunk) {
            const size_t n = g.hi - a < kChunk ? g.hi - a : kChunk;
            if (!touched(a, n)) continue;
            const size_t got = read(a, buf, n);
            st->bytes += got;
            st->unread += n - got;
            const uint64_t* w = reinterpret_cast<const uint64_t*>(buf);
            for (size_t i = 0; i < got / 8; ++i) {
                if (w[i] != vtable) continue;
                const uintptr_t obj = a + i * 8;
                if (read(obj, side, 0x30) != 0x30) continue;
                ++st->objects;
                const uintptr_t file = *reinterpret_cast<const uintptr_t*>(side + kTriggerFile);
                const uint64_t len = *reinterpret_cast<const uint64_t*>(side + kTriggerFileLen);
                const int at = *reinterpret_cast<const int32_t*>(side + kTriggerLine);
                for (int k = 0; k < kGroupCount; ++k) {
                    const size_t want = std::strlen(kGroups[k].file);
                    if (len < want || len > 1024 || read(file + (len - want), side + 0x40, want) != want ||
                        std::memcmp(side + 0x40, kGroups[k].file, want) != 0) continue;
                    out->push_back({obj, at, k});
                    break;
                }
            }
        }
    }
    if (pages >= 0) close(pages);
    munmap(buf, kChunk + kSide);
    return true;
}

}  // namespace played
}  // namespace bridge
#endif
