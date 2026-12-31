// test_played_places.cpp -- the places of the script answered for a held ruler as for a player (played_places.h): the text, the
// scan of a process's own memory, the judgement, the answer. No game. With the game's folder as argument its file is read too.
#include "asked_as_played.h"
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <memory>
#include <sstream>
#include <thread>
using namespace bridge::played;
static int bad = 0;
#define CHECK(c) do { if (!(c)) { ++bad; std::printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); } } while (0)

// A trigger object as the game lays it out (ck3_offsets.h trigger_struct).
struct Trigger { uintptr_t vtable; uint64_t token; const char* file; uint64_t len; int32_t line; int32_t pad; const char* label; };
static_assert(offsetof(Trigger, file) == kTriggerFile && offsetof(Trigger, len) == kTriggerFileLen && offsetof(Trigger, line) == kTriggerLine, "layout");
static const uintptr_t kVt = 0x5ca1ab1e00001000ull;                   // no address of this process
static std::unique_ptr<Trigger> at(const std::string& file, int line, uintptr_t vt = kVt) {
    return std::unique_ptr<Trigger>(new Trigger{vt, 0, file.c_str(), file.size(), line, 0, ""});
}
static Found look(std::vector<Hit>* hits, ScanStats* st) {
    hits->clear();
    CHECK(scan_is_ai(kVt, hits, st));
    return judge(*hits);
}
static std::string file_with(int faithful, int go_on, const char* extra = "") {
    std::string t = "\xEF\xBB\xBFseduce = {\r\n";
    for (int n = 2; n <= 1100; ++n) {
        std::string l = "\tfiller = yes";
        if (n == 43) l = "\t\tis_ai = no\t#a player";
        if (n == 99 || n == 104) l = "limit = { is_ai = yes }";
        if (n == 117) l = "is_ai = no";
        if (n == faithful - 1) l = "\t\tif = { # Hard block";
        if (n == faithful) l = "\t\t\tlimit = { scope:owner = { is_ai = yes }}";
        if (n == faithful + 1) l = "\t\t\tadd = -1000";
        if (n == go_on - 1) l = "limit = {";
        if (n == go_on) l = "is_ai = no";
        if (n == go_on + 1) l = "use_seduce_secrecy_trigger = {";
        if (n == 300) l = extra;
        t += l + "\r\n";
    }
    return t;
}
static std::string spy_file(int shown, const char* extra = "") {
    std::string t;
    for (int n = 1; n <= 700; ++n) {
        std::string l = "x = y";
        if (n == shown - 1 || n == 602) l = "\t\t\t\tlimit = {";
        if (n == shown || n == 603) l = "\t\t\t\t\tis_ai = yes";
        if (n == shown + 1 || n == 604) l = "\t\t\t\t}";
        if (n == 300) l = extra;
        t += l + "\r\n";
    }
    return t;
}
static int tid() { return 7; }
static uint8_t slot(const void* self, uint32_t id, uint16_t type = kScopeCharacter) {
    return counted_answer(type, id, &tid, [] { return uint8_t{1}; }, self);
}

