// holding_districts.h over a memory of the test's own: where an order goes, and what a holding could be asked for.
#include "holding_districts.h"
#include <cstdio>
#include <map>
namespace dd = bridge::districts;
static int fails = 0;
#define CHECK(c, m) do { if (!(c)) { printf("FAIL %s (line %d)\n", m, __LINE__); fails++; } } while (0)

struct Mem {
    std::map<uint64_t, uint64_t> p; std::map<uint64_t, uint32_t> w; uint64_t next = 0x10000;
    uint64_t ptr(uint64_t a) const { auto i = p.find(a); return i == p.end() ? 0 : i->second; }
    uint32_t u32(uint64_t a) const { auto i = w.find(a); return i == w.end() ? 0 : i->second; }
    uint64_t obj() { return next += 0x10000; }
    uint64_t type() { const uint64_t t = obj(); w[t + dd::TYPE_TAG_AT] = dd::TYPE_TAG; return t; }
    void row(uint64_t db, uint32_t id, uint64_t o, uint64_t id_at) {
        if (!p.count(db + dd::DB_ROWS)) p[db + dd::DB_ROWS] = obj();
        const uint32_t at = id & 0xFFFFFF;
        if (w[db + dd::DB_COUNT] <= at) w[db + dd::DB_COUNT] = at + 1;
        p[p[db + dd::DB_ROWS] + at * 16ull + 8] = o; w[o + id_at] = id;
    }
};

struct World : Mem {
    uint64_t ddb = obj(), bdb = obj(), h = obj(), places = obj(), none = obj();   // none: a type without the tag
    uint32_t bid = 1, did = 1;
    World() { p[h + dd::H_PLACES] = places; for (int t = 0; t < 2; t++) p[h + dd::H_TRACK + t * dd::TRACK_STRIDE] = none;
              for (uint32_t k = 1; k < dd::KINDS; k++) w[h + dd::SPECIAL_AT[k]] = 0xFFFFFFFF; }
    uint64_t building(uint64_t prev = 0, uint32_t kind = 0) {
        const uint64_t b = type(); p[b + dd::BT_PREV] = prev ? prev : none; p[b + dd::BT_NEXT] = none; p[b + dd::BT_PRIMARY_OF] = none;
        w[b + dd::BT_KIND] = kind; if (prev) p[prev + dd::BT_NEXT] = b; return b; }
    uint64_t dtype(std::vector<uint64_t> allowed, uint32_t kind = 0) {
        const uint64_t t = type(), prim = building(0, kind), a = obj();
        p[t + dd::DT_PRIMARY] = prim; p[prim + dd::BT_PRIMARY_OF] = t; w[t + dd::DT_KIND] = kind; p[t + dd::DT_ALLOWED] = a;
        w[t + dd::DT_ALLOWED_COUNT] = uint32_t(allowed.size());
        for (size_t i = 0; i < allowed.size(); i++) p[a + i * 8] = allowed[i];
        return t; }
    uint32_t stand(uint64_t t, std::vector<uint64_t> bs, uint32_t gen = 0) {
        const uint64_t o = obj(), a = obj(); const uint32_t id = did++ | gen << 24;
        w[o + dd::D_TAG_AT] = dd::DISTRICT_TAG; p[o + dd::D_TYPE] = t; p[o + dd::D_BUILDINGS] = a; w[o + dd::D_BUILDING_COUNT] = uint32_t(bs.size());
        for (size_t i = 0; i < bs.size(); i++) {
            const uint32_t b = bs[i] ? bid++ : 0xFFFFFFFF; w[a + i * 4] = b;
            if (bs[i]) { const uint64_t s = obj(); p[s + dd::B_TYPE] = bs[i]; row(bdb, b, s, dd::B_ID); } }
        row(ddb, id, o, dd::D_ID); return id; }
    void put(std::vector<uint32_t> ids) { w[h + dd::H_PLACE_COUNT] = uint32_t(ids.size()); for (size_t i = 0; i < ids.size(); i++) w[places + i * 4] = ids[i]; }
    std::vector<dd::District> all() { return dd::of_holding(*this, ddb, bdb, h); }
    void busy(uint32_t track, uint64_t b, int place, int inner) { const uint64_t a = h + dd::H_TRACK + track * dd::TRACK_STRIDE;
        p[a] = b; w[a + dd::C_PLACE] = uint32_t(place); w[a + dd::C_INNER] = uint32_t(inner); }
    dd::Target to(uint64_t b, int place = -1, bool replace = false) {
        return dd::target(*this, all(), dd::construction(*this, h, dd::track_of(u32(b + dd::BT_KIND))), b, place, replace); }
};

