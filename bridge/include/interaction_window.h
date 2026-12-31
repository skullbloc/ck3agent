// interaction_window.h: the people and the title an interaction's window lets a player pick.
//
// The game asks an interaction's own conditions of whoever is put in its context. Which people and titles may be put
// there is the window's part (populate_actor_list, populate_recipient_list, target_type and target_filter of
// common/character_interactions/*.txt), and a send never asks it: a marriage of two strangers, or a claim bought on a
// title the seller does not hold, passes the send. This is that part, for the interactions this library sends.
#pragma once

#include <cstdint>
#include <cstring>
#include <string>

namespace bridge::interaction_window {

enum class TitleOf { kNone, kActor, kRecipient, kNamed };

struct TitleRow { const char* interaction; TitleOf holder; };
// Every interaction that takes a title, and whose title it must be. kNamed: the man the call names, whom the game then
// moves to the secondary recipient (hof_ask_for_claim_interaction's redirect puts the head of faith in his place).
inline constexpr TitleRow kTitleRows[] = {
    {"grant_titles_interaction", TitleOf::kActor},
    {"revoke_title_interaction", TitleOf::kRecipient},
    {"buy_claim_interaction", TitleOf::kRecipient},
    {"hof_ask_for_claim_interaction", TitleOf::kNamed},
};
// The one interaction whose two further people the player picks. In every other the game's own redirect names them.
inline constexpr const char* kPairInteraction = "arrange_marriage_interaction";

// `acts_open`: the acts of reopened.h are, and with them a vassal's claim on his liege's title.
inline TitleOf title_of(const char* interaction, bool acts_open = false) {
    if (acts_open && interaction && !std::strcmp(interaction, "vassal_claim_liege_title_interaction")) return TitleOf::kRecipient;
    for (const auto& r : kTitleRows)
        if (interaction && !std::strcmp(interaction, r.interaction)) return r.holder;
    return TitleOf::kNone;
}
inline bool takes_pair(const char* interaction) { return interaction && !std::strcmp(interaction, kPairInteraction); }

// One of a marriage's pair, as the window's lists see him. Ids are 24-bit; 0 is none.
struct Person { uint32_t id = 0, court_of = 0, father = 0, mother = 0; };

// Does `side`'s list hold `p`: himself, his courtiers, his children (00_marriage_interactions.txt populate_actor_list and
// populate_recipient_list). The window also lists the sender's grandchildren under conditions this does not read, so a
// grandchild at another's court is refused here. The two sides may be one ruler: he marries off two of his own people.
inline bool on_side(const Person& p, uint32_t side) {
    return side != 0 && p.id != 0 && (p.id == side || p.court_of == side || p.father == side || p.mother == side);
}

// imprison_interaction asks of a player, and not of a ruler the AI runs, that a landless adventurer who ignored his
// eviction is not travelling (00_prison_interactions.txt can_send). Neither the eviction nor the journey is read here, so
// no adventurer is arrested, nor a ruler whose government did not read.
inline bool arrest_refused(const char* interaction, bool rules, const std::string& government) {
    return interaction && !std::strcmp(interaction, "imprison_interaction") && rules &&
           (government.empty() || government == "landless_adventurer_government");
}

}  // namespace bridge::interaction_window