int main(int argc, char** argv) {
    // the text
    CHECK(text_differs(file_with(486, 1063)) == nullptr);
    CHECK(!std::strcmp(text_differs(file_with(487, 1063)), "text_not_at_the_line"));                 // moved by a line
    CHECK(!std::strcmp(text_differs(file_with(486, 1064)), "text_not_at_the_line"));
    CHECK(!std::strcmp(text_differs(file_with(486, 1063, "is_ai = yes")), "is_ai_asked_elsewhere_too"));
    CHECK(text_differs(file_with(486, 1063, "# is_ai = yes")) == nullptr);                           // a comment asks nothing
    CHECK(text_differs("") != nullptr);
    {
        std::string t = file_with(486, 1063);
        t.replace(t.find("add = -1000"), 11, "add = -10  ");
        CHECK(!std::strcmp(text_differs(t), "text_around_the_line_differs"));
    }
    CHECK(text_differs(spy_file(587), kSpyPlaces) == nullptr && text_differs(spy_file(587)) != nullptr);
    CHECK(!std::strcmp(text_differs(spy_file(588), kSpyPlaces), "text_not_at_the_line"));
    CHECK(!std::strcmp(text_differs(spy_file(587, "is_ai = no"), kSpyPlaces), "is_ai_asked_elsewhere_too"));
    for (int g = 0; argc > 1 && g < kGroupCount; ++g) {
        std::ifstream f(std::string(argv[1]) + "/" + kGroups[g].file, std::ios::binary);
        std::stringstream all;
        all << f.rdbuf();
        const char* why = f ? text_differs(all.str(), g) : "unread";
        std::printf("the game's file %s: %s\n", kGroups[g].file, why ? why : "as expected");
        CHECK(!why);
    }

    // the scan and the judgement, on objects of this process
    const std::string file = std::string("game/") + kPlacesFile, other = "common/schemes/scheme_types/murder_scheme.txt";
    std::vector<Hit> hits;
    ScanStats st;
    CHECK(!std::strcmp(look(&hits, &st).why, "no_object_of_the_file"));
    auto faithful = at(file, 486), go_on = at(file, 1063), allow = at(file, 43), foreign = at(other, 486), not_is_ai = at(file, 486, kVt + 8);
    Found f = look(&hits, &st);
    CHECK(!f.why && hits.size() == 3 && f.obj[kFaithful] == reinterpret_cast<uintptr_t>(faithful.get()) &&
          f.obj[kGoOnOrStop] == reinterpret_cast<uintptr_t>(go_on.get()));
    { auto twin = at(file, 1063); CHECK(!std::strcmp(look(&hits, &st).why, "two_objects_for_one_place")); twin->vtable = 0; }
    { auto odd = at(file, 700); CHECK(!std::strcmp(look(&hits, &st).why, "object_at_an_unknown_line")); odd->vtable = 0; }
    { go_on->line = 0; CHECK(look(&hits, &st).why != nullptr); go_on->line = 99; CHECK(!std::strcmp(look(&hits, &st).why, "no_object_at_the_line")); go_on->line = 1063; }
    std::printf("scanned %llu KB in %d regions\n", static_cast<unsigned long long>(st.bytes >> 10), st.regions);

    // the answer
    const uint32_t me = 0x01003039, rival = 0x02004040;
    CHECK(slot(faithful.get(), me) == 1);                              // nothing found yet: the engine's
    f = look(&hits, &st);
    publish_places(f);
    CHECK(places_published() && slot(faithful.get(), me) == 1);        // found, and nobody held
    set_held({rival + 1, me});
    CHECK(slot(faithful.get(), me) == 0 && slot(go_on.get(), me) == 0);
    CHECK(slot(allow.get(), me) == 1 && slot(foreign.get(), me) == 1 && slot(nullptr, me) == 1);  // everywhere else an AI's
    CHECK(slot(faithful.get(), rival) == 1 && slot(faithful.get(), me & 0xFFFFFF) == 1);          // and everyone else
    CHECK(slot(faithful.get(), me, 5) == 1);                           // a title with his number
    uint8_t there = 9;
    std::thread([&] { there = slot(go_on.get(), me); }).join();
    CHECK(there == 0);                                                 // on any thread
    { PlayedScope s(me); BridgeCall c(Where::Act); CHECK(slot(faithful.get(), me) == 0); }
    ThreadRow& r = thread_row(&tid);
    CHECK(r.no[static_cast<int>(Where::Place)] == 2 && r.no[static_cast<int>(Where::Act)] == 1 && r.no[0] == 0);
    CHECK(place_table().ours[kFaithful] == 1 && place_table().ours[kGoOnOrStop] == 2 && place_table().asked[kFaithful] == 5);
    faithful->line = 12;                                               // the script was read anew and the address is another's
    CHECK(slot(faithful.get(), me) == 1 && place_table().moved == 1);
    faithful->line = 486;
    set_held({});
    CHECK(slot(faithful.get(), me) == 1);
    set_held({1, 2, 3, 4, 5, 6, 7, 8, me});
    CHECK(!place_holds(me) && place_holds(8));                         // no room: not held, so seduce is refused him
    set_held({me});
    Found none; none.why = "x"; none.obj[0] = f.obj[0];
    publish_places(none);
    CHECK(!places_published() && slot(faithful.get(), me) == 1);

    // the search of a court for secrets: its own file, found and published by itself
    {
        const std::string tasks = std::string("game/") + kSpyFile;
        auto shown = at(tasks, 587), target = at(tasks, 603);
        look(&hits, &st);
        Found g = judge(hits, kSpyPlaces);
        CHECK(!g.why && g.obj[kSpyShown] == reinterpret_cast<uintptr_t>(shown.get()) && g.obj[kSpyTarget] == reinterpret_cast<uintptr_t>(target.get()));
        CHECK(!g.obj[kFaithful] && !judge(hits).why);
        CHECK(slot(shown.get(), me) == 1);
        publish_places(g, kSpyPlaces);
        CHECK(places_published(kSpyPlaces) && !places_published());
        CHECK(slot(shown.get(), me) == 0 && slot(target.get(), me) == 0 && slot(target.get(), rival) == 1);
        CHECK(slot(faithful.get(), me) == 1);                          // seduce is not opened by it
        publish_places(none, kSpyPlaces);
        CHECK(slot(shown.get(), me) == 1);
        shown->vtable = target->vtable = 0;
        look(&hits, &st);
        CHECK(!std::strcmp(judge(hits, kSpyPlaces).why, "no_object_of_the_file") && !judge(hits).why);
    }

    // a character by id: the first trigger asked is the script's own
    {
        PickScope p(rival);
        CHECK(pick_answer(allow.get(), kScopeCharacter, me) == 0 && pick_answer(allow.get(), kScopeCharacter, rival) == 1);
        CHECK(pick_answer(allow.get(), 5, rival) == 0);
        CHECK(pick_answer(go_on.get(), kScopeCharacter, rival) == -1);  // any other trigger is no business of its
        CHECK(p.now().yes == 1 && p.now().asked == 3);
        uint32_t seen = 1;
        std::thread([&] { seen = pick_state().id; }).join();
        CHECK(seen == 0);
    }
    CHECK(pick_answer(allow.get(), kScopeCharacter, rival) == -1);
    pick_state().id = 3;                                               // a jump left it armed
    CHECK(sweep_stale() && pick_state().id == 0);

    std::printf(bad ? "test_played_places: %d FAILED\n" : "test_played_places: ok\n", bad);
    return bad ? 1 : 0;
}