int main() {
    World m;
    const uint64_t mill1 = m.building(), mill2 = m.building(mill1), inn1 = m.building(), far1 = m.building();
    const uint64_t farm = m.dtype({mill1, inn1}), guild = m.dtype({far1}), castle = m.dtype({}, dd::KIND_HOLDING);
    const uint64_t farm0 = m.ptr(farm + dd::DT_PRIMARY), guild0 = m.ptr(guild + dd::DT_PRIMARY), castle0 = m.ptr(castle + dd::DT_PRIMARY);
    const uint64_t castle2 = m.building(castle0, dd::KIND_HOLDING);
    m.put({m.stand(farm, {farm0, mill1, 0}, 3), 0xFFFFFFFF, 0xFFFFFFFF});
    m.w[m.h + dd::SPECIAL_AT[dd::KIND_HOLDING]] = m.stand(castle, {castle0});

    auto a = m.all();
    CHECK(a.size() == 4 && a[0].type == farm && a[0].buildings.size() == 3 && a[0].buildings[2] == 0 && !a[1].obj, "the places are read");
    CHECK(a[3].kind == dd::KIND_HOLDING && a[3].place == -1 && a[3].type == castle, "the district of the kind holding is read");
    CHECK(!dd::construction(m, m.h, 0).building && !dd::construction(m, m.h, 1).building, "the null type is no construction");
    CHECK(dd::level_of(m, mill1) == 1 && dd::level_of(m, mill2) == 2, "levels are counted by the chain");

    auto t = m.to(mill2);
    CHECK(t.where == dd::Where::Ok && t.place == 0 && t.inner == 1 && t.district_type == farm && !t.founds, "an upgrade goes where the level before stands");
    t = m.to(inn1);
    CHECK(t.where == dd::Where::Ok && t.place == 0 && t.inner == 2, "a new building goes into the free place of a district that takes it");
    CHECK(m.to(far1).where == dd::Where::NoDistrictForIt, "no district here takes it");
    CHECK(m.to(inn1, 1).where == dd::Where::NoDistrictForIt, "an empty district place takes no building");
    t = m.to(castle2);
    CHECK(t.where == dd::Where::Ok && t.place == -1 && t.inner == 0 && t.district_type == castle, "the holding's own building");
    t = m.to(guild0);
    CHECK(t.where == dd::Where::Ok && t.founds && t.place == 1 && t.inner == 0 && t.district_type == guild && !t.replaces, "a district goes to the first empty place");
    CHECK(m.to(guild0, 0).where == dd::Where::PlaceTaken, "a standing district is never replaced unasked");
    t = m.to(guild0, 0, true);
    CHECK(t.where == dd::Where::Ok && t.place == 0 && t.replaces == farm, "asked for, the reply can name what goes");
    CHECK(m.to(guild0, -1, true).place == 1, "`replace` without a place still takes an empty one");
    CHECK(m.to(guild0, 9).where == dd::Where::NoSuchPlace, "no such place");
    m.busy(0, guild0, 1, 0);
    CHECK(m.to(farm0).place == 2, "a place being built on is not empty");
    CHECK(m.to(mill2).place == 0 && m.to(castle2).where == dd::Where::Ok, "the holding's own construction is another");
    m.busy(0, inn1, 0, 2);
    CHECK(m.to(inn1).where == dd::Where::NoFreeInner, "the inner place being built on is not free");
    m.busy(0, m.none, 0, 0);

    auto c = dd::candidates(m, m.all(), {farm, guild, castle});
    auto has = [&](uint64_t b) { for (uint64_t x : c) if (x == b) return true; return false; };
    CHECK(has(mill2) && has(inn1) && has(castle2) && has(farm0) && has(guild0), "every order the holding could be given is a candidate");
    CHECK(!has(far1) && !has(mill1) && !has(castle0) && !has(m.none), "and nothing it could not");

    // the table holds another district under the place of an id of an older generation
    m.w[m.places] = (m.w[m.places] & 0xFFFFFF) | 2u << 24;
    CHECK(!m.all()[0].obj, "a stale id names no district");
    m.w[m.h + dd::H_PLACE_COUNT] = 100000;
    CHECK(m.all().size() == 1, "a count out of bounds reads no places");
    if (!fails) printf("holding_districts: ok\n");
    return fails ? 1 : 0;
}
