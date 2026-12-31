// realm_tally.h — the counties of a ruler's realm, for MANY rulers from ONE
// walk of the character table: query_realm's `realm_total_counties` and the
// characters listing's `realm_counties`, one count under two names.
//
// A ruler's realm is his own counties and those of everyone below him, at any
// depth. Each living holder's counties are credited to himself and to every
// liege above him, so the count is a vassal's as well as a king's. (query_realm
// credited a holder to his independent TOP liege alone, so a vassal's total was
// his own land without his vassals', and it walked only characters whose AI is
// enabled, so a vassal played by a person was in nobody's realm.) A holder whose
// liege walk cannot be finished is credited as far as it went and counted as
// unresolved for everybody it did not reach.
//
// One walk of the table (~63,000 entries, ~0.9 s on the game thread in a
// recorded game's trace) answers every ruler: a single read builds its own
// Tally, the batched read (query_realm `character_ids`) builds one for the
// whole batch.
//
// Engine-free so a host test reaches it (bridge/test/test_realm_tally.cpp).
#pragma once

#include <cstdint>
#include <cstdlib>
#include <unordered_map>
#include <vector>

#include <rapidjson/document.h>

namespace realm_tally {

//: The most rulers one batched query_realm answers; a longer list is refused
//: whole (never truncated). The server's VASSAL_READ_CAP (pushed_warnings.py)
//: must not exceed it (test_pushed_warnings checks the mirror).
constexpr int kBatchMax = 64;

struct Tally {
    std::unordered_map<uint32_t, int> by_ruler;     // counties held by him or anybody below him
    std::unordered_map<uint32_t, int> own;          // the part of it he holds himself
    std::unordered_map<uint32_t, int> cut_below;    // the unfinished walks that did reach him
    int unresolved = 0;   // holders whose liege walk could not be finished
    int walks = 0;        // character-table walks this Tally took (1 when built)

    // `up`: the holder first, then every liege above him; `whole`: up to the one who has none.
    void add(int counties, const std::vector<uint32_t>& up, bool whole) {
        if (up.empty()) return;
        own[up.front()] += counties;
        if (!whole) unresolved++;
        for (uint32_t r : up) {
            by_ruler[r] += counties;
            if (!whole) cut_below[r]++;
        }
    }

    // R's realm, by the walk alone.
    int of(uint32_t ruler_id) const { return at(by_ruler, ruler_id & 0xFFFFFF); }

    // R's realm, given R's own counties as the caller reads them (his own walked entry is the same land).
    int total(uint32_t ruler_id, int demesne) const {
        ruler_id &= 0xFFFFFF;
        return demesne + at(by_ruler, ruler_id) - at(own, ruler_id);
    }

    // The holders whose walk did not finish and did not reach R: they may be his.
    int unresolved_for(uint32_t ruler_id) const {
        return unresolved - at(cut_below, ruler_id & 0xFFFFFF);
    }

private:
    static int at(const std::unordered_map<uint32_t, int>& m, uint32_t k) {
        auto it = m.find(k);
        return it == m.end() ? 0 : it->second;
    }
};

// One walk. `each(cb)` calls cb(handle) for every living character with a realm; `demesne_of(handle)` is the number of
// counties he holds himself; `lieges_of(handle, up)` fills the chain above him, himself first, and says whether it is whole.
// A holder of no county is skipped before his liege walk.
template <class Each, class DemesneOf, class LiegesOf>
Tally build(Each each, DemesneOf demesne_of, LiegesOf lieges_of) {
    Tally t;
    t.walks = 1;
    std::vector<uint32_t> up;
    each([&](auto handle) {
        const int counties = demesne_of(handle);
        if (counties <= 0) return;
        up.clear();
        const bool whole = lieges_of(handle, &up);
        t.add(counties, up, whole);
    });
    return t;
}

// The batched read's ids: `character_ids`, top level or under "params" (the
// envelope path hands a handler the whole inner action), a JSON array of 1 to
// kBatchMax positive integers (numeric strings accepted, as target_ids are).
// Returns nullptr and fills `ids` (24-bit, in order), or the refusal code; the
// whole list is refused, never a part of it read:
//   ambiguous_character_ids  character_id given beside character_ids
//   invalid_character_ids    not an array, empty, or an element not a positive id
//   too_many_character_ids   more than kBatchMax
inline const char* parse_batch(const char* params_json, std::vector<uint32_t>* ids) {
    ids->clear();
    rapidjson::Document doc;
    doc.Parse(params_json ? params_json : "");
    if (doc.HasParseError() || !doc.IsObject()) return "invalid_character_ids";
    const rapidjson::Value* obj = &doc;
    if (!doc.HasMember("character_ids")) {
        auto pit = doc.FindMember("params");
        if (pit == doc.MemberEnd() || !pit->value.IsObject()) return "invalid_character_ids";
        obj = &pit->value;
    }
    if (obj->HasMember("character_id")) return "ambiguous_character_ids";
    auto it = obj->FindMember("character_ids");
    if (it == obj->MemberEnd() || !it->value.IsArray() || it->value.Empty()) return "invalid_character_ids";
    const auto& arr = it->value;
    if (arr.Size() > static_cast<rapidjson::SizeType>(kBatchMax)) return "too_many_character_ids";
    for (rapidjson::SizeType i = 0; i < arr.Size(); i++) {
        const auto& el = arr[i];
        long long id = -1;
        if (el.IsInt64()) id = el.GetInt64();
        else if (el.IsUint64()) id = static_cast<long long>(el.GetUint64() & 0xFFFFFFFFull);
        else if (el.IsString()) {
            char* end = nullptr;
            long long v = std::strtoll(el.GetString(), &end, 10);
            if (end != el.GetString() && end && *end == '\0') id = v;
        }
        if (id <= 0 || id > 0xFFFFFF) {
            ids->clear();
            return "invalid_character_ids";
        }
        ids->push_back(static_cast<uint32_t>(id));
    }
    return nullptr;
}

}  // namespace realm_tally
