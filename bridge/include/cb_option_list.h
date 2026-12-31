#pragma once
// cb_option_list.h: the option list CB_VALIDITY_CHECK fills, with an allocator the
// game may really call. The game appends one 0x98-byte entry per claimant or title;
// at count == capacity it takes a new buffer from the list's allocator, moves the
// entries and gives the old buffer back (0x06cd2c90, 0x06cd4de0: object -> vtable,
// alloc +0x10, free +0x18). The address passed before was no vtable but bytes of
// .gcc_except_table, so one entry too many was a jump through garbage: two recorded
// crashes of the game, at count == capacity == 32.
#include <cstddef>
#include <cstdint>
#include <cstdlib>

namespace bridge {
namespace cb_options {

struct Allocator {
    void* const* vtable;
    const void* own;      // the bridge's first buffer: never handed to free()
};

inline void* list_alloc(void*, std::size_t bytes, std::size_t) { return std::malloc(bytes); }
inline void list_free(void* self, void* p, std::size_t) {
    if (p != static_cast<const Allocator*>(self)->own) std::free(p);
}

// Itanium has two destructor slots, MSVC one (ck3_offsets_win.h ALLOCATOR_FREE_SLOT).
#ifdef _WIN32
inline constexpr std::size_t kAllocSlot = 1, kFreeSlot = 2;
#else
inline constexpr std::size_t kAllocSlot = 2, kFreeSlot = 3;
#endif

inline void* const* list_vtable() {
    static void* t[8] = {};
    t[kAllocSlot] = reinterpret_cast<void*>(&list_alloc);
    t[kFreeSlot] = reinterpret_cast<void*>(&list_free);
    return t;
}

struct List {
    void* data;
    std::uint32_t capacity;
    std::uint32_t count;
    Allocator* allocator;
    Allocator alloc_obj;          // past the game's three fields; it lives as long as the list

    List(void* storage, std::uint32_t cap)
        : data(storage), capacity(cap), count(0), allocator(&alloc_obj), alloc_obj{list_vtable(), storage} {}
    List(const List&) = delete;
    List& operator=(const List&) = delete;
    // A grown buffer is ours to give back; the first one is the caller's.
    ~List() { list_free(&alloc_obj, data, 8); }
};
static_assert(offsetof(List, capacity) == 0x08 && offsetof(List, count) == 0x0C && offsetof(List, allocator) == 0x10,
              "the game's array header");

}  // namespace cb_options
}  // namespace bridge
