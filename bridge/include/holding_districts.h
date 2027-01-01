#pragma once
// The holdings of CK3 1.21.2: a holding has places for DISTRICTS, a district has places for BUILDINGS, and two
// constructions can run beside each other (one of the kind `holding`, one of every other). A district is founded by
// ordering its type's primary building; an upgrade goes where the level before it stands.
//
// Pure: every read goes through R, which answers 0 for what it cannot read:
//   uint64_t R::ptr(uint64_t a), uint32_t R::u32(uint64_t a)
// so test_holding_districts.cpp drives the walks over a memory of its own. The layout is
// re/findings/re_districts_1_21_2.md; the numbers live here and not in the pinned build's header, which has no districts.
#include <cstddef>
#include <cstdint>
#include <vector>

namespace bridge::districts {

// ── the layout ──
constexpr uint64_t DB_ROWS = 0x20, DB_COUNT = 0x2c;     // rows of 16 bytes, the object at +8
constexpr uint32_t TYPE_TAG = 0x4744624f;               // at TYPE_TAG_AT of a real type; the null type has none
constexpr uint32_t DISTRICT_TAG = 0x44737472;           // at district + 0xc
// in the holding (province + province::BUILDING_SLOT_DATA)
constexpr uint64_t H_HOLDING_TYPE = 0x08, H_PLACES = 0x18, H_PLACE_COUNT = 0x24, H_TRACK = 0x70, TRACK_STRIDE = 0x80;
// one construction, from its start
constexpr uint64_t C_BUILDING = 0x00, C_PLACE = 0x08, C_INNER = 0x0c, C_START = 0x10, C_LEFT = 0x18, C_BY = 0x70,
                   C_FACTOR = 0x78;
#ifdef _WIN32
// Places read in a running game of the Windows build: 9861 districts, each found again in its holding at the place of its kind.
constexpr uint64_t DISTRICT_DB = 0x6a952a8, BUILDING_DB = 0x6a952a0, DISTRICT_TYPE_DB = 0x6a946e0;
constexpr uint64_t TYPE_TAG_AT = 0x38;
constexpr uint64_t D_ID = 0x08, D_TAG_AT = 0x0c, D_TYPE = 0x28, D_BUILDINGS = 0x38, D_BUILDING_COUNT = 0x44;
constexpr uint64_t B_ID = 0x08, B_TYPE = 0x4c0;
constexpr uint64_t DT_PRIMARY = 0x88, DT_ALLOWED = 0xa8, DT_ALLOWED_COUNT = 0xb4, DT_KIND = 0x10c;
constexpr uint64_t BT_PREV = 0x2618, BT_NEXT = 0x2620, BT_PRIMARY_OF = 0x2628, BT_KIND = 0x2740;
// The price as the order's Execute takes it (0x2e8a2b0). Its basis is in line there: that of the building's primary kind
// (BT_PRIMARY_OF) in the table of effects, FN_COST_BASIS_IN(FN_COST_BASIS_TABLE(), kind).
constexpr uint64_t FN_COST_BASIS_TABLE = 0x9ab2c0, FN_COST_BASIS_IN = 0x378b030, FN_COST_WAY = 0x31bc2b0, FN_COST = 0x318afa0;
#else
constexpr uint64_t DISTRICT_DB = 0xb8b2fc0;             // slot of the table of districts (id -> object)
constexpr uint64_t BUILDING_DB = 0xb8b8948;             // the same for the buildings that stand
constexpr uint64_t DISTRICT_TYPE_DB = 0xb8c2638;        // slot of the database of district types (game_db, as every typed one)
constexpr uint64_t TYPE_TAG_AT = 0x30;
// the price as the order takes it: basis(building), way(province, district type, building), price(out[10], payer, province, basis, district type, building, way, 0, 0, 0)
constexpr uint64_t FN_COST_BASIS = 0x6eaca60, FN_COST_WAY = 0x67a3390, FN_COST = 0x684b080;
// a district; a standing building; a district type; a building type
constexpr uint64_t D_ID = 0x08, D_TAG_AT = 0x0c, D_TYPE = 0x20, D_BUILDINGS = 0x30, D_BUILDING_COUNT = 0x3c;
constexpr uint64_t B_ID = 0x08, B_TYPE = 0x4c0;
constexpr uint64_t DT_PRIMARY = 0x80, DT_ALLOWED = 0xa0, DT_ALLOWED_COUNT = 0xac, DT_KIND = 0x104;
constexpr uint64_t BT_PREV = 0x2608, BT_NEXT = 0x2610, BT_PRIMARY_OF = 0x2618, BT_KIND = 0x2730;
#endif
constexpr uint32_t KIND_HOLDING = 6;                    // the kind with a construction of its own
constexpr uint32_t KINDS = 8;
// where a holding keeps the one district of each other kind (0 = regular: the places)
constexpr uint64_t SPECIAL_AT[KINDS] = {0, 0x34, 0x3c, 0x38, 0x40, 0x44, 0x48, 0x4c};
constexpr uint32_t MAX_PLACES = 32, MAX_ALLOWED = 512;

template <class R> bool is_type(const R& r, uint64_t t) { return t && r.u32(t + TYPE_TAG_AT) == TYPE_TAG; }

// The object of a whole id, 0 when the table holds another under its place: the id's top byte tells the two apart.
template <class R> uint64_t by_id(const R& r, uint64_t db, uint32_t id, uint64_t id_at) {
    if (!db || id == 0xFFFFFFFFu) return 0;
    const uint32_t at = id & 0xFFFFFFu;
    const uint64_t rows = r.ptr(db + DB_ROWS);
    if (!rows || at >= r.u32(db + DB_COUNT)) return 0;
    const uint64_t o = r.ptr(rows + uint64_t(at) * 16 + 8);
    return o && r.u32(o + id_at) == id ? o : 0;
}

struct Construction { uint64_t at = 0, building = 0; int32_t place = -1, inner = -1; };

inline uint32_t track_of(uint32_t kind) { return kind == KIND_HOLDING ? 1u : 0u; }

// building 0: nothing is being built there
template <class R> Construction construction(const R& r, uint64_t holding, uint32_t track) {
    Construction c;
    c.at = holding + H_TRACK + track * TRACK_STRIDE;
    const uint64_t b = r.ptr(c.at + C_BUILDING);
    if (!is_type(r, b)) return c;
    c.building = b;
    c.place = int32_t(r.u32(c.at + C_PLACE));
    c.inner = int32_t(r.u32(c.at + C_INNER));
    return c;
}

struct District {
    int32_t place = -1;                   // its place among the regular districts, -1 for one of another kind
    uint32_t kind = 0;
    uint64_t obj = 0, type = 0;           // 0: an empty place
    std::vector<uint64_t> buildings;      // the type standing in each of its places, 0 for an empty one
};

template <class R> District district(const R& r, uint64_t ddb, uint64_t bdb, uint32_t id, int32_t place, uint32_t kind) {
    District d; d.place = place; d.kind = kind;
    const uint64_t o = by_id(r, ddb, id, D_ID);
    if (!o || r.u32(o + D_TAG_AT) != DISTRICT_TAG) return d;
    d.obj = o;
    d.type = r.ptr(o + D_TYPE);
    uint32_t n = r.u32(o + D_BUILDING_COUNT);
    const uint64_t arr = r.ptr(o + D_BUILDINGS);
    if (!arr || n > MAX_PLACES) n = 0;
    for (uint32_t i = 0; i < n; i++) {
        const uint64_t b = by_id(r, bdb, r.u32(arr + i * 4ull), B_ID);
        const uint64_t t = b ? r.ptr(b + B_TYPE) : 0;
        d.buildings.push_back(is_type(r, t) ? t : 0);
    }
    return d;
}

// Every place of the holding, the empty ones too; of the other kinds only the districts that stand.
template <class R> std::vector<District> of_holding(const R& r, uint64_t ddb, uint64_t bdb, uint64_t holding) {
    std::vector<District> out;
    uint32_t n = r.u32(holding + H_PLACE_COUNT);
    const uint64_t arr = r.ptr(holding + H_PLACES);
    if (!arr || n > MAX_PLACES) n = 0;
    for (uint32_t i = 0; i < n; i++) out.push_back(district(r, ddb, bdb, r.u32(arr + i * 4ull), int32_t(i), 0));
    for (uint32_t k = 1; k < KINDS; k++) {
        District d = district(r, ddb, bdb, r.u32(holding + SPECIAL_AT[k]), -1, k);
        if (d.obj) out.push_back(d);
    }
    return out;
}

template <class R> int32_t level_of(const R& r, uint64_t building) {
    int32_t n = 1;
    for (uint64_t b = r.ptr(building + BT_PREV); is_type(r, b) && n < 64; b = r.ptr(b + BT_PREV)) n++;
    return n;
}

template <class R> uint64_t first_of(const R& r, uint64_t building) {
    for (int n = 0; n < 64 && is_type(r, r.ptr(building + BT_PREV)); n++) building = r.ptr(building + BT_PREV);
    return building;
}

template <class R> bool allows(const R& r, uint64_t type, uint64_t building) {
    const uint32_t n = r.u32(type + DT_ALLOWED_COUNT);
    const uint64_t arr = r.ptr(type + DT_ALLOWED);
    if (!arr || n > MAX_ALLOWED) return false;
    for (uint32_t i = 0; i < n; i++) if (r.ptr(arr + i * 8ull) == building) return true;
    return false;
}

enum class Where { Ok, NoFreePlace, PlaceTaken, NoSuchPlace, NoDistrictForIt, PreviousLevelNotHere, NoFreeInner };

inline const char* why(Where w) {
    switch (w) {
        case Where::Ok: return "ok";
        case Where::NoFreePlace: return "no_free_district_place";
        case Where::PlaceTaken: return "district_place_taken";
        case Where::NoSuchPlace: return "no_such_district_place";
        case Where::NoDistrictForIt: return "no_district_here_takes_it";
        case Where::PreviousLevelNotHere: return "previous_level_not_built_here";
        case Where::NoFreeInner: return "no_free_building_place_in_its_district";
    }
    return "?";
}

struct Target {
    Where where = Where::NoDistrictForIt;
    bool founds = false;                  // the order founds a district
    int32_t place = -1;                   // the order's district place (-1: a kind with one of its own)
    int32_t inner = -1;                   // the order's place inside the district
    uint64_t district_type = 0;
    uint64_t replaces = 0;                // the type of the district that would go, only when the caller asked for it
};

// Where an order for `building` goes. `place` >= 0 names a district place; `replace` lets it be one that is taken, which
// the game answers by tearing the old district down, so it is never chosen here.
template <class R> Target target(const R& r, const std::vector<District>& all, const Construction& busy, uint64_t building,
                                 int32_t place, bool replace) {
    Target t;
    const uint32_t kind = r.u32(building + BT_KIND);
    const uint64_t founds = r.ptr(building + BT_PRIMARY_OF);
    if (is_type(r, founds)) {
        t.founds = true; t.district_type = founds; t.inner = 0;
        if (kind != 0) { t.where = Where::Ok; return t; }
        bool any = false;
        for (const District& d : all) {
            if (d.kind != 0 || (place >= 0 && d.place != place)) continue;
            any = true;
            const bool taken = d.obj || (busy.building && busy.place == d.place);
            if (taken && !(place >= 0 && replace)) { t.where = Where::PlaceTaken; continue; }
            t.place = d.place; t.replaces = d.obj ? d.type : 0; t.where = Where::Ok;
            return t;
        }
        t.where = place >= 0 ? (any ? Where::PlaceTaken : Where::NoSuchPlace) : Where::NoFreePlace;
        return t;
    }
    const uint64_t prev = r.ptr(building + BT_PREV);
    const bool upgrade = is_type(r, prev);
    t.where = upgrade ? Where::PreviousLevelNotHere : Where::NoDistrictForIt;
    for (const District& d : all) {
        if (!d.obj || (place >= 0 && d.place != place)) continue;
        if (!upgrade && !allows(r, d.type, building)) continue;
        for (size_t i = 0; i < d.buildings.size(); i++) {
            if (d.buildings[i] != (upgrade ? prev : 0)) continue;
            if (!upgrade && busy.building && busy.place == d.place && busy.inner == int32_t(i)) continue;
            t.place = d.place; t.inner = int32_t(i); t.district_type = d.type; t.where = Where::Ok;
            return t;
        }
        if (!upgrade) t.where = Where::NoFreeInner;
    }
    return t;
}

// What the holding could be asked for: the next level of each standing building, the first levels its districts take
// where a place is free and the line does not stand there yet, and with a free district place the primary building of each district type in `types`.
template <class R> std::vector<uint64_t> candidates(const R& r, const std::vector<District>& all, const std::vector<uint64_t>& types) {
    std::vector<uint64_t> out;
    auto add = [&](uint64_t b) { if (!is_type(r, b)) return; for (uint64_t o : out) if (o == b) return; out.push_back(b); };
    bool free_place = false;
    for (const District& d : all) {
        if (!d.obj) { free_place = true; continue; }
        bool free_inner = false;
        for (uint64_t b : d.buildings) { if (b) add(r.ptr(b + BT_NEXT)); else free_inner = true; }
        if (!free_inner) continue;
        const uint32_t n = r.u32(d.type + DT_ALLOWED_COUNT);
        const uint64_t arr = r.ptr(d.type + DT_ALLOWED);
        for (uint32_t i = 0; arr && n <= MAX_ALLOWED && i < n; i++) {
            const uint64_t b = r.ptr(arr + i * 8ull);
            bool stands = false;
            for (uint64_t s : d.buildings) if (s && first_of(r, s) == b) stands = true;
            if (!stands) add(b);
        }
    }
    if (free_place) for (uint64_t t : types) if (is_type(r, t) && r.u32(t + DT_KIND) == 0) add(r.ptr(t + DT_PRIMARY));
    return out;
}

}  // namespace bridge::districts
