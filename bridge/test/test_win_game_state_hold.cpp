// The console call under the game's guard on Windows (game_state_hold.h, re_console_lock_win.md).
//   no argument   the lock reading (srw_guard_owner) on a real SRWLOCK and the C++ library's recursive mutex
//   <ck3.exe>     the pinned game's OWN guard constructor, destructor and mutex functions, called in this process
//                 on a stand-in application: the image is mapped, its entry point never runs, no game starts.
//                 One frame that holds the guard and waits for a job, one script call that meets it: called
//                 bare the three wait for one another (the control), called under the hold they do not.
//                 Then demo_letter_text's store (demo_text_store.h run) on the game's own text-store functions.
#include <windows.h>

#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <mutex>
#include <thread>

#include "demo_text_store.h"
#include "game_state_hold.h"
#include "localized_text_win.h"
#include "windows/ck3_offsets_win.h"

using namespace std::chrono_literals;
namespace wg = ck3_win::globals;
namespace wf = ck3_win::funcs;
namespace ws = ck3_win::struct_layout;
static int g_fail = 0;
#define CHECK(c) do { if (!(c)) { std::printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); ++g_fail; } } while (0)

// The game reads its thread's block at gs:[0x58][0]: this process's own static block, which must reach that far.
static thread_local volatile unsigned char t_block[0x1000];
static unsigned char* tls0() { return *reinterpret_cast<unsigned char**>(__readgsqword(0x58)); }
static constexpr size_t kTlsHolds = 0x149, kTlsKind = 0x130;

static std::uintptr_t g_img = 0;
template <class F> static F fn(std::uint32_t rva) { return reinterpret_cast<F>(g_img + rva); }
static void game_ctor(void* g, int mode, const char* where) {
    fn<void* (*)(void*, int, int, const char*)>(wf::GAME_STATE_GUARD_CTOR)(g, mode, mode == 2 ? 1 : 0, where);
}
static void game_dtor(void* g) { fn<void (*)(void*)>(wf::GAME_STATE_GUARD_DTOR)(g); }
// The C++ library's own functions inside the image; found by the guard's calls, used by this test only.
static constexpr std::uint32_t kMtxLock = 0x03CEE7FC, kMtxUnlock = 0x03CEE820, kMtxInit = 0x03CEE7CC;
static constexpr int kRecursiveTry = 0x102;

static int owner_now() {
    const auto app = *fn<std::uintptr_t*>(wg::APPLICATION_PTR);
    return bridge::srw_guard_owner(*fn<volatile std::uint64_t*>(wg::GAME_STATE_SRW),
                                   *reinterpret_cast<volatile std::uint32_t*>(app + ws::GUARD_APP_MUTEX_OWNER),
                                   static_cast<int>(GetCurrentThreadId()));
}

// A job's read: under the byte nothing, else the application's mutex.
static void read_registry() {
    if (*fn<volatile unsigned char*>(wg::READERS_NEED_NO_LOCK)) return;
    void* m = reinterpret_cast<void*>(*fn<std::uintptr_t*>(wg::APPLICATION_PTR) + ws::GUARD_APP_MUTEX);
    fn<int (*)(void*)>(kMtxLock)(m);
    fn<int (*)(void*)>(kMtxUnlock)(m);
}
// The effect function in small: 0xDF4B9C..0xDF4BA8 save and clear, a read, the guard in mode 2, the byte put back.
static void console_effect() {
    auto* byte = fn<volatile unsigned char*>(wg::READERS_NEED_NO_LOCK);
    const unsigned char was = *byte;
    *byte = 0;
    read_registry();
    alignas(16) unsigned char g[bridge::GameStateHold::kSize] = {};
    game_ctor(g, 2, "console");
    game_dtor(g);
    *byte = was;
}

static bool within(std::atomic<bool>& f, std::chrono::milliseconds t) {
    for (const auto end = std::chrono::steady_clock::now() + t; std::chrono::steady_clock::now() < end;) {
        if (f) return true;
        std::this_thread::sleep_for(1ms);
    }
    return f;
}

