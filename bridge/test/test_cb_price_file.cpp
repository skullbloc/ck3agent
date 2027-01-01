// test_cb_price_file.cpp [<install>/game] — the price blocks read from the game's files (cb_price_file.h).
// With no folder named: the reader alone, on a text of its own. With one: every row of this build's table is read from it.
#include "cb_price_file.h"

#include <cstdio>
#include <fstream>
#include <iterator>

using namespace bridge::script_tpl;

static int fails = 0;
#define CHECK(x, what) do { if (!(x)) { ++fails; std::printf("FAIL %s\n", what); } } while (0)

int main(int argc, char** argv) {
    const std::string text =
        "\xEF\xBB\xBF# a_cb = { cost = { prestige = 1 } }\r\n"
        "other_a_cb = { cost = { prestige = 9 } }\n"
        "a_cb = {\r\n\tmore = { cost = { prestige = 8 } }\n\tcost = {\t# what it asks\n\t\tprestige = {\n\t\t\tvalue = 5 # five\n\t\t\tadd = x\n\t\t}\n"
        "\t\tpiety = some_value\n\t}\n}\nb_cb = { cost = { piety = { value = 2 } } }\n";
    const std::string a = "{ value = 5 add = x }\nsome_value", b = "\n{ value = 2 }";
    char ha[65], hb[65];
    bridge::os::sha256_hex(a.data(), a.size(), ha);
    bridge::os::sha256_hex(b.data(), b.size(), hb);
    CbPriceText p = price_from_file(text, {"a_cb", "f", ha, false});
    CHECK(p.known && p.prestige == "{ value = 5 add = x }" && p.piety == "some_value", "both values, comments out and folded");
    p = price_from_file(text, {"b_cb", "f", hb, false});
    CHECK(p.known && p.prestige.empty() && p.piety == "{ value = 2 }", "one value alone");
    p = price_from_file(text, {"a_cb", "f", hb, false});
    CHECK(!p.known && p.prestige.empty() && p.piety.empty(), "another text than the row's is no price, and none of it is given out");
    CHECK(!price_from_file("", {"a_cb", "f", ha, false}).known, "a file not read is no price");
    CHECK(!price_from_file("a_cb = { cost = { prestige = {", {"a_cb", "f", ha, false}).known, "nor a block that does not close");
    std::string changed = text;
    changed.replace(changed.find("value = 5"), 9, "value = 6");
    CHECK(!price_from_file(changed, {"a_cb", "f", ha, false}).known, "one number changed is no price");
    int read = 0;
    if (argc > 1) {
        auto one = [&](const CbPrice& row) {
            std::ifstream f(std::string(argv[1]) + "/" + kCbFolder + row.file, std::ios::binary);
            const std::string t((std::istreambuf_iterator<char>(f)), std::istreambuf_iterator<char>());
            CHECK(price_from_file(t, row).known, row.cb);
            ++read;
        };
        for (const CbPrice& r : kCbPrices) one(r);
        for (const CbPrice& r : kPlayedCbPrices) one(r);
    }
    std::printf("%d rows read from the game's files, %d failures\n", read, fails);
    return fails ? 1 : 0;
}
