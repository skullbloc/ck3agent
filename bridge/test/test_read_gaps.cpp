// test_read_gaps.cpp — what a read could not see or cut is named in its reply (bridge/include/read_gaps.h), engine-free.
#include <cstdint>
#include <cstdio>
#include <string>
#include "read_gaps.h"

namespace rg = bridge::read_gaps;

static int g_fail = 0;
static void check(const char* name, bool ok, const std::string& got = {}) {
    if (!ok) ++g_fail;
    std::printf("%s %s%s%s\n", ok ? "ok  " : "FAIL", name, ok ? "" : "  got: ", ok ? "" : got.c_str());
}

int main() {
    std::string out;
    { rg::Scope s(&out); out = R"({"claims":[]})"; }
    check("nothing named: the reply is as it was", out == R"({"claims":[]})", out);

    { rg::Scope s(&out); rg::unread("the claims"); out = R"({"claims":[]})"; }
    check("a list that did not read is named",
          out == R"({"claims":[],"incomplete":true,"unread":["the claims"]})", out);

    { rg::Scope s(&out); rg::cut("the claims", 50, 73); rg::cut("the wars", 50); out = "{}"; }
    check("a cut says how far, and of how many when that is known",
          out == R"({"incomplete":true,"cut":["the claims: the first 50 of 73","the wars: the first 50"]})", out);

    { rg::Scope s(&out); for (int i = 0; i < 9; i++) rg::unread("the claims"); out = "{}"; }
    check("one name once", out == R"({"incomplete":true,"unread":["the claims"]})", out);

    // counts: the limits themselves are whole, one past them is not a reading
    {
        rg::Scope s(&out);
        bool ok = rg::count(0, 100, "a") == 0 && rg::count(100, 100, "a") == 100 && !rg::t_gaps.any();
        check("0 and the limit are read", ok);
        ok = rg::count(101, 100, "b") == 0 && rg::t_gaps.unread.size() == 1;
        check("past the limit is unread, not 0 in silence", ok);
        ok = rg::count(-1, 100, "c") == 0 && rg::t_gaps.unread.size() == 2;
        check("below 0 is unread", ok);
        ok = rg::count(uint32_t{0xFFFFFFFF}, 100, "d") == 0 && rg::t_gaps.unread.size() == 3;
        check("an unsigned -1 is unread", ok);
        out = "{}";
    }
    {
        rg::Scope s(&out);
        bool ok = rg::list(false, 0, 100, "a") == 0 && !rg::t_gaps.any();
        check("no storage beside a count of 0 is the game's own empty list", ok);
        ok = rg::list(false, 3, 100, "a") == 0 && rg::t_gaps.any();
        check("a count without readable storage is unread", ok);
        out = "{}";
    }
    // pointers
    {
        rg::Scope s(&out);
        bool ok = !rg::seen(0, false) && !rg::seen(~uintptr_t{0}, false) && !rg::t_gaps.any();
        check("null and all ones are the game's own nothing", ok);
        { rg::Part p("the council"); ok = !rg::seen(0x1000, false); }
        check("a pointer out of reach is named by the part being read",
              ok && rg::t_gaps.unread.size() == 1 && rg::t_gaps.unread[0] == "the council");
        out = "{}";
    }
    // nested reads keep their own
    std::string inner;
    {
        rg::Scope a(&out);
        rg::unread("the realm");
        { rg::Scope b(&inner); rg::unread("the council"); inner = "{}"; }
        out = "{}";
    }
    check("a nested reply names its own", inner == R"({"incomplete":true,"unread":["the council"]})", inner);
    check("and the outer reply only its own", out == R"({"incomplete":true,"unread":["the realm"]})", out);

    // nothing of one read is left for the next, a scope without a reply included
    { rg::Scope s(nullptr); rg::unread("a write's own read"); }
    { rg::Scope s(&out); out = "{}"; }
    check("nothing is left for the next read", out == "{}", out);

    { rg::Scope s(&out); rg::unread("x"); out = "[1]"; }
    check("a reply that is no object is left alone", out == "[1]", out);
    { rg::Scope s(&out); rg::unread("x"); out = R"({"incomplete":true})"; }
    check("a reply that says so already gains nothing", out == R"({"incomplete":true})", out);

    std::printf("%d failed\n", g_fail);
    return g_fail ? 1 : 0;
}