// Returns whether the frame's job ended while the frame waited; a frame that gives up lets all three go on.
static bool meet(bool held) {
    std::atomic<bool> in_frame{false}, job_done{false}, call_done{false};
    bool ended = false;
    std::thread worker;
    std::thread frame([&] {
        alignas(16) unsigned char g[bridge::GameStateHold::kSize] = {};
        game_ctor(g, 1, "frame");
        CHECK(owner_now() == static_cast<int>(GetCurrentThreadId()));
        CHECK(*fn<volatile unsigned char*>(wg::READERS_NEED_NO_LOCK) == 1);
        in_frame = true;
        std::this_thread::sleep_for(100ms);              // the call arrives here
        worker = std::thread([&] { read_registry(); job_done = true; });
        ended = within(job_done, 400ms);
        game_dtor(g);
    });
    std::thread session([&] {
        while (!in_frame) std::this_thread::yield();
        CHECK(owner_now() == -1);
        bridge::GameStateHold hold(game_ctor, game_dtor);
        if (held) hold.take("test");
        console_effect();
        hold.release();
        call_done = true;
    });
    frame.join(); worker.join(); session.join();
    CHECK(call_done);
    CHECK(owner_now() == 0);
    CHECK(*fn<volatile unsigned char*>(wg::READERS_NEED_NO_LOCK) == 0 || !held);
    *fn<volatile unsigned char*>(wg::READERS_NEED_NO_LOCK) = 0;   // the bare call restores the byte it found set
    return ended;
}

static std::uintptr_t img() { return g_img; }

// A letter stored, found busy, replaced, cleared, and a book line, on a stand-in character: +0x1A8 its core data.
static void text_store_part() {
    namespace dt = bridge::demo_text;
    namespace lt = bridge::loc_text_win;
    for (const lt::Pin& p : lt::kPins) CHECK(lt::pin_matches(p, fn<const std::uint8_t*>(p.rva)));
    // What the start-up of the C++ library would have set: its heap, and two function-local statics made already
    // (GetLocalizedText's empty string, the map's empty table).
    *fn<HANDLE*>(0x0555F110) = GetProcessHeap();
    for (std::uint32_t guard : {0x0555F148u, 0x05619310u}) *fn<int*>(guard) = INT_MIN;
    *fn<std::uint64_t*>(0x0555F160) = 0; *fn<std::uint64_t*>(0x0555F168) = 15;
    *fn<std::uint8_t*>(0x05619284) = 0; *fn<std::uint8_t*>(0x056192CC) = 0xFF;

    alignas(16) static unsigned char who[0x400] = {}, core[0x400] = {};
    void* c = core;
    std::memcpy(who + ws::LOCTEXT_CORE_ON_CHAR, &c, 8);
    auto map_of = [] { std::uint64_t m; std::memcpy(&m, core + ws::LOCTEXT_ALIVE_MAP_ON_CORE, 8); return m; };
    dt::Ops ops;
    ops.guard_ctor = game_ctor; ops.guard_dtor = game_dtor;
    ops.get = [](void* p, const char* k, std::uint64_t n) { return lt::get(img(), p, k, n); };
    ops.set = [](void* p, std::string* k, std::string* v) { lt::set(img(), p, k, v); };
    ops.remove = [](void* p, const char* k, std::uint64_t n) { lt::remove(img(), p, k, n); };

    bridge::script_tpl::Slots s;
    auto letter = [&](int slot, const char* t, const std::string& b, bool over) {
        s = {}; s.demo_slot = slot; s.demo_text_title = t; s.demo_text_body = b; s.demo_overwrite = over;
        const dt::Plan p = dt::plan(s);
        CHECK(p.ok);
        return dt::run(ops, who, p);
    };
    auto clear = [&](int slot) { s = {}; s.demo_slot = slot; s.demo_clear = true; return dt::run(ops, who, dt::plan(s)); };
    const std::string lng(590, 'w');
    CHECK(clear(0).read_back_match);                        // nothing stored, no map
    CHECK(map_of() == 0);
    dt::Result r = letter(0, "A letter", "Come to Cashel.", false);
    CHECK(std::strcmp(r.outcome, "stored") == 0); CHECK(r.read_back_match); CHECK(map_of() != 0);
    CHECK(std::strcmp(letter(0, "Another", "No.", false).outcome, "slot_busy") == 0);
    r = letter(0, "Another title, longer than the inline sixteen", lng, true);   // on the heap both sides share
    CHECK(r.read_back_match);
    for (int k = 1; k < 5; ++k) CHECK(letter(k, "T", lng, false).read_back_match);
    s = {}; s.demo_line = 95; s.demo_text_body = lng;
    CHECK(dt::run(ops, who, dt::plan(s)).read_back_match);
    CHECK(clear(2).read_back_match);
    const std::string* b3 = ops.get(who, "ck3demo_l3_body", 15);
    CHECK(b3 && *b3 == lng);                                // the others stand
    for (int k : {0, 1, 3, 4}) CHECK(clear(k).read_back_match);
    CHECK(map_of() != 0);
    s = {}; s.demo_line = 95; s.demo_clear = true;
    CHECK(dt::run(ops, who, dt::plan(s)).read_back_match);
    CHECK(map_of() == 0);                                   // the last text gone, the map with it
    who[0x19C] = 1;                                         // a dead character reads empty
    const std::string* d = ops.get(who, "ck3demo_l3_body", 15);
    CHECK(d && d->empty());
    CHECK(HeapValidate(GetProcessHeap(), 0, nullptr));
    CHECK(owner_now() == 0);
}

