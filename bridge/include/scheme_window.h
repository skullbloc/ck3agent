// scheme_window.h -- what the interaction window shows a player before he starts to befriend, seduce or court someone, read by
// one script that changes nothing: the predicted difficulty (one of five words), the named parts of it, secret or open, the
// running schemes of the same kind, and what it costs him. The game evaluates it, in the scopes the scheme's own
// `odds_prediction` has (scope:owner, scope:target).
//
// The window names the parts and not what is inside them: a dozen conditions stand under the one name "Scheme Modifiers", and
// among them are things the target hides (whether he would betray his spouse). So a mark here is a part's name and which way it
// pulls, never a condition inside it, and the sum is marked by the steps of the five words only.
//
// PURE. Host test: test_scheme_window.cpp, which holds the tables to the game's files where those are there.
#pragma once
#include <cctype>
#include <cstdint>
#include <cstring>
#include <string>
#include <string_view>

namespace bridge::scheme_window {

struct Scheme {
    const char* interaction;
    const char* type;           // the scheme's key
    const char* skill;          // the value of the two skills, and the skill
    const char* skill_value;
    const char* misc;           // the value named "Scheme Modifiers"
    const char* file;
};
inline constexpr Scheme kSchemes[] = {
    {"befriend_interaction", "befriend", "diplomacy", "odds_skill_contribution_diplomacy_value", "odds_befriend_scheme_misc_value",
     "common/schemes/scheme_types/befriend_scheme.txt"},
    {"court_interaction", "courting", "diplomacy", "odds_skill_contribution_diplomacy_value", "odds_romance_scheme_misc_value",
     "common/schemes/scheme_types/court_scheme.txt"},
    {"seduce_interaction", "seduce", "intrigue", "odds_skill_contribution_intrigue_value", "odds_seduce_scheme_misc_value",
     "common/schemes/scheme_types/seduce_scheme.txt"},
};
inline const Scheme* scheme_of(std::string_view interaction) {
    for (const Scheme& s : kSchemes)
        if (interaction == s.interaction) return &s;
    return nullptr;
}

// common/defines/00_defines.txt DEFAULT_ODDS_PREDICTION_LEVEL_BREAKPOINTS
inline constexpr int kSteps[] = {10, 20, 30, 40};

// The parts of base_odds_prediction_guts_value beside the opinion and the rank, each one sum when its condition holds and
// each a help. `desc`: the name the game gives it (scheme_odds.<desc>); `when`: its limit, word for word.
#ifdef CK3_TARGET_1_21_2
#define CK3A_LANDED_OR_ADMIN "is_landed_or_landless_administrative_or_theocratic"
#else
#define CK3A_LANDED_OR_ADMIN "is_landed_or_landless_administrative"
#endif
struct Part { const char* mark; const char* desc; const char* when; };
inline constexpr Part kParts[] = {
    {"SPYMASTER", "owner.is_target_spymaster",
     "scope:owner = { exists = scope:temp_target.cp:councillor_spymaster scope:temp_target.cp:councillor_spymaster = this }"},
    {"LIEGE_SPYMASTER", "owner.is_target_liege_spymaster",
     "scope:temp_target = { " CK3A_LANDED_OR_ADMIN " = no } "
     "scope:owner = { exists = scope:temp_target.liege.cp:councillor_spymaster scope:temp_target.liege.cp:councillor_spymaster = this }"},
    {"HOST_SPYMASTER", "owner.is_target_host_spymaster",
     "scope:temp_target = { " CK3A_LANDED_OR_ADMIN " = no } "
     "scope:owner = { exists = scope:temp_target.host.cp:councillor_spymaster scope:temp_target.host.cp:councillor_spymaster = this }"},
    {"GUARDIAN", "owner.relation.owner_is_guardian_of_target", "scope:owner = { has_relation_guardian = scope:temp_target }"},
    {"DIARCH", "owner.relation.owner_is_diarch_of_target", "scope:owner = { is_diarch_of_target = scope:temp_target }"},
    {"LIEGE", "owner.relation.owner_is_liege_of_target",
     "scope:temp_target = { is_ruler = no } exists = scope:temp_target.liege scope:temp_target.liege = scope:owner"},
    {"COUNCILLOR", "owner.relation.owner_is_councillor_of_target", "scope:owner = { is_councillor_of = scope:temp_target }"},
    {"LOVER", "owner.relation.owner_is_lover_of_target", "scope:owner = { has_relation_lover = scope:temp_target }"},
    {"SPOUSE", "owner.relation.owner_is_spouse_of_target", "scope:owner = { is_spouse_of = scope:temp_target }"},
    {"CONSORT", "owner.relation.owner_is_consort_of_target",
     "scope:owner = { is_consort_of = scope:temp_target NOT = { is_spouse_of = scope:temp_target } }"},
    {"FAMILY", "owner.relation.owner_is_close_family_of_target", "scope:owner = { is_close_family_of = scope:temp_target }"},
};

// Every scheme type of the category `personal`: a new one may put an end to one that runs.
#ifdef CK3_TARGET_1_21_2   // as the running game lists them (query_scheme_types)
inline constexpr const char* kPersonal[] = {
    "befriend", "convert_to_witchcraft", "courting", "elope", "find_follower_of_faith", "influence_house_ambition",
    "craft_artifact", "gdp_trader_negotiating_with_ruler_scheme", "gdp_trader_building_connections_scheme",
    "gdp_trader_lobbying_advantages_scheme", "gdp_trader_building_reputation_scheme", "gdp_trader_championing_patron_scheme",
    "gdp_trader_entertaining_merchants_scheme", "gdp_trader_hiring_local_talent_scheme",
    "gdp_trader_undermining_competitor_scheme", "gdp_trader_recruiting_informants_scheme",
    "gdp_trader_learning_from_locals_scheme", "gdp_trader_studying_local_crafts_scheme", "gdp_trader_appraising_goods_scheme",
    "gdp_trader_securing_safe_passage_scheme", "gdp_trader_negotiate_deals_scheme", "gdp_trader_finding_a_deal_scheme",
    "gdp_trader_securing_surplus_scheme", "gdp_trader_appraising_market_scheme", "gdp_trader_organizing_caravan_scheme",
    "gdp_trader_exploring_new_markets_scheme", "gdp_trader_identifying_rare_goods_scheme", "learn_language", "study_scripture",
    "seduce", "study_faith", "sway", "mentoring", "study_confucian_classics"};
#else
inline constexpr const char* kPersonal[] = {"befriend", "convert_to_witchcraft", "courting", "elope", "learn_language",
                                            "seduce", "sway", "mentoring", "study_confucian_classics"};
#endif

// Named parts one scheme's own odds_prediction adds beside the three every one has. `add`: the value, word for word.
struct Extra { const char* type; const char* mark; const char* desc; const char* add; };
#ifdef CK3_TARGET_1_21_2
inline constexpr Extra kExtras[] = {
    {"befriend", "SAME_SIDE", "scheme_odds.gg_same_side", "odds_gg_same_side_positive_value"},
    {"befriend", "OTHER_SIDE", "scheme_odds.gg_opposite_side", "odds_gg_opposite_side_negative_value"},
    {"courting", "POLYAMORY", "doctrine_parameter_tenet_polyamory_romance_seduction_scheme_bonus",
     "{ value = 0 if = { limit = { scope:owner = { rite = { rite_has_parameter = tenet_polyamory_romance_seduction_scheme_bonus } } } "
     "add = 35 } }"},
};
#else
inline constexpr Extra kExtras[] = {
    {"seduce", "LUST_DEMON", "possessed_by_lust_demon_modifier",
     "{ value = 0 if = { limit = { scope:owner = { has_character_modifier = possessed_by_lust_demon_modifier } "
     "scope:target = { ai_zeal > medium_positive_ai_value } } add = scope:target.ai_zeal } }"},
};
#endif

// seduce_interaction_stress_effect: each trait's stress, as (trait, common/script_values/00_stress_values.txt name), for a man or
// woman whose faith holds adultery wrong and whose target is no consort, and for everyone else.
struct Stress { const char* mark; const char* trait; };
inline constexpr Stress kStressWrong[] = {{"CHASTE_MEDIUM", "chaste"}, {"ZEALOUS_MINOR", "zealous"}, {"HONEST_MINOR", "honest"}, {"JUST_MINOR", "just"}};

// The body of the script, in the actor's scope; `line(mark)` writes one mark. Which character is the target the bridge says as the
// script walks the living (asked_as_played.h PickScope): the `is_ai` below asks nothing else.
template <class Line>
std::string body(const Scheme& s, Line line) {
    const std::string own = "scope:owner", him = "scope:target";
    auto when = [&](const std::string& limit, const char* mark) { return " if = { limit = { " + limit + " } " + line(mark) + " }"; };
    auto pull = [&](const std::string& value, const std::string& mark) {
        return " save_temporary_scope_value_as = { name = ck3a_part value = " + value + " }" +
               when("scope:ck3a_part > 0", (mark + "_HELPS").c_str()) + when("scope:ck3a_part < 0", (mark + "_HURTS").c_str());
    };
    std::string in = " " + him + " = { save_temporary_scope_as = temp_target }";
    // the difficulty: the scheme's own odds_prediction
    in += " save_temporary_scope_value_as = { name = ck3a_odds value = { add = base_odds_prediction_target_is_char_value add = " +
          std::string(s.skill_value) + " add = " + s.misc;
    const bool seduce = !std::strcmp(s.type, "seduce");
    for (const Extra& x : kExtras)
        if (!std::strcmp(x.type, s.type)) in += std::string(" add = ") + x.add;
    in += " min = 0 } } " + line("READ");
    for (int k : kSteps) {
        const std::string n = std::to_string(k);
        in += when("scope:ck3a_odds >= " + n, ("ODDS_FROM_" + n).c_str()) + when("scope:ck3a_odds > " + n, ("ODDS_OVER_" + n).c_str());
    }
    // its parts, by the names the window gives them
    in += pull("{ value = { scope:temp_target = { value = \"opinion(scope:owner)\" } multiply = 0.2 floor = yes } }", "P_OPINION");
    in += pull("{ value = { value = scope:temp_target.highest_held_title_tier add = -1 min = 0 } multiply = -5 }", "P_TIER");
    for (const Part& p : kParts) in += when(p.when, (std::string("P_") + p.mark + "_HELPS").c_str());
    in += pull(own + "." + s.skill, "P_OWN_SKILL") + pull("{ value = " + him + "." + s.skill + " multiply = -0.5 }", "P_THEIR_SKILL") +
          pull(s.misc, "P_MODIFIERS");
    for (const Extra& x : kExtras)
        if (!std::strcmp(x.type, s.type)) in += pull(x.add, std::string("P_") + x.mark);
    // secret or open: the scheme's use_secrecy, or its is_secret = no
    in += seduce ? " if = { limit = { use_seduce_secrecy_trigger = { TARGET = scope:target OWNER = scope:owner } } " + line("SECRET") +
                       " } else = { " + line("OPEN") + " }"
                 : " " + line("OPEN");
    // what runs already
    for (const char* t : kPersonal) {
        std::string mark = std::string("RUNS_") + t;      // in capitals: token_marks takes no mark with a small letter in it
        for (char& c : mark) if (c >= 'a' && c <= 'z') c = static_cast<char>(c - 'a' + 'A');
        in += when(own + " = { any_scheme = { scheme_type = " + t + " } }", mark.c_str());
    }
    // what it costs him
    if (!std::strcmp(s.type, "courting"))
        in += when(own + " = { any_relation = { type = soulmate soulmate_relation_is_exclusive_trigger = yes } }", "SOULMATE");
    if (seduce) {
        in += " if = { limit = { NOT = { scope:target = { is_consort_of = scope:owner } } OR = { "
              "scope:owner = { is_male = yes faith = { NOT = { has_doctrine_parameter = adultery_male_accepted } } } "
              "scope:owner = { is_female = yes faith = { NOT = { has_doctrine_parameter = adultery_female_accepted } } } } }";
        for (const Stress& w : kStressWrong)
            in += when(own + " = { has_trait = " + w.trait + " }", (std::string("STRESS_") + w.mark).c_str());
        in += " } else = {" + when(own + " = { has_trait = chaste }", "STRESS_CHASTE_MEDIUM") + " }";
        in += when(own + " = { NOT = { is_attracted_to_gender_of = scope:target } }", "NO_LOVER");
    }
    return " save_scope_as = owner every_living_character = { limit = { is_ai = yes } save_scope_as = target " + line("PICKED") +
           " } if = { limit = { exists = scope:target } scope:owner = {" + in + " } }";
}

// ── the game's files, held to what the above was written from ────────────────────────────────
// The block `key = {...}` of a script file without comments and white space, its key included, or "": the first line whose text
// begins with the key at that depth is taken.
inline std::string block_of(std::string_view text, std::string_view key) {
    const std::string head = std::string(key) + "={";
    std::string out;
    int depth = 0;
    for (size_t p = 0; p < text.size();) {
        size_t e = text.find('\n', p);
        if (e == std::string_view::npos) e = text.size();
        std::string l;
        for (char c : text.substr(p, e - p)) {
            if (c == '#') break;
            if (static_cast<unsigned char>(c) > ' ' && static_cast<unsigned char>(c) < 0x80) l += c;
        }
        p = e + 1;
        if (out.empty() && l.compare(0, head.size(), head) != 0) continue;
        for (char c : l) depth += (c == '{') - (c == '}');
        out += l;
        if (depth <= 0) return out;
    }
    return "";
}
inline uint64_t fnv(std::string_view s) {
    uint64_t h = 14695981039346656037ull;
    for (unsigned char c : s) h = (h ^ c) * 1099511628211ull;
    return h;
}
struct Pinned { const char* scheme; const char* file; const char* key; uint64_t sum; };   // scheme "": all three
// Seduce has no sums of 1.21.2: its two places in the script (played_places.h) are not found there, and it stays refused.
#ifdef CK3_TARGET_1_21_2
#include "scheme_window_pins_1_21_2.inc"
#else
#include "scheme_window_pins.inc"
#endif

// Why the game's files are not the ones this was written from for this scheme (the block's key), or "". `text_of(file)` gives a text.
template <class TextOf>
std::string files_differ(const Scheme& s, TextOf text_of) {
    for (const Pinned& p : kPins)
        if ((!p.scheme[0] || !std::strcmp(p.scheme, s.type)) && fnv(block_of(text_of(p.file), p.key)) != p.sum) return p.key;
    return "";
}

}  // namespace bridge::scheme_window
