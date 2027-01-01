// test/test_council_holder.cpp — one holder read for a council seat.
//
// THE HAZARD: +0x30 of a seat is whom the ruler appointed last (the save's last_appointed_councillor), +0x38 who sits
// there (its `owner`). Reading +0x30, alone or first, calls a filled seat vacant where nobody was appointed by hand,
// and shows an empty seat filled by the councillor who left it.
// Two halves:
//   decision: council_holder::resolve on the cases;
//   wiring:   the three readers call it, and none reads +0x30 (comment-stripped sources).
// Usage: test_council_holder <bridge-source-dir>

#include "council_holder.h"

#include <cstdio>
#include <fstream>
#include <sstream>
#include <string>

static int g_fails = 0, g_checks = 0;
static void check(bool ok, const char* what) {
    g_checks++;
    if (!ok) g_fails++;
    printf("  %-4s %s\n", ok ? "ok" : "FAIL", what);
}

static std::string strip_comments(const std::string& src) {
    std::string out;
    for (size_t i = 0; i < src.size();) {
        if (src.compare(i, 2, "//") == 0) { while (i < src.size() && src[i] != '\n') i++; continue; }
        if (src.compare(i, 2, "/*") == 0) {
            size_t e = src.find("*/", i + 2);
            i = (e == std::string::npos) ? src.size() : e + 2;
            continue;
        }
        if (src[i] == '"') {
            out += src[i++];
            while (i < src.size() && src[i] != '"') { if (src[i] == '\\') out += src[i++]; out += src[i++]; }
            if (i < src.size()) out += src[i++];
            continue;
        }
        out += src[i++];
    }
    return out;
}

static std::string read_file(const std::string& path) {
    std::ifstream f(path);
    std::stringstream ss;
    ss << f.rdbuf();
    return ss.str();
}

static size_t count(const std::string& hay, const std::string& needle) {
    size_t n = 0;
    for (size_t p = hay.find(needle); p != std::string::npos; p = hay.find(needle, p + 1)) n++;
    return n;
}

static std::string body_of(const std::string& src, const std::string& head) {
    size_t a = src.find(head);
    if (a == std::string::npos) return "";
    size_t b = src.find("\nbool do_", a + head.size());
    return src.substr(a, b == std::string::npos ? std::string::npos : b - a);
}

int main(int argc, char** argv) {
    using namespace council_holder;
    printf("test_council_holder\n\ndecision\n");
    check(resolve(36303u) == 36303u, "an owner: he sits there");
    check(resolve(0x01000000u | 36303u) == 36303u, "the high byte is masked off");
    check(resolve(0xFFFFFFFFu) == 0xFFFFFFu && resolve(0xFFFFFFu) == 0xFFFFFFu, "none: vacant (0xFFFFFF)");
    check(resolve(0u) == 0xFFFFFFu && !is_id(resolve(0u)), "zero: vacant, never id 0");

    printf("\nwiring\n");
    const std::string dir = argc > 1 ? argv[1] : ".";
    const std::string q = strip_comments(read_file(dir + "/src/query_handlers.cpp"));
    const std::string a = strip_comments(read_file(dir + "/src/action_handlers.cpp"));
    const std::string t = strip_comments(read_file(dir + "/src/council_task_hook.cpp"));
    check(!q.empty() && !a.empty() && !t.empty(), "the three product sources were read");
    check(count(t, "council_holder::resolve(") == 1, "query_council_tasks resolves the holder with council_holder::resolve");
    for (const std::string* src : {&q, &a, &t})
        check(src->find("COUNCIL_POS_HOLDER") == std::string::npos && src->find("LAST_APPOINTED") == std::string::npos,
              "no reader asks whom the ruler appointed last");
    const std::string ap = body_of(a, "bool do_appoint_councillor(");
    check(!ap.empty(), "do_appoint_councillor found");
    check(count(q, "council_holder::resolve(") >= 1, "query_council resolves the holder with council_holder::resolve");
    check(count(ap, "council_holder::resolve(") == 1, "appoint_councillor resolves it with the same function");
    check(ap.find("COUNCIL_POS_COUNCILLOR_ID") != std::string::npos,
          "appoint reads the seated councillor field (+0x38)");
    check(ap.find("seat_holder()") != std::string::npos && count(ap, "seat_holder()") >= 2,
          "the readback after the swap uses the same read");
    printf("\n%d checks, %d failures\n", g_checks, g_fails);
    return g_fails ? 1 : 0;
}
