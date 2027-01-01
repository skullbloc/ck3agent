// test_faction_power.cpp — a faction's power threshold is told only when it read (faction_power.h).
#include <cstdio>
#include "faction_power.h"

int main() {
    using bridge::faction_power::threshold_readable;
    struct Row { const char* what; long long raw; bool faulted, told; };
    const Row rows[] = {
        {"a peasant faction: 0", 0, false, true},
        {"the base: 80", 8000000, false, true},
        {"Hard Rule: 100", 10000000, false, true},
        {"lowered by others: 65", 6500000, false, true},
        {"a faulted read answers 0", 0, true, false},
        {"a faulted read whatever it holds", 8000000, true, false},
        {"negative", -100000, false, false},
        {"a pointer", 0x7f1234567890LL, false, false},
    };
    int bad = 0;
    for (const Row& r : rows)
        if (threshold_readable(r.raw, r.faulted) != r.told) { std::printf("FAIL %s\n", r.what); ++bad; }
    std::printf("%s: %d bad\n", bad ? "FAILED" : "ok", bad);
    return bad ? 1 : 0;
}
