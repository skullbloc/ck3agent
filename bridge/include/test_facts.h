// test_facts.h -- facts a live test puts into its throwaway world, so that what it is for comes about by construction and not by
// luck. In a build with the debug verbs only (a public build does not know the template). It WRITES to the world.
#pragma once
#include <cstring>
#include <string>

namespace bridge::test_facts {

// `on_target`: about the character the call names (scope:target); else about the actor alone. The actor is scope:owner.
struct Fact { const char* name; bool on_target; const char* effect; };
inline constexpr Fact kFacts[] = {
    // the perk that lets him use the befriend scheme
    {"befriend_perk", false, "scope:owner = { add_perk = befriend_perk }"},
    // over the most friends an AI's scheme allows a target (three for a king or a gregarious one)
    {"friends_over_cap", true,
     "random_ruler = { limit = { is_adult = yes NOR = { this = scope:target this = scope:owner has_relation_friend = scope:target } } "
     "set_relation_friend = scope:target } "
     "random_ruler = { limit = { is_adult = yes NOR = { this = scope:target this = scope:owner has_relation_friend = scope:target } } "
     "set_relation_friend = scope:target } "
     "random_ruler = { limit = { is_adult = yes NOR = { this = scope:target this = scope:owner has_relation_friend = scope:target } } "
     "set_relation_friend = scope:target }"},
    // over the most lovers an AI's scheme allows a target (three for a lustful one), none of them known to anyone else
    {"secret_lovers", true,
     "random_ruler = { limit = { is_adult = yes sex_opposite_of = scope:target NOR = { this = scope:target this = scope:owner "
     "has_relation_lover = scope:target is_close_family_of = scope:target } } set_relation_lover = scope:target } "
     "random_ruler = { limit = { is_adult = yes sex_opposite_of = scope:target NOR = { this = scope:target this = scope:owner "
     "has_relation_lover = scope:target is_close_family_of = scope:target } } set_relation_lover = scope:target } "
     "random_ruler = { limit = { is_adult = yes sex_opposite_of = scope:target NOR = { this = scope:target this = scope:owner "
     "has_relation_lover = scope:target is_close_family_of = scope:target } } set_relation_lover = scope:target }"},
    {"courting_cooldown", true, "scope:target = { add_character_flag = courting_cooldown }"},
    {"friend", true, "scope:owner = { set_relation_friend = scope:target }"},
    // one who never cheats on a partner
    {"loyal", true, "scope:target = { add_trait = loyal }"},
    // the trait of a coping decision whose event asks who runs him before it takes his prestige, and none to take
    {"reclusive_and_poor", false,
     "scope:owner = { if = { limit = { has_trait = gregarious } remove_trait = gregarious } add_trait = reclusive "
     "add_prestige = { value = prestige multiply = -1 } }"},
    // an event of two options whose second asks who runs him in its first line; a bold man comes to that line
    {"event_that_asks", false,
     "scope:owner = { if = { limit = { has_trait = craven } remove_trait = craven } if = { limit = { NOT = { has_trait = brave } } "
     "add_trait = brave } trigger_event = { id = martial_chivalry.1012 days = 1 } }"},
    // his seduce schemes come to their end at the next step
    {"seduction_ends", false,
     "scope:owner = { every_scheme = { limit = { scheme_type = seduce } add_scheme_progress = 100 } }"},
};

inline const Fact* fact_of(const char* name) {
    for (const Fact& f : kFacts)
        if (name && !std::strcmp(name, f.name)) return &f;
    return nullptr;
}

// Inside the actor's scope. The first `is_ai` of a script about a target names him (asked_as_played.h PickScope).
template <class Line>
std::string body(const Fact& f, Line line) {
    if (!f.on_target) return " save_scope_as = owner " + std::string(f.effect) + " " + line("DONE");
    return " save_scope_as = owner every_living_character = { limit = { is_ai = yes } save_scope_as = target " + line("PICKED") +
           " } if = { limit = { exists = scope:target } " + f.effect + " " + line("DONE") + " }";
}

}  // namespace bridge::test_facts
