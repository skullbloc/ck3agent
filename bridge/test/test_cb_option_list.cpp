// test_cb_option_list.cpp: the option list grows past the bridge's buffer the way the
// game grows it, and only the grown buffer is freed. NO GAME.
#include "cb_option_list.h"

#include <cstdio>
#include <cstring>

namespace co = bridge::cb_options;

static int fails = 0;
static void ok(bool c, const char* what) {
    if (!c) { ++fails; std::printf("FAIL %s\n", what); }
}

// The game's append (0x06cd2c90), through the raw header and the vtable slots only.
static void append(void* header, unsigned char fill) {
    constexpr std::size_t stride = 0x98;
    auto* h = static_cast<unsigned char*>(header);
    auto& data = *reinterpret_cast<unsigned char**>(h);
    auto& cap = *reinterpret_cast<std::uint32_t*>(h + 0x08);
    auto& count = *reinterpret_cast<std::uint32_t*>(h + 0x0C);
    void* a = *reinterpret_cast<void**>(h + 0x10);
    void** vt = *static_cast<void***>(a);
    if (count == cap) {
        const std::uint32_t grown = cap * 2;
        auto* n = static_cast<unsigned char*>(
            reinterpret_cast<void* (*)(void*, std::size_t, std::size_t)>(vt[co::kAllocSlot])(a, grown * stride, 8));
        std::memcpy(n, data, count * stride);
        reinterpret_cast<void (*)(void*, void*, std::size_t)>(vt[co::kFreeSlot])(a, data, 8);
        data = n;
        cap = grown;
    }
    std::memset(data + count++ * stride, fill, stride);
}

int main() {
    alignas(16) unsigned char own[4 * 0x98] = {};     // on the stack: free() of it aborts
    {
        co::List list(own, 4);
        for (int i = 0; i < 4; ++i) append(&list, static_cast<unsigned char>(i + 1));
        ok(list.data == own && list.count == 4, "a full list stays in the bridge's buffer");
    }
    {
        co::List list(own, 4);
        for (int i = 0; i < 40; ++i) append(&list, static_cast<unsigned char>(i + 1));   // grows four times
        ok(list.data != own && list.count == 40, "one entry more moves the list");
        const auto* d = static_cast<const unsigned char*>(list.data);
        bool kept = true;
        for (int i = 0; i < 40; ++i) kept = kept && d[i * 0x98] == i + 1;
        ok(kept, "every entry is kept");
    }
#ifndef _WIN32
    ok(co::kAllocSlot * sizeof(void*) == 0x10 && co::kFreeSlot * sizeof(void*) == 0x18, "the slots the game calls");
#endif
    if (!fails) std::printf("PASS\n");
    return fails != 0;
}