static bool bind_kernel32() {
    auto* nt = reinterpret_cast<IMAGE_NT_HEADERS64*>(g_img + reinterpret_cast<IMAGE_DOS_HEADER*>(g_img)->e_lfanew);
    auto* d = reinterpret_cast<IMAGE_IMPORT_DESCRIPTOR*>(
        g_img + nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT].VirtualAddress);
    int n = 0;
    for (; d->Name; ++d) {
        const char* dll = reinterpret_cast<const char*>(g_img + d->Name);
        if (_stricmp(dll, "KERNEL32.dll") != 0) continue;
        HMODULE k = GetModuleHandleA(dll);
        auto* from = reinterpret_cast<IMAGE_THUNK_DATA64*>(g_img + d->OriginalFirstThunk);
        auto* to = reinterpret_cast<IMAGE_THUNK_DATA64*>(g_img + d->FirstThunk);
        for (; from->u1.AddressOfData; ++from, ++to) {
            if (IMAGE_SNAP_BY_ORDINAL64(from->u1.Ordinal)) continue;
            const auto* by = reinterpret_cast<IMAGE_IMPORT_BY_NAME*>(g_img + from->u1.AddressOfData);
            DWORD old;
            if (!VirtualProtect(to, 8, PAGE_READWRITE, &old)) return false;
            to->u1.Function = reinterpret_cast<ULONGLONG>(GetProcAddress(k, by->Name));
            VirtualProtect(to, 8, old, &old);
            ++n;
        }
    }
    return n > 0;
}

