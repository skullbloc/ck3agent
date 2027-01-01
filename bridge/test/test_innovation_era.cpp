// The era of an innovation is the place of its era pointer among the culture's eras (innovation_era.h).
#include "innovation_era.h"

#include <cstdio>
#include <vector>

static int fails = 0;
#define CHECK(c) do { if (!(c)) { std::printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); fails++; } } while (0)

int main() {
    using namespace bridge::innovation_era;
    const std::vector<uintptr_t> eras = {0x1000, 0x1100, 0x1200, 0x1300};   // tribal, early, high, late medieval
    CHECK(index_of(0x1000, eras) == 0);
    CHECK(index_of(0x1300, eras) == 3);
    CHECK(index_of(0x1400, eras) == NOT_READ);   // an era the culture has no entry for: not told, not "regional"
    CHECK(index_of(0, eras) == NOT_READ);
    CHECK(index_of(0, std::vector<uintptr_t>{0}) == NOT_READ);   // an unread era type is no match for an unread pointer
    CHECK(index_of(0x1000, std::vector<uintptr_t>{}) == NOT_READ);
    CHECK(reached(0, 1));
    CHECK(reached(1, 1));
    CHECK(!reached(2, 1));
    CHECK(!reached(NOT_READ, 1));
    CHECK(!reached(0, NOT_READ));
    std::printf(fails ? "FAILED %d\n" : "ok\n", fails);
    return fails ? 1 : 0;
}
