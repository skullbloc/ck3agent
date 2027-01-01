// test_partition_share.cpp: the sharing of a dead ruler's titles (partition_share.h) against what the game says of the
// same rulers. The cases are ck3agent/server/fixtures/partition_cases.json, which test_partition_model.py runs through
// the Python model too, so the two copies cannot drift apart. Usage: test_partition_share <partition_cases.json>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <set>
#include <sstream>
#include <string>

#include <rapidjson/document.h>

#include "partition_share.h"

namespace ps = bridge::partition_share;
using rapidjson::Value;

static int g_fail = 0;
static void row(const std::string& name, bool ok) {
    if (!ok) ++g_fail;
    std::printf("%s %s\n", ok ? "ok  " : "FAIL", name.c_str());
}

static std::vector<uint32_t> ids(const Value& v) {
    std::vector<uint32_t> out;
    for (const Value& x : v.GetArray()) out.push_back(x.GetUint());
    return out;
}

static ps::Case read_case(const Value& c) {
    ps::Case in;
    for (const Value& t : c["titles"].GetArray()) {
        ps::Title x;
        x.tier = t[1].GetInt();
        x.parent = t[2].IsNull() ? ps::NO_TITLE : t[2].GetUint();
        x.landless = t[3].GetInt() != 0;
        x.kept_out = t[4].GetInt() != 0;
        in.titles[t[0].GetUint()] = x;
    }
    for (const Value& h : c["heirs"].GetArray()) {
        ps::Heir x;
        x.id = h[0].GetUint();
        x.tier = h[1].GetInt();
        x.in_realm = h[2].GetInt() != 0;
        x.titles = ids(h[3]);
        x.counties = ids(h[4]);
        in.heirs.push_back(x);
    }
    in.held = ids(c["held"]);
    in.created = ids(c["created"]);
    in.capital = c["capital"].GetUint();
    in.realm_counties = ids(c["realm"]);
    in.minimum_share = c["minimum_share"].GetInt64();
    in.own = 2;
    in.other = 1;
    return in;
}

static ps::Person read_person(const Value& v) {
    ps::Person p;
    p.id = v["id"].GetUint();
    p.alive = v["alive"].GetInt() != 0;
    p.female = v["female"].GetInt() != 0;
    p.barred = v["barred"].GetInt() != 0;
    p.birth = v["birth"].GetInt();
    for (const Value& k : v["children"].GetArray()) p.children.push_back(read_person(k));
    return p;
}

int main(int argc, char** argv) {
    if (argc < 2) { std::printf("FAIL no case file given\n"); return 1; }
    std::ifstream f(argv[1]);
    std::stringstream text;
    text << f.rdbuf();
    rapidjson::Document d;
    d.Parse(text.str().c_str());
    if (d.HasParseError() || !d.IsObject()) { std::printf("FAIL the case file does not parse\n"); return 1; }

    // The cases the model does not reproduce, as test_partition_model.py MISSES gives them with the reasons.
    const std::set<int> misses = {42, 79};
    int i = 0;
    for (const Value& c : d["cases"].GetArray()) {
        const auto got = ps::share(read_case(c));
        bool all = true;
        for (const Value& w : c["want"].GetArray()) {
            const auto it = got.find(w[0].GetUint());
            all = all && it != got.end() && it->second == w[1].GetUint();
        }
        row("case " + std::to_string(i) + " " + c["source"].GetString(), all == (misses.count(i) == 0));
        i++;
    }
    row("the file holds cases", i > 50);

    ps::Case unread = read_case(d["cases"][0]);
    unread.own = 0;
    row("an unread score gives no answer", ps::share(unread).empty());
    unread.own = 2;
    unread.capital = ps::NO_TITLE;
    row("an unread capital gives no answer", ps::share(unread).empty());

    for (const Value& b : d["branches"].GetArray()) {
        std::vector<ps::Person> kids;
        for (const Value& k : b["children"].GetArray()) kids.push_back(read_person(k));
        row(b["name"].GetString(),
            ps::branch_heirs(kids, static_cast<uint8_t>(b["gender"].GetInt()), b["youngest_first"].GetInt() != 0,
                             b["chosen"].GetUint()) == ids(b["heirs"]));
    }
    for (const Value& c : d["creation"].GetArray()) {
        const ps::Creation r = ps::creation(c[0].GetInt(), c[1].GetInt(), c[2].GetInt());
        const char* name = r == ps::Creation::yes ? "yes" : r == ps::Creation::no ? "no" : "depends";
        row(std::string("creation ") + c[3].GetString(), std::strcmp(name, c[3].GetString()) == 0);
    }
    std::printf("%d failed\n", g_fail);
    return g_fail ? 1 : 0;
}