static void game_part(const wchar_t* exe) {
    g_img = reinterpret_cast<std::uintptr_t>(LoadLibraryExW(exe, nullptr, DONT_RESOLVE_DLL_REFERENCES));
    CHECK(g_img == ck3_win::image::IMAGE_BASE);            // elsewhere its pointers would need relocating
    if (g_img != ck3_win::image::IMAGE_BASE) return;
    CHECK(bind_kernel32());
    alignas(16) static unsigned char app[0x400] = {};
    // The C++ library picks its lock kind by a pointer its start-up fills; the running game's was the SRWLOCK kind.
    *fn<std::uint64_t*>(0x0555DC48) = 1;
    fn<void (*)(void*, int)>(kMtxInit)(app + ws::GUARD_APP_MUTEX, kRecursiveTry);
    *fn<std::uintptr_t*>(wg::APPLICATION_PTR) = reinterpret_cast<std::uintptr_t>(app);
    CHECK(*reinterpret_cast<std::uint64_t*>(app + ws::GUARD_APP_MUTEX + 8) == g_img + 0x03ED7600);   // as in the cores
    CHECK(owner_now() == 0);

    // One guard, then one inside it: taken once, nested free, every swap put back.
    unsigned char* tls = tls0();
    auto* byte = fn<volatile unsigned char*>(wg::READERS_NEED_NO_LOCK);
    auto* count = reinterpret_cast<volatile std::uint32_t*>(app + ws::GUARD_APP_MUTEX_OWNER + 4);
    bridge::GameStateHold hold(game_ctor, game_dtor);
    hold.take("outer");
    CHECK(hold.held()); CHECK(tls[kTlsHolds] == 1); CHECK(*count == 1); CHECK(*byte == 0);
    CHECK(*reinterpret_cast<int*>(tls + kTlsKind) == 1);
    CHECK(owner_now() == static_cast<int>(GetCurrentThreadId()));
    CHECK(*fn<volatile std::uint64_t*>(wg::GAME_STATE_ACQUISITION_SRW) == 0);
    console_effect();                                      // its read nests on the recursive mutex, its guard on the flag
    CHECK(tls[kTlsHolds] == 1); CHECK(*count == 1);
    CHECK(hold.release());
    CHECK(tls[kTlsHolds] == 0); CHECK(*count == 0); CHECK(owner_now() == 0);
    CHECK(*reinterpret_cast<int*>(tls + kTlsKind) == 0);

    CHECK(!meet(false));   // the control: the job never got the mutex while the frame waited for it
    CHECK(meet(true));
    text_store_part();
}

int wmain(int argc, wchar_t** argv) {
    t_block[0] = 0;
    CHECK(bridge::srw_guard_owner(0, 0xFFFFFFFFu, 7) == 0);
    CHECK(bridge::srw_guard_owner(0, 7, 7) == 0);
    CHECK(bridge::srw_guard_owner(1, 0xFFFFFFFFu, 7) == -1);
    CHECK(bridge::srw_guard_owner(1, 9, 7) == -1);
    CHECK(bridge::srw_guard_owner(1, 7, 7) == 7);

    // The two readings on the real things: an SRWLOCK is 0 when free, the mutex's thread is where the game's is.
    SRWLOCK srw = SRWLOCK_INIT;
    std::recursive_mutex app;
    constexpr size_t at = ws::GUARD_APP_MUTEX_OWNER - ws::GUARD_APP_MUTEX;
    static_assert(sizeof app >= at + 8);
    auto owner = [&] {
        std::uint64_t s; std::uint32_t o;
        std::memcpy(&s, &srw, 8); std::memcpy(&o, reinterpret_cast<unsigned char*>(&app) + at, 4);
        return bridge::srw_guard_owner(s, o, static_cast<int>(GetCurrentThreadId()));
    };
    CHECK(owner() == 0);
    AcquireSRWLockExclusive(&srw);
    CHECK(owner() == -1);                                  // between the two locks: not known yet, so not free
    app.lock();
    CHECK(owner() == static_cast<int>(GetCurrentThreadId()));
    std::thread([&] { CHECK(owner() == -1); }).join();
    app.unlock();
    ReleaseSRWLockExclusive(&srw);
    CHECK(owner() == 0);

    if (argc > 1) game_part(argv[1]);
    if (!g_fail) std::printf("win_game_state_hold: all passed%s\n", argc > 1 ? " (with the game's own guard)" : "");
    return g_fail != 0;
}
