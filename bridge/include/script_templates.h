// script_templates.h — the script action layer's FIXED templates.
//
// The bridge carries a write out as one of the game's own script effects, run
// through the engine's `effect` console handler (console_handlers::CMD_EFFECT,
// re/findings/re_console_effect.md), each guarded by the game's own check. The
// script text is composed HERE, from an enumerated set of templates, and from
// nothing else: a caller names a template and passes typed parameters (ids the
// bridge turns into script references itself, and keys that must be plain
// script identifiers). There is no parameter that carries script text, so the
// verb cannot be used as an arbitrary-effect channel.
//
// Header-only and engine-free: test_script_templates.cpp checks every template
// and every refusal on a host with no game.
//
// THE REFERENCES. `character:<id>` in script resolves HISTORY ids, not the
// runtime ids the bridge reads (a probe: "Referencing non-existent character
// in script link character:9460"; error.log prints both ids). A ruler is
// therefore addressed through his primary title, `title:<key>.holder`, the key
// read natively and the title's holder checked to be that character before the
// script is composed (do_script_action). A character with no title has no
// reference: the template is refused (`target_not_script_addressable`), never
// composed against someone else.
#pragma once

#include <atomic>
#include <cctype>
#include <cstdint>
#include <string>
#include <string_view>
#include <vector>

#include "scheme_window.h"
#ifdef CK3_BRIDGE_DEBUG_VERBS
#include "test_facts.h"
#endif

namespace bridge::script_tpl {

enum class Template : uint8_t {
    kNone = 0,
    kDeclareWar,     // can_declare_war guard -> start_war
    kGift,           // run_interaction gift_interaction (the interaction's own validity)
    kSway,           // run_interaction sway_interaction
    kCouncilTask,    // exists = cp:<seat> guard -> set_council_task
    kSetPolicy,      // a standing policy variable on, and the policy event armed
    kClearPolicy,    // a standing policy variable off
    // The incoming-proposal queue (ck3agent/proposal_mod/,
    //). Each enters the SEAT's own scope
    // through his primary title, so it cannot reach an offer to anyone else.
    kProposalSeat,   // the seat marker on (400-day timed variable) or off
    kProposalPolicy, // the seat's answer for one class
    kProposalList,   // the seat's open offers, between <token>_BEGIN and <token>_END
    kProposalAnswer, // one offer answered through the mod's one apply effect
    kEndWar,         // A war the actor leads against the target ends (end_war)
    kGoldReserve,    // the actor's AI reserved-gold maximum, gold moved into it
    kActivity,       // The activities the actor's AI may host (gates), and one put to its AI
    kClaimPriceFacts,// The actor's claim-war price facts (legitimacy flag, age, faith's gender rule)
    kCbPrices,       // The game's own price of declaring each named casus belli on a defender (read only)
    // The demo product (ck3demo/mod/ck3demo/): reachable ONLY when the game runs
    // with CK3_BRIDGE_DEMO=1 (demo_mode.h; do_script_action refuses demo_mode_off
    // otherwise). The actor is a mind (never the player); the player is never a
    // parameter: the bridge resolves him from the game's own player id.
    kDemoMark,       // the mind marker on (variable, persona, modifier) or off, on the actor
    kDemoLetter,     // a letter from the actor to the player: two runtime keys, the first free slot (or `slot`)
    kDemoToast,      // a toast on the player, the actor's portrait: "a courier has arrived", or the runtime key
                     // named as title_key (the pace guard's line, ck3demo/director/hold.py)
    kDemoHerald,     // the herald event on the player: one runtime key (the cast, the end date)
    kDemoVerdict,    // the verdict event on the player: two runtime keys
    kDemoPact,       // a mind's typed terms put before the player (ck3demo.40: accept or refuse in the game)
    kDemoBook,       // the in-game Chronicle's counts on the player (pages, letters) and the actor's note index
    kDemoFlag,       // one ck3demo_flag_* character flag on the player, set or cleared: what the director knows, for the mod's triggers
    kDemoLocProbe,   // info_log = <runtime key> between <token>_BEGIN / _END (the reload oracle)
    kDemoSeatPlayer, // the human is moved onto the holder of a named title (a start save, no lobby click):
                     // the game's own set_player_character, run in the CURRENT player's scope
    kDemoLetterText, // NATIVE, not a script: a letter's words into the engine's per-character text store on
                     // the player (CCharacter::SetLocalizedText under the game-state guard; demo_text_store.h).
                     // compose() refuses it (native_template): it can never become script.
    kDeclareCheck,   // kDeclareWar's questions and marks with nothing declared (read only)
    kOwnStanding,    // what the actor is that gives an AI ruler terms a player lacks: read only
    kWarCheck,       // kDeclareWar's guard asked of several wars on one defender, nothing declared (read only)
    kSchemeWindow,   // what a player's window shows before befriend, court and seduce (scheme_window.h; read only)
#ifdef CK3_BRIDGE_DEBUG_VERBS
    kTestFact,       // a fact a live test puts into its throwaway world (test_facts.h)
#endif
};

struct TemplateName { const char* name; Template t; };

//: The enumerated set, by the name a caller sends. Nothing else is accepted.
inline constexpr TemplateName kTemplates[] = {
    {"declare_war", Template::kDeclareWar},
    {"gift", Template::kGift},
    {"sway", Template::kSway},
    {"council_task", Template::kCouncilTask},
    {"set_policy", Template::kSetPolicy},
    {"clear_policy", Template::kClearPolicy},
    {"proposal_seat", Template::kProposalSeat},
    {"proposal_policy", Template::kProposalPolicy},
    {"proposal_list", Template::kProposalList},
    {"proposal_answer", Template::kProposalAnswer},
    {"end_war", Template::kEndWar},
    {"gold_reserve", Template::kGoldReserve},
    {"activity", Template::kActivity},
    {"claim_price_facts", Template::kClaimPriceFacts},
    {"cb_prices", Template::kCbPrices},
    {"demo_mark", Template::kDemoMark},
    {"demo_letter", Template::kDemoLetter},
    {"demo_toast", Template::kDemoToast},
    {"demo_herald", Template::kDemoHerald},
    {"demo_verdict", Template::kDemoVerdict},
    {"demo_pact", Template::kDemoPact},
    {"demo_book", Template::kDemoBook},
    {"demo_flag", Template::kDemoFlag},
    {"demo_loc_probe", Template::kDemoLocProbe},
    {"demo_seat_player", Template::kDemoSeatPlayer},
    {"demo_letter_text", Template::kDemoLetterText},
    {"declare_check", Template::kDeclareCheck},
    {"war_check", Template::kWarCheck},
    {"own_standing", Template::kOwnStanding},
    {"scheme_window", Template::kSchemeWindow},     // unknown to a caller while no switch of reopened.h asks for it
#ifdef CK3_BRIDGE_DEBUG_VERBS
    {"test_fact", Template::kTestFact},             // the same
#endif
};

// ── the demo product's names (ck3demo/mod/ck3demo/) ─────────────────────────
// THE names live here once for the bridge; the mod's files use the same words
// and ck3demo/letters/test_mod.py reads this header and the mod and checks they
// agree (every variable, event id, modifier and loc key named below).
inline constexpr const char* kDemoMindVar = "ck3demo_mind";
inline constexpr const char* kDemoPersonaVar = "ck3demo_persona";
inline constexpr const char* kDemoMindModifier = "ck3demo_mind_modifier";
//: A runtime localization key: the prefix, then at least one of [a-z0-9_]. Only
//: keys ck3demo/letters/ writes into the runtime file can be named, and a key can
//: never close a block, open a string or name a vanilla key.
inline constexpr const char* kDemoRtPrefix = "ck3demo_rt_";
//: Letter slots on the player: ck3demo_ls_<n> (sender), ck3demo_lt_<n> (flag:
//: title key), ck3demo_lb_<n> (flag: body key); event ck3demo.1<n>. The event's
//: `after` frees the slot; all slots full is a refusal (WHY_QUEUE_FULL).
inline constexpr int kDemoLetterSlots = 4;
//: Days a slot's / the herald's / the verdict's variables live (a window never
//: answered does not hold a slot forever).
inline constexpr int kDemoVarDays = 60;
inline constexpr const char* kDemoHeraldEvent = "ck3demo.1";
inline constexpr const char* kDemoVerdictEvent = "ck3demo.30";
inline constexpr const char* kDemoPactEvent = "ck3demo.40";
//: the longest truce a pact may swear (the mod's ck3demo_pact_truce_effect spells out 1..this)
inline constexpr int kDemoPactMaxTruceYears = 10;
//: demo_verdict offer=true: the ruined player's window (events/ck3demo_ruin_events.txt), the verdict's
//: variables and two options, end here (call_verdict) or fight on (fight_on), each an envoy line.
inline constexpr const char* kDemoRuinOfferEvent = "ck3demo.50";
//: demo_letter_text's slot for the chronicler's account shown INSIDE the verdict window (demo_verdict
//: epilogue=true sets ck3demo_verdict_epilogue; ck3demo.30 reads ck3demo_l4_body). Not a letter slot:
//: demo_letter never takes it.
inline constexpr int kDemoEpilogueSlot = kDemoLetterSlots;
inline constexpr const char* kDemoToastTitle = "ck3demo_toast_courier";
inline constexpr const char* kDemoToastType = "event_toast_effect_neutral";
inline constexpr const char* kDemoModEnabledLine = "ck3demo|mod/ck3demo.mod|Enabled";
//: demo_letter_text: the text store's keys on the player, kDemoTextKeyPrefix +
//: <slot> + "_title" / "_body" (ck3demo_l0_title ... ck3demo_l3_body); the mod's
//: letter events read them ([ROOT.Char.GetLocalizedText( 'ck3demo_l0_body' )])
//: and remove them in `after` (remove_localized_text), which frees the slot.
inline constexpr const char* kDemoTextKeyPrefix = "ck3demo_l";
//: A stored text's cap in UTF-8 bytes (title and body each).
inline constexpr std::size_t kDemoLetterTextCap = 600;
//: The ASCII a stored text may never hold (ck3demo/letters/sanitize.py FORBIDDEN
//: is a superset: test_letters.py checks it): data-function brackets, the $key$
//: and #style# markers, the double quote, the backslash escape, the @icon! and
//: the braces. Control characters, C1, line/paragraph separators, bidi and other
//: format characters, private use, U+00A7 and U+00A3 are refused by code point
//: (is_demo_letter_text).
inline constexpr const char* kDemoTextForbiddenAscii = "[]$#\"\\@{}";
//: The handshake's `demo_capabilities` (ipc_server.cpp): the demo verbs this
//: build has beyond the script templates. ck3demo/letters/post.py refuses
//: letters = "game" unless "demo_letter_text" is listed.
//: demo_player_unlanded: the player who holds no title script resolves (a landless adventurer's camp,
//: or nothing) is still addressed (random_player: the one human); demo_verdict_offer / demo_verdict_epilogue:
//: demo_verdict's offer and epilogue parameters (ck3demo/letters/post.py sends them only when listed); demo_book: the in-game Chronicle (below).
//: PER PLATFORM: the list says what THIS build has shown it can do. demo_letter_text (and demo_book, whose words are
//: demo_letter_text's lines) calls the engine's text store: on Linux at demo_text_store.h kPins, on Windows through
//: localized_text_win.h. On Windows 1.21.2 both ran in the game (stored, read back, shown in a window with accents);
//: on Windows 1.18 the calls are tested on the pinned binary's own functions, never in a running game: not listed.
inline constexpr const char* kDemoCapabilitiesJsonLinux = "[\"demo_letter_text\",\"demo_pact\",\"demo_player_unlanded\",\"demo_verdict_offer\",\"demo_verdict_epilogue\",\"demo_book\",\"demo_flag\"]";
inline constexpr const char* kDemoCapabilitiesJsonWindows = "[\"demo_pact\",\"demo_player_unlanded\",\"demo_verdict_offer\",\"demo_verdict_epilogue\",\"demo_flag\"]";
#if defined(_WIN32) && !defined(CK3_TARGET_1_21_2)
inline constexpr const char* kDemoCapabilitiesJson = kDemoCapabilitiesJsonWindows;
#else
inline constexpr const char* kDemoCapabilitiesJson = kDemoCapabilitiesJsonLinux;
#endif
//: The in-game Chronicle (ck3demo/book/layout.py is the Python reader of these numbers; ck3demo/book/test_book.py
//: checks the two agree, and the mod's book events read the keys). demo_letter_text with `line` = n (instead of a
//: `slot`) stores ONE text under kDemoBookKeyPrefix + n on the player (ck3demo_b0 ... ck3demo_b95), always
//: overwriting: the director owns every line and rewrites it when the story changes. demo_book sets the counts
//: the book's events page by: ck3demo_book_pages (story pages written, 1..kDemoBookPagesMax) and
//: ck3demo_book_letters (0..kDemoBookLettersMax) on the player, and ck3demo_note_ix (the mind's note block,
//: 0..kDemoBookNotesMax-1; -1 removes it: no note to copy) on the actor.
inline constexpr int kDemoBookLines = 96;
inline constexpr const char* kDemoBookKeyPrefix = "ck3demo_b";
inline constexpr int kDemoBookPagesMax = 6;
inline constexpr int kDemoBookLettersMax = 12;
inline constexpr int kDemoBookNotesMax = 4;

inline bool is_demo_template(Template t) {
    switch (t) {
    case Template::kDemoMark: case Template::kDemoLetter: case Template::kDemoToast:
    case Template::kDemoHerald: case Template::kDemoVerdict: case Template::kDemoLocProbe:
    case Template::kDemoPact: case Template::kDemoBook: case Template::kDemoFlag:
    case Template::kDemoSeatPlayer: case Template::kDemoLetterText:
        return true;
    default:
        return false;
    }
}

//: The title demo_seat_player seats the human on: [a-z0-9_]+ with a c_/d_/k_/e_
//: tier prefix (a landed ruler's title; never a barony, a holy order or a
//: dynamic title), at most 96 characters.
inline bool is_demo_seat_title(std::string_view k) {
    if (k.size() < 3 || k.size() > 96 || k[1] != '_') return false;
    if (k[0] != 'c' && k[0] != 'd' && k[0] != 'k' && k[0] != 'e') return false;
    for (char c : k)
        if (!((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_')) return false;
    return true;
}

//: The per-session ownership rule (dispatch_router.cpp, the M1 choke point)
//: does not apply to a demo template in a demo game. Each one addresses its
//: actor through his title and guards him in the game's own script (never the
//: human: reject_player_actor, and the templates' is_ai checks), and the demo
//: director's link holds no claim: the minds' claims belong to their own
//: toolkit sessions, so an ownership check would refuse every letter
//: (owned_by_other). The observe-mode refusal still applies; outside a demo
//: game nothing changes (and do_script_action refuses the template anyway).
inline bool demo_actor_unowned_ok(bool demo_on, std::string_view action, std::string_view tname);

//: demo_flag's name: this prefix and 1..40 of [a-z0-9_]. The mod's own variables and flags have other names, so a
//: caller cannot reach them by it; the mod asks `has_character_flag = ck3demo_flag_<name>` of the player.
//: The game's validator logs a flag that only this template sets as "used but is never set": the mod needs an
//: add_character_flag of the same name of its own, in a used on_action, that never runs.
inline constexpr const char* kDemoFlagPrefix = "ck3demo_flag_";
inline constexpr size_t kDemoFlagNameMax = 40;
inline bool is_demo_flag(std::string_view k) {
    const std::string_view pre = kDemoFlagPrefix;
    if (k.size() <= pre.size() || k.size() > pre.size() + kDemoFlagNameMax || k.substr(0, pre.size()) != pre) return false;
    for (char c : k.substr(pre.size()))
        if (!((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_')) return false;
    return true;
}

//: A runtime key: kDemoRtPrefix + [a-z0-9_]+, at most 96 characters.
inline bool is_demo_rt_key(std::string_view k) {
    const std::string_view pre = kDemoRtPrefix;
    if (k.size() <= pre.size() || k.size() > 96 || k.substr(0, pre.size()) != pre) return false;
    for (char c : k)
        if (!((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_')) return false;
    return true;
}

//: demo_letter_text's key for a slot: ck3demo_l<slot>_title / ck3demo_l<slot>_body.
inline std::string demo_text_key(int slot, bool title) {
    return std::string(kDemoTextKeyPrefix) + std::to_string(slot) + (title ? "_title" : "_body");
}

//: demo_letter_text's key for a book line: ck3demo_b<line>.
inline std::string demo_book_key(int line) {
    return std::string(kDemoBookKeyPrefix) + std::to_string(line);
}

//: A text demo_letter_text may store: 1..kDemoLetterTextCap bytes of
//: well-formed UTF-8 (no overlong form, no surrogate, at most U+10FFFF), none of
//: kDemoTextForbiddenAscii, no C0/DEL/C1 control, no U+00A7 / U+00A3 (the old
//: colour code, the icon marker), no soft hyphen, no zero-width, bidi, line or
//: paragraph separator or other format character, no BOM, no private use, no
//: noncharacter. Python's sanitiser yields a subset of this (it also folds
//: whitespace and normalises); the bridge re-validates whatever arrives.
inline bool is_demo_letter_text(std::string_view s) {
    if (s.empty() || s.size() > kDemoLetterTextCap) return false;
    const std::string_view bad = kDemoTextForbiddenAscii;
    std::size_t i = 0;
    while (i < s.size()) {
        const unsigned char c = static_cast<unsigned char>(s[i]);
        std::uint32_t cp;
        std::size_t n;
        if (c < 0x80) { cp = c; n = 1; }
        else if (c >= 0xC2 && c <= 0xDF) { cp = c & 0x1F; n = 2; }
        else if (c >= 0xE0 && c <= 0xEF) { cp = c & 0x0F; n = 3; }
        else if (c >= 0xF0 && c <= 0xF4) { cp = c & 0x07; n = 4; }
        else return false;
        if (i + n > s.size()) return false;
        for (std::size_t j = 1; j < n; ++j) {
            const unsigned char d = static_cast<unsigned char>(s[i + j]);
            if ((d & 0xC0) != 0x80) return false;
            cp = (cp << 6) | (d & 0x3F);
        }
        if ((n == 3 && cp < 0x800) || (n == 4 && (cp < 0x10000 || cp > 0x10FFFF))) return false;  // overlong
        if (cp >= 0xD800 && cp <= 0xDFFF) return false;                                           // surrogate
        if (cp < 0x20 || (cp >= 0x7F && cp <= 0x9F)) return false;                                // controls
        if (cp < 0x80 && bad.find(static_cast<char>(cp)) != std::string_view::npos) return false;
        if (cp == 0xA7 || cp == 0xA3 || cp == 0xAD || cp == 0x061C || cp == 0x180E) return false;
        if ((cp >= 0x200B && cp <= 0x200F) || (cp >= 0x2028 && cp <= 0x202E) ||
            (cp >= 0x2060 && cp <= 0x206F) || cp == 0xFEFF || (cp >= 0xFFF9 && cp <= 0xFFFB)) return false;
        if ((cp >= 0xE000 && cp <= 0xF8FF) || cp >= 0xF0000) return false;                        // private use
        if ((cp & 0xFFFE) == 0xFFFE || (cp >= 0xFDD0 && cp <= 0xFDEF)) return false;              // nonchars
        if (cp >= 0xE0000 && cp <= 0xE007F) return false;                                         // tags
        i += n;
    }
    return true;
}

//: The terms of end_war, NAMED FROM THE ACTOR'S SIDE. The other
//: developer's mod once carried out "make the enemy surrender" as the ruler's
//: own surrender, so no word that can be read from either side is accepted
//: (surrender, victory, enforce_demands are refused, ck3agent/server
//: redesign.END_WAR_AMBIGUOUS). "" in Slots::peace_terms is the read-only form.
inline constexpr const char* kPeaceTerms[] = {"we_win", "white_peace", "we_yield"};
inline bool is_peace_terms(std::string_view t) {
    for (const char* x : kPeaceTerms)
        if (t == x) return true;
    return false;
}
//: The guards' thresholds (the peace window's rules, simplified): we_win needs
//: our side's war score at kWeWinScore, white_peace the enemy's below
//: kWhitePeaceEnemyBelow; we_yield is always open.
inline constexpr int kWeWinScore = 100;
inline constexpr int kWhitePeaceEnemyBelow = 25;
//: The war-score bands end_war reports (our side's score is >= each band it
//: logs): SCORE_GE_<n>, a negative n spelled M<n> (SCORE_GE_M25).
inline constexpr int kScoreBands[] = {100, 50, 25, 0, -25, -50, -100};

//: The reserve's bounds (whole gold) and the buckets gold is
//: moved from, in order. The effects are the game's own (binary script docs,
//: 1.18.3.1): `set_reserved_gold_maximum = X` ("the maximum (and also desired
//: value) for the 'reserved' gold AI budget ... saved up, even before the war
//: chest budget. It will not correct the current gold in that budget") and
//: `move_budget_gold = { gold = X from = Z to = Y }` ("will not move more than is
//: available in the source budget or what can fit in the target budget"), the
//: categories budget_war_chest, budget_reserved, budget_short_term, budget_long_term.
inline constexpr long long kReserveMax = 100000;
struct BudgetSource { const char* trigger; const char* category; };
inline constexpr BudgetSource kReserveSources[] = {
    {"short_term_gold", "budget_short_term"},
    {"long_term_gold", "budget_long_term"},
    {"war_chest_gold", "budget_war_chest"},
};

//: The activities a seat may put to its ruler's AI. An AI ruler hosts
//: an activity from the game's own monthly pass (AI.ToggleHostActivities): it
//: scores each activity type it may host (its is_shown / can_start, then
//: ai_will_do at least ACTIVITY_SCORE_THRESHOLD 20), takes the best, and hosts it
//: with a chance of that score in 100 (image 0x04da9f40, 0x04db1cd0). The game's
//: own effect `ai_attempt_to_host_activity = <type>` ("Force the AI to re-evaluate
//: the given activity type and see if they want to host it. This overrides the
//: ai_check_interval and activity cooldown") puts the type into the ruler's
//: forced set (image 0x04ec0960; it refuses a character the game's AI does not
//: run). Each gate below is the activity file's own AI condition, word for word
//: (common/activities/activity_types/<type>.txt is_shown / can_start, 1.18.3.1);
//: the gold condition (short_term_gold against the type's base price) is not here:
//: its price is a script value rooted at `root`, which in a console effect is not
//: the ruler (re_console_effect.md), so the caller prices it from its own reads.
struct ActivityType { const char* key; const char* word; const char* axis; bool build_focus; };
inline constexpr ActivityType kActivityTypes[] = {
    {"activity_feast", "FEAST", "ai_sociability", true},
    {"activity_hunt", "HUNT", "ai_boldness", true},
    {"activity_pilgrimage", "PILGRIMAGE", "ai_zeal", false},
};
//: (declarations refused ten months while the ruler was in a coronation the reply called "another
//: activity type"): every activity type of the game (common/activities/activity_types/), marked IN_T_<index> when the
//: ruler's involved_activity is of that type, so the refusal names it.
inline constexpr const char* kInvolvedActivityTypes[] = {
    "activity_camp_party", "activity_chariot_race", "activity_coronation", "activity_debate", "activity_feast",
    "activity_festival", "activity_funeral", "activity_gruesome_festival", "activity_roaming", "activity_hunt",
    "activity_imperial_examination", "activity_survey", "activity_local_examination", "activity_journey",
    "activity_pilgrimage", "activity_playdate", "activity_tournament", "activity_tour", "activity_adult_education",
    "activity_wedding", "activity_witch_ritual", "activity_carnival", "activity_ecumenical_council",
    "activity_investiture_council",
};
//: The game's own can_host_activity (which passes over a running cooldown), and what a player hosting it does not have: a
//: pilgrimage, and a feast's good food, at a quarter of the price in the godking story, a feast for nothing on a petitioner's
//: request.
inline std::string activity_guard(const ActivityType& a) {
    const std::string k = a.key;
    return "can_host_activity = " + k + " NOT = { is_activity_type_on_cooldown = " + k + " }" +
           (k == "activity_pilgrimage" ? " NOT = { has_variable = mandala_godking }"
            : k == "activity_feast"    ? " NOT = { has_variable = mandala_godking } NOT = { has_character_flag = feast_ai_override }" : "");
}
inline const ActivityType* activity_type(std::string_view k) {
    for (const auto& a : kActivityTypes)
        if (k == a.key) return &a;
    return nullptr;
}
//: The gates every type shares (is_shown's AI branch and can_start), each mark
//: written when the condition FAILS. A count is "throttled" by one AI value per
//: type (feast ai_sociability, hunt ai_boldness, pilgrimage ai_zeal >= 100).
struct ActivityGate { const char* word; const char* trigger; };
inline constexpr ActivityGate kActivityGates[] = {
    {"NOT_AI", "is_ai = no"},
    {"TIER_BARONY", "highest_held_title_tier <= tier_barony"},
    {"EARLY", "years_from_game_start < 3"},
    {"AT_WAR", "is_at_war = yes"},
    {"BUILD_FOCUS", "ai_should_focus_on_building_in_their_capital = yes"},
    {"CONQUEROR", "has_variable = conqueror"},
    {"UNCROWNED", "has_realm_law = uncrowned"},
    {"NOT_AVAILABLE_ADULT", "is_available_adult = no"},
    {"IN_ACTIVITY", "exists = involved_activity"},
    {"COUNT_TIER", "highest_held_title_tier = tier_county"},
};

//: ("your capital has a building slot to fill" named no slot; the seat built
//: at Athlone, which did not clear it): the game's ai_should_focus_on_building_in_their_capital
//: (common/scripted_triggers/00_ai_value_triggers.txt) reads capital_county.title_province, the capital
//: county's seat, and holds when ONE of these does. Each is written, word for word, when it holds; and
//: BF_SEAT_IS_CAPITAL when that province is the ruler's capital_province (the realm's capital barony).
struct BuildFocusBranch { const char* word; const char* trigger; };
inline constexpr BuildFocusBranch kBuildFocusBranches[] = {
    {"BF_FREE_SLOT", "scope:ck3a_bfp = { free_building_slots > 0 }"},
    {"BF_LEDGER", "culture = { has_innovation = innovation_ledger } scope:ck3a_bfp = { combined_building_level <= 4 }"},
    {"BF_BALIFFS", "culture = { has_innovation = innovation_baliffs } scope:ck3a_bfp = { combined_building_level <= 6 }"},
    {"BF_GUILDS", "culture = { has_innovation = innovation_guilds } scope:ck3a_bfp = { combined_building_level <= 9 }"},
    {"BF_CRANES", "culture = { has_innovation = innovation_cranes } scope:ck3a_bfp = { combined_building_level <= 12 }"},
    {"BF_SEAT_IS_CAPITAL", "exists = capital_province capital_province = { this = scope:ck3a_bfp }"},
};

//: (a test run: the declare gate read 234.38 where the war cost
//: 312.5): claim_cb's legitimacy factor is the attacker's legitimacy FLAG
//: (common/casus_belli_types/00_claim.txt "LEGITIMACY AFFECTS COST": two multiply
//: blocks, one of each list), read here with the game's own trigger instead of
//: inferred from the legitimacy value and a culture era no read gives.
struct LegitimacyFlag { const char* flag; const char* word; };
inline constexpr LegitimacyFlag kLegitimacyUp[] = {
    {"massively_increased_claim_cb_cost", "LEGIT_X2_5"},
    {"very_increased_claim_cb_cost", "LEGIT_X2_0"},
    {"increased_claim_cb_cost", "LEGIT_X1_5"},
};
inline constexpr LegitimacyFlag kLegitimacyDown[] = {
    {"reduced_claim_cb_cost", "LEGIT_X0_5"},
    {"very_reduced_claim_cb_cost", "LEGIT_X0_25"},
    {"extra_reduced_claim_cb_cost", "LEGIT_X0_15"},
};

inline Template template_by_name(std::string_view n) {
    for (const auto& t : kTemplates)
        if (n == t.name) return t.t;
    return Template::kNone;
}

inline bool demo_actor_unowned_ok(bool demo_on, std::string_view action, std::string_view tname) {
    return demo_on && action == "script_action" && is_demo_template(template_by_name(tname));
}

//: The standing policies (the mod, ck3agent/policy_mod/). Each is one character
//: variable the mod's event reads; THE names live here and in the mod's events
//: file, and test_policy_mod.py checks the two agree.
struct PolicyName { const char* policy; const char* variable; };
inline constexpr PolicyName kPolicies[] = {
    {"join_liege_wars", "ck3agent_policy_join_liege_wars"},
    {"stay_out_of_liege_factions", "ck3agent_policy_no_liege_factions"},
};
inline constexpr const char* kPolicyArmedVar = "ck3agent_policy_armed";
//: The line the game writes to debug.log when it loads the mod enabled (the
//: probe's mod: "modprobe|mod/modprobe.mod|Enabled").
//: scripts/policy_mod.py ENABLED_LINE is the same string (test_policy_mod.py).
inline constexpr const char* kPolicyModEnabledLine =
    "ck3agent_policies|mod/ck3agent_policies.mod|Enabled";
inline constexpr const char* kPolicyEvent = "ck3agent_policy.1";

// ── the incoming-proposal queue ──────────────────────────────────
// THE NAMES live here once for the bridge; their mirrors are checked:
// scripts/proposal_overrides.py FIRST_SET (classes, kinds, families),
// scripts/proposal_mod.py (codes, words, the enabled line) and the mod's own
// files (test_proposal_mod.py reads all three).

struct ProposalClass { const char* name; const char* family; };
//: The classes a seat's answer policy is set on. call_to_war and peace hold
//: only if live rows show the offer is held a tick or more; a class
//: that cannot be held is removed by deleting its row here and its constant in
//: proposal_overrides.py.
inline constexpr ProposalClass kProposalClasses[] = {
    {"marriage", "resend"},
    {"alliance", "resend"},
    {"call_to_war", "join_war"},
    {"peace", "peace"},
    {"vassalage", "resend"},
};
struct ProposalKind { const char* kind; const char* cls; };
inline constexpr ProposalKind kProposalKinds[] = {
    {"arrange_marriage_interaction", "marriage"},
    {"negotiate_alliance_interaction", "alliance"},
    {"call_ally_interaction", "call_to_war"},
    {"end_war_attacker_victory_interaction", "peace"},
    {"end_war_attacker_white_peace_interaction", "peace"},
    {"end_war_attacker_defeat_interaction", "peace"},
    {"offer_vassalization_interaction", "vassalage"},
};
//: The mod's codes, by index (0 is no word). answer: the policy values and the
//: answers; by: who answered; void: why an offer could no longer be answered.
inline constexpr const char* kProposalAnswers[] = {"", "accept", "decline", "ask_me", "native"};
inline constexpr const char* kProposalBy[] = {"", "seat", "rule", "boundary", "lapse", "void", "classifier"};
inline constexpr const char* kProposalVoid[] = {"", "void_sender_dead", "void_subject_dead", "void_war_ended",
                                                "void_recipient_dead", "invalid_now"};
//: The outcomes of proposal_answer the mod writes (CK3AGENT_PROPOSAL_OUTCOME|<o>|<reason>).
inline constexpr const char* kProposalOutcomes[] = {"applied_accept", "applied_decline", "handed_back", "refused"};
//: The refusal reasons an outcome line may carry (beside the void reasons).
//: void_reason_unread: a void offer whose story kept no reason (voided before the
//: reason was kept); an answer to any other void offer names its void reason.
inline constexpr const char* kProposalOutcomeReasons[] = {"not_found", "already_resolved", "native_not_supported",
                                                          "void_sender_dead", "void_subject_dead", "void_war_ended",
                                                          "void_recipient_dead", "invalid_now", "void_reason_unread"};
inline constexpr const char* kProposalModEnabledLine =
    "ck3agent_proposals|mod/ck3agent_proposals.mod|Enabled";
inline constexpr const char* kProposalSeatVar = "ck3agent_proposal_seat";
inline constexpr int kProposalSeatDays = 400;
inline constexpr const char* kProposalAnswerVarPrefix = "ck3agent_proposal_answer_";
inline constexpr const char* kProposalStory = "ck3agent_proposal";
inline constexpr const char* kProposalWordPrefix = "CK3AGENT_PROPOSAL_";
//: The words query_script_log's proposal_lines mode returns.
inline constexpr const char* kProposalLogWords[] = {"CK3AGENT_PROPOSAL_HELD", "CK3AGENT_PROPOSAL_RESOLVED",
                                                    "CK3AGENT_PROPOSAL_VOID"};
//: proposal_seat's refusal when `on` is absent or not a JSON boolean.
inline constexpr const char* kProposalArgOn = "bad_on";

inline const char* proposal_family(std::string_view cls) {
    for (const auto& c : kProposalClasses)
        if (cls == c.name) return c.family;
    return nullptr;
}
template <size_t N>
inline int code_of(const char* const (&table)[N], std::string_view w) {
    if (w.empty()) return -1;
    for (size_t i = 1; i < N; ++i)
        if (w == table[i]) return static_cast<int>(i);
    return -1;
}
template <size_t N>
inline const char* word_of(const char* const (&table)[N], long long code) {
    return (code >= 1 && static_cast<size_t>(code) < N) ? table[code] : nullptr;
}
//: The argument checks, one place: the code to send, or -1 with WHY set.
inline int proposal_policy_answer(std::string_view a) { return code_of(kProposalAnswers, a); }
//: proposal_answer takes accept, decline or native (ask_me is a policy, not an answer).
inline int proposal_answer_code(std::string_view a) {
    const int c = code_of(kProposalAnswers, a);
    return (c == 1 || c == 2 || c == 4) ? c : -1;
}
//: A template call answers as the seat, at the boundary, or as the classifier;
//: rule, lapse and void are the game's own (the event, the story).
inline int proposal_by_code(std::string_view b) {
    const int c = code_of(kProposalBy, b);
    return (c == 1 || c == 3 || c == 6) ? c : -1;
}
inline bool proposal_id_ok(long long id) { return id >= 1 && id <= 100000000LL; }

//: A word query_script_log may count in debug.log: letters, digits and _|./-
//: (the policy mod's CK3AGENT_POLICY_* lines, the mod-enabled line).
inline bool is_count_word(std::string_view w) {
    if (w.empty() || w.size() > 96) return false;
    for (char c : w)
        if (!((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') ||
              c == '_' || c == '|' || c == '.' || c == '/' || c == '-'))
            return false;
    return true;
}

inline const char* policy_variable(std::string_view p) {
    for (const auto& x : kPolicies)
        if (p == x.policy) return x.variable;
    return nullptr;
}

//: A plain script identifier: lower-case letter first, then [a-z0-9_], at most
//: 96 characters. Keys (a CB name, a council task, a seat, a title key) must be
//: one, so a key can never close a block or open another one.
inline bool is_ident(std::string_view s) {
    if (s.empty() || s.size() > 96) return false;
    if (!(s[0] >= 'a' && s[0] <= 'z')) return false;
    for (char c : s)
        if (!((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_')) return false;
    return true;
}

//: The letters of a title's key: the game's own files name titles with capitals, hyphens and apostrophes too
//: (c_al-arid, d_SUM_palembang) and script takes them as they stand; none of these closes or opens a block.
inline bool is_title_ident(std::string_view s) {
    if (s.empty() || s.size() > 96 || !(s[0] >= 'a' && s[0] <= 'z')) return false;
    for (char c : s)
        if (!((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '_' || c == '-' || c == '\'')) return false;
    return true;
}

//: A title key script can resolve. A title the
//: game creates mid-run (a dynamic title: `x_script_846`, Domnall of Oriel's
//: primary duchy) has a key, but `title:x_script_846` is not a script link, so
//: `title:x_script_846.holder` was null and can_declare_war answered "defender was
//: null". A key script resolves is a de-jure title's: its tier prefix (b_ c_ d_
//: k_ e_ h_) and an identifier; anything else is never put into a reference.
inline bool is_script_title_key(std::string_view k) {
    if (!is_title_ident(k) || k.size() < 3 || k[1] != '_') return false;
    switch (k[0]) {
    case 'b': case 'c': case 'd': case 'k': case 'e': case 'h': return true;
    default: return false;
    }
}

//: The script reference of a character addressed through a title he holds.
inline std::string holder_ref(std::string_view title_key) {
    return "title:" + std::string(title_key) + ".holder";
}
inline std::string title_ref(std::string_view title_key) {
    return "title:" + std::string(title_key);
}
inline std::string province_ref(std::string_view county_key) {
    return "title:" + std::string(county_key) + ".title_province";
}

//: A claimant with no title of his own, a courtier: no reference names him, so the script finds him among the claimants of
//: the title the war is for, by his liege, sex and age, and only when exactly one of them fits (the bridge has checked that
//: the one is he). `age` is the years since his birth: the game's own number may be one off near a birthday (birth_date.h),
//: so one year each way passes. Not found, the scope stays unset and the guard refuses.
struct CourtClaimant { bool on = false; int age = 0; bool female = false; };
inline std::string court_claimant_scope(const std::string& title, const CourtClaimant& c, const std::string& A,
                                        const std::string& scope) {
    const std::string is = "is_ruler = no is_courtier_of = " + A + " age >= " + std::to_string(c.age - 1) +
                           " age <= " + std::to_string(c.age + 1) +
                           " is_female = " + (c.female ? "yes" : "no");
    return " " + title_ref(title) + " = { if = { limit = { any_claimant = { count = 1 " + is + " } }"
           " random_claimant = { limit = { " + is + " } save_scope_as = " + scope + " } } }";
}
//: The reference a claimant is written by: his title's holder, or the scope court_claimant_scope saves; "" for none.
inline std::string claimant_ref(const std::string& title_key, const CourtClaimant& c, const std::string& scope) {
    return c.on ? "scope:" + scope : title_key.empty() ? "" : holder_ref(title_key);
}

//: The slots a template is filled from. Every *_key is checked with is_ident;
//: refs are built by the functions above from checked keys, never taken from a
//: caller. `token` is the bridge's own (SACT_<n>), written to debug.log by the
//: guard's two branches so the outcome can be read back.
struct Slots {
    std::string actor_title;       // the actor's primary title key
    std::string target_title;      // the recipient / defender's primary title key
    std::string claimant_title;    // declare_war: the claimant's primary title key ("" = none)
    CourtClaimant court_claimant;  // or, with claimant_title "", the courtier whose claim on war_title it is
    std::string war_title;         // declare_war: the CB's target title key ("" = none)
    std::string cb;                // declare_war: the casus belli key
    std::string seat;              // council_task: the council position key (councillor_*)
    std::string task;              // council_task: the task type key
    std::string task_target_char;  // council_task: a character target's primary title key
    std::string task_target_county;// council_task: a county target's key (-> its province)
    std::string policy;            // set_policy / clear_policy
    std::string peace_terms;       // end_war: we_win | white_peace | we_yield, "" = read only
    bool enemy_landless = false;   // end_war: the enemy leader holds no title (a rebel):
                                   // the war is the ONE the actor leads against a landless leader
    std::string token;             // SACT_<n>
    // The proposal templates
    bool proposal_on = false;      // proposal_seat
    std::string proposal_class;    // proposal_policy
    int proposal_answer = 0;       // proposal_policy (1-4) / proposal_answer (1, 2, 4)
    int proposal_by = 0;           // proposal_answer (1, 3, 6)
    long long proposal_id = 0;     // proposal_answer
    // gold_reserve
    long long reserve_gold = -1;   // the reserved maximum, whole gold (0 = none: the reserve is released)
    bool reserve_move = false;     // also move the gold held now into the reserve
    // Activity
    std::string activity;          // an activity type of kActivityTypes; "" = the listing only
    bool activity_host = false;    // put `activity` to the actor's AI (ai_attempt_to_host_activity)
    bool activity_leave = false;   // Take the actor out of the activity he is a GUEST in
    // cb_prices
    struct War { std::string cb, title, claimant; bool offered = true; CourtClaimant court = {}; };   // title / claimant "" = none; cb "" = one that could not be named; offered: offered_wars.h
    std::vector<War> wars;               // war_check: the wars asked, in the request's order
    // the game takes the actor for a played ruler while this script runs (asked_as_played.h), so it asks and charges him
    // itself what kPlayerTerms and the conqueror's guard stand in for
    std::string scheme;                  // scheme_window: the interaction's key; test_fact: the fact's
    bool as_played = false;
    bool played_open = false;            // the acts asked as a played ruler's are switched on (reopened.h Act::Acts)
    std::vector<std::string> price_cbs;  // casus belli keys of kCbPrices (war_title / claimant_title as declare_war)
    // The demo templates. player_title is the bridge's own read of the human's
    // title (never a caller's); the keys are runtime keys (is_demo_rt_key).
    std::string player_title;      // demo_letter / demo_toast / demo_herald / demo_verdict
    bool player_unlanded = false;  // the player holds no title script resolves (player_title ""): he is addressed
                                   // as random_player, the one human of a single-player game (player_ref)
    bool demo_offer = false;       // demo_verdict: the ruined window (kDemoRuinOfferEvent), not the verdict's
    bool demo_epilogue = false;    // demo_verdict: the window also shows the account in kDemoEpilogueSlot
    bool demo_on = false;          // demo_mark: mark (true) or unmark; demo_flag: set or clear
    std::string demo_flag;         // demo_flag: the flag's whole name (is_demo_flag)
    std::string demo_title_key;    // demo_letter / demo_verdict: the title's runtime key
    std::string demo_body_key;     // demo_letter / demo_herald / demo_verdict / demo_loc_probe: the text's runtime key
    std::string demo_persona_key;  // demo_mark: optional persona line's runtime key ("" = none)
    std::string demo_seat_title;   // demo_seat_player: the title whose holder the human becomes (is_demo_seat_title)
    int demo_slot = -1;            // demo_letter: -1 the first free slot, 0..3 that slot only (WHY_SLOT_BUSY);
                                   // demo_letter_text: the slot whose keys are written (0..3, required)
    std::string demo_text_title;   // demo_letter_text: the words (is_demo_letter_text), never script
    std::string demo_text_body;
    bool demo_clear = false;       // demo_letter_text: remove the slot's words instead of storing
    bool demo_overwrite = false;   // demo_letter_text: store even when words are there (the caller has just
                                   // probed the slot free: a letter whose variables expired left them behind)
    int demo_pact_no = 0;          // demo_pact: the pact's number in the game, 1..9999
    int demo_truce_years = 0;      // demo_pact: 0 none, 1..kDemoPactMaxTruceYears
    int demo_gold = 0;             // demo_pact: -5000..5000, positive from the mind to the player (WHY_NO_GOLD
                                   // when the mind holds less than he would pay)
    bool demo_alliance = false;    // demo_pact
    int demo_peace = 0;            // demo_pact: 0 none (a war between them still ends in white peace), 1 white
                                   // peace, 2 the player yields (the mind wins), 3 the mind yields (the player wins)
    int demo_vassal = 0;           // demo_pact: 0 none, 1 the player swears fealty to the mind, 2 the mind to the player
    std::string demo_county;       // demo_pact: a county title key (c_...) that changes hands, "" none
    int demo_county_to = 0;        // demo_pact: 1 the mind cedes it to the player, 2 the player cedes it to the mind
    int demo_answer = 0;           // demo_pact: 0 his own terms, 1 he accepts the player's terms as offered,
                                   // 2 he answers the player's offer with terms of his own (the window says which)
    int demo_line = -1;            // demo_letter_text: a book line 0..kDemoBookLines-1 instead of a slot (-1: none)
    int demo_book_pages = -1;      // demo_book: 1..kDemoBookPagesMax
    int demo_book_letters = -1;    // demo_book: 0..kDemoBookLettersMax
    int demo_note_ix = -2;         // demo_book: -1 (no note) or 0..kDemoBookNotesMax-1
    bool demo_probe = false;       // demo_letter with a slot: only ask the game whether the slot is free
                                   // (SLOT_<n>_FREE + RAN, else WHY_SLOT_BUSY); nothing is set, nothing fired
};

struct Composed {
    bool ok = false;
    std::string script;
    std::string why;               // the refusal code when !ok
};

inline Composed refuse(const char* why) {
    Composed c; c.why = why; return c;
}

//: The player's script reference in the demo templates: through his title, or, when he holds none script
//: resolves (a landless adventurer, an unlanded heir), random_player. The demo is single-player; the bridge has already checked
//: the game names a player (no_player), and every template's first guard still refuses an AI (WHY_NOT_PLAYER).
inline constexpr const char* kPlayerUnlandedRef = "random_player";
inline std::string player_ref(const Slots& s) {
    return s.player_unlanded ? std::string(kPlayerUnlandedRef) : holder_ref(s.player_title);
}
//: The player slot is well formed: a script title key, or (unlanded) no key at all.
inline bool player_slot_ok(const Slots& s) {
    return s.player_unlanded ? s.player_title.empty() : is_script_title_key(s.player_title);
}

//: The debug.log lines the guard writes: <token>_RAN / <token>_REFUSED.
inline std::string ran_marker(const std::string& token) { return token + "_RAN"; }
//: The script effect every line of ours is written with. The game
//: drops every log message of a level once 100,000 of that level have been
//: logged in the session (a per-level counter, ck3::nlog::LEVEL_MSG_COUNTERS;
//: re/findings/re_log_level_cap.md). DEBUG is the game's busiest level (the
//: a recorded game's channel died at 1088.01.27 when it filled); INFO is near-unused by
//: the game (2 lines in a recorded game's 21 years), so our lines get their own
//: budget there. scripts/policy_mod.py and scripts/proposal_overrides.py write
//: the same effect (test_policy_mod.py / test_proposal_mod.py check it).
inline constexpr const char* kLogEffect = "info_log";
inline std::string log_line(const std::string& text) { return std::string(kLogEffect) + " = \"" + text + "\""; }
inline std::string refused_marker(const std::string& token) { return token + "_REFUSED"; }

//: The bridge's own token: SACT_<n>.
inline constexpr const char* kTokenPrefix = "SACT_";

inline bool token_ok(std::string_view t) {
    if (t.size() < 6 || t.size() > 32 || t.substr(0, 5) != kTokenPrefix) return false;
    for (char c : t.substr(5))
        if (!(c >= '0' && c <= '9')) return false;
    return true;
}

//: A declaration's price (a 1066 game: a vassalization declaration estimated 50 prestige took 125)
//: is its casus belli's own `cost` block, a script value of the war's scopes
//: (scope:attacker, scope:defender, scope:claimant, the list target_titles). No other read of the bridge tells one:
//: vassalization_cb is 125 a county of the defender's realm (00_vassalization.txt). The game's text is not in this library:
//: a row names the casus belli, its file and the SHA-256 of its prestige and piety value (comments removed, whitespace
//: folded, one line each) in the game version this library is built for. cb_price_file.h reads the block from the player's own
//: files, evaluated by the game in the cb_prices template and in
//: declare_war's refused branch. test_declaration_price_and_strength.py checks every row against the install's files. The set: every
//: casus belli the evidence's cbs / plan_war rows offered (claim_cb, county_conquest_cb,
//: county_struggle_cb, ducal_conquest_cb, fp2_border_raid, individual_county_de_jure_cb,
//: make_tributary_cb, vassalization_cb) and their siblings (duchy conquest and de jure, tribal
//: subjugation, the three religious wars). needs_title: the value reads target_titles or the claimant.
struct CbPrice { const char* cb; const char* file; const char* sha256; bool needs_title; };
inline constexpr const char* kCbFolder = "common/casus_belli_types/";
//: A row's two values as the player's files have them; known: they are the row's.
struct CbPriceText { bool known = false; std::string prestige, piety; };
//: Where they come from: the bridge sets its reader of the game's files (action_handlers.cpp). None set: no price is known.
using PriceSource = CbPriceText (*)(const CbPrice&);
inline std::atomic<PriceSource> g_price_source{nullptr};
inline CbPriceText price_text(const CbPrice& row) {
    const PriceSource from = g_price_source.load(std::memory_order_acquire);
    return from ? from(row) : CbPriceText{};
}
// The rows of kCbPrices, and of kPlayedCbPrices: kPlayedCbs, priced only while their acts are open (Slots.played_open).
// scripts/gen_cb_prices.py writes both files from the game's.
#ifdef CK3_TARGET_1_21_2
#include "cb_prices_1_21_2.inc"
#else
#include "cb_prices_1_18_3_1.inc"
#endif
inline int cb_price_index(std::string_view k) {
    for (size_t i = 0; i < sizeof kCbPrices / sizeof kCbPrices[0]; ++i)
        if (k == kCbPrices[i].cb) return static_cast<int>(i);
    return -1;
}
// Its price row, or nullptr. Rows of kPlayedCbs only while they are open.
inline const CbPrice* cb_price_of(std::string_view k, bool played_open) {
    if (const int i = cb_price_index(k); i >= 0) return &kCbPrices[i];
    if (played_open)
        for (const CbPrice& p : kPlayedCbPrices)
            if (k == p.cb) return &p;
    return nullptr;
}
//: The variable a price is computed into (on the actor, removed before the script ends) and its
//: encoding as marks: <word>_NEG, <word>_OVER (2^18 or more: not encoded), <word>_I<k> for each bit k of
//: the whole part (17..0), <word>_F<k> for each bit of the fraction times 1024 (9..0), then <word>_SET.
inline constexpr const char* kPriceVar = "ck3a_cbp";
inline constexpr int kPriceIntBits = 18;
inline constexpr int kPriceFracBits = 10;
inline std::string price_marks(const std::string& token, const std::string& word) {
    const std::string v = std::string("var:") + kPriceVar, n = std::string("name = ") + kPriceVar;
    auto mark = [&](const std::string& m) { return log_line(token + "_" + word + "_" + m); };
    std::string o = " if = { limit = { " + v + " < 0 } " + mark("NEG") + " change_variable = { " + n +
                    " multiply = -1 } }";
    o += " if = { limit = { " + v + " >= " + std::to_string(1L << kPriceIntBits) + " } " + mark("OVER") +
         " set_variable = { " + n + " value = 0 } }";
    for (int k = kPriceIntBits - 1; k >= 0; --k) {
        const std::string b = std::to_string(1L << k);
        o += " if = { limit = { " + v + " >= " + b + " } " + mark("I" + std::to_string(k)) +
             " change_variable = { " + n + " subtract = " + b + " } }";
    }
    o += " change_variable = { " + n + " multiply = " + std::to_string(1L << kPriceFracBits) + " }";
    for (int k = kPriceFracBits - 1; k >= 0; --k) {
        const std::string b = std::to_string(1L << k);
        o += " if = { limit = { " + v + " >= " + b + " } " + mark("F" + std::to_string(k)) +
             " change_variable = { " + n + " subtract = " + b + " } }";
    }
    return o + " " + mark("SET");
}
//: The scopes a cost block reads, saved in the actor's scope: attacker (the actor), defender, claimant
//: (the claimant, else the actor) and the list target_titles (the war's title, when given).
inline std::string price_scopes(const std::string& D, const std::string& C, const std::string& title) {
    std::string o = " save_scope_as = attacker " + D + " = { save_scope_as = defender }";
    o += C.empty() ? " save_scope_as = claimant" : " " + C + " = { save_scope_as = claimant }";
    if (!title.empty()) o += " " + title + " = { add_to_temporary_list = target_titles }";
    return o;
}
//: One casus belli's price into marks <word>P_* (prestige) and <word>Q_* (piety); with `why`, the
//: refused branch's reading first: <token>_WHY_PRESTIGE_BELOW_COST / _WHY_PIETY_BELOW_COST.
inline std::string price_block(const CbPriceText& p, const std::string& token, const std::string& word, bool why) {
    std::string o;
    const char* cur[2][3] = {{p.prestige.c_str(), "P", "prestige"}, {p.piety.c_str(), "Q", "piety"}};
    for (auto& c : cur) {
        if (!c[0] || !c[0][0]) continue;
        // The console words a script before it runs it, with no variable set: every read of the price then wrote three
        // lines into the game's error.log (7,740 readings in two game years). Asked once here, none is worded.
        o += std::string(" set_variable = { name = ") + kPriceVar + " value = " + c[0] + " } if = { limit = { has_variable = " +
             kPriceVar + " }";
        if (why)
            o += std::string(" if = { limit = { ") + c[2] + " < var:" + kPriceVar + " } " +
                 log_line(token + "_WHY_" + (c[1][0] == 'P' ? "PRESTIGE" : "PIETY") + "_BELOW_COST") + " }";
        o += price_marks(token, word + c[1]) + " }";
    }
    return o + std::string(" remove_variable = ") + kPriceVar;
}

//: Ten claim declarations refused by
//: can_declare_war "without a word" while the casus-belli read passed. The refused
//: branch now asks the game, in the same script, each actor/defender condition of
//: declare_war_interaction's is_valid_showing_failures_only (common/character_
//: interactions/00_war.txt), each written as <token>_WHY_<WORD> when it FAILS. The
//: triggers are the file's own, word for word; `D` is the defender's reference. A
//: mark is the game's reading; no mark for a condition means it held (or that the
//: game's can_declare_war refused on something this list does not hold).
//: The rest of the interaction's script
//: conditions, so a refusal with no mark is the engine's own part:
//: the defender's side (`D = { ... }`, `A` the actor's reference), the culture-gated
//: alliance, a subjugation offer, a confederation, the liege's war.
struct WhyCheck { const char* word; const char* trigger; };
inline constexpr WhyCheck kDeclareWhy[] = {
    {"RAISED_ARMIES", "has_raised_armies = yes"},
    {"IN_DEBT", "is_in_debt = yes"},
#ifdef CK3_TARGET_1_21_2
    {"IN_ACTIVITY", "is_in_activity = yes"},
#else
    {"IN_ACTIVITY", "exists = involved_activity"},
#endif
    {"IMPRISONED", "is_imprisoned = yes"},
#ifdef CK3_TARGET_1_21_2
    {"INCAPABLE", "is_incapable = yes"},
#else
    {"INCAPABLE", "has_trait = incapable"},
#endif
    {"SWORN_PEACE", "has_character_flag = sworn_peace"},
    {"AT_WAR_WITH", "is_at_war_with = D"},
    {"ALLIED_IN_WAR", "is_allied_in_war = D"},
    {"TRUCE", "has_truce = D"},
    {"HIERARCHY", "NOT = { can_attack_in_hierarchy = D }"},
    {"NO_DISPLAY_CB", "NOT = { has_any_display_cb_on = D }"},
    {"PRESTIGE_BELOW_0", "prestige < 0"},
    // his wars cost a conqueror the game's AI runs nothing (99_casus_belli_values.txt), a player the full price
    {"CONQUEROR_PRICE", "has_variable = conqueror"},
    //
    {"ALLIED_NO_ATTACK", "culture = { has_cultural_parameter = cannot_attack_allies } is_allied_to = D"},
    {"SUBJUGATION_OFFER", "has_variable_list = subjugation_offer_under_consideration is_target_in_variable_list = { name = subjugation_offer_under_consideration target = D }"},
    {"LIEGE_AT_WAR", "liege ?= { is_at_war_with = D }"},
    {"CONFEDERATION", "is_confederation_member = yes D = { is_member_of_confederation = A.confederation }"},
    {"TARGET_HERDER", "D = { government_has_flag = government_is_herder }"},
    {"TARGET_TRIBUTARY", "D = { is_tributary_of_suzerain_or_above = A }"},
    {"TARGET_STRONG_HOOK", "D = { has_strong_hook = A }"},
    {"TARGET_YOUR_PRISONER", "D = { is_imprisoned = yes imprisoner = A }"},
    {"TARGET_NOT_PLAYABLE", "D = { is_playable_character = no }"},
    // the declaration's button takes a hook on the liege here (send_option `hook`), which start_war does not spend
    {"LIEGE_HOOK", "save_temporary_scope_as = actor D = { save_temporary_scope_as = recipient } "
                   "war_declarer_needs_hook_on_liege = yes"},
#ifdef CK3_TARGET_1_21_2
    // 1.21.2: free and chartered cities, the assembly of a republic, and the peace between Guelphs and Ghibellines
    // (a city's costs a strong hook on the liege, which the button spends and start_war does not: declare_guard refuses it)
    {"PROTECTED_CITY", "gdp_is_protected_city_war_target_trigger = { TARGET = D }"},
    {"ASSEMBLY_APPROVAL", "has_realm_law_flag = republic_war_approval_required "
                          "highest_liege_matching_rule:uses_assembly != D NOT = { has_variable = has_assembly_approval_declare_war }"},
    {"PARTY_REPOSE", "situation:guelph_ghibelline ?= { situation_current_phase = repose } OR = { "
                     "AND = { is_guelph_trigger = yes D = { is_ghibelline_trigger = yes } } "
                     "AND = { is_ghibelline_trigger = yes D = { is_guelph_trigger = yes } } }"},
    {"HRE_THEOCRACY", "exists = var:gg_ended_in_guelph_victory_no_hre_wars_on_theocratic_vassals this = title:e_hre.holder "
                      "D = { is_vassal_of = title:e_hre.holder government_has_flag = government_is_ecclesiastical }"},
    {"HRE_NORTH_ITALY", "exists = var:gg_hre_no_cb_northern_italy this = title:e_hre.holder D = { primary_title = { "
                        "title_province = { geographical_region = gdp_guelph_ghibelline_northern_italy_region } } }"},
#endif
};

//: A trigger with its references filled: the word `D` (the defender) and `A` (the actor, also
//: as the head of a link such as `A.confederation`), whole words only.
inline std::string why_trigger(const char* trigger, const std::string& A, const std::string& D) {
    std::string out, w;
    auto flush = [&]() {
        if (w == "D") out += D;
        else if (w == "A") out += A;
        else if (w.size() > 2 && w[0] == 'A' && w[1] == '.') out += A + w.substr(1);
        else out += w;
        w.clear();
    };
    for (const char* p = trigger; *p; ++p) {
        if (*p == ' ') { flush(); out += ' '; }
        else w += *p;
    }
    flush();
    return out;
}

inline std::string declare_why_listing(const std::string& token, const std::string& D, const std::string& A,
                                       bool as_played) {
    std::string out;
    for (const auto& w : kDeclareWhy) {
        if (as_played && std::string_view(w.word) == "CONQUEROR_PRICE") continue;
        out += " if = { limit = { " + why_trigger(w.trigger, A, D) + " } " + log_line(token + "_WHY_" + w.word) + " }";
    }
    return out;
}

//: What a casus belli asks of a player and not of a ruler the game's AI runs (common/casus_belli_types/*.txt,
//: `is_ai = no`), and can_declare_war therefore passes over for the seat's ruler: asked here beside it, in the attacker's
//: scope (`D` the defender), so the war is the one a player could declare. WHY_<word> marks a refusal.
struct PlayerTerm { const char* cb; const char* word; const char* trigger; };
inline constexpr PlayerTerm kPlayerTerms[] = {
    {"vassalization_cb", "NOT_BORDERING", "any_neighboring_top_liege_realm_owner = { this = D }"},
    {"tribal_subjugation_cb", "NOT_BORDERING", "any_neighboring_top_liege_realm_owner = { this = D }"},
    {"excommunication_war", "NOT_BORDERING", "any_neighboring_top_liege_realm_owner = { this = D }"},
    {"flowery_war_cb", "NOT_BORDERING", "any_neighboring_top_liege_realm_owner = { this = D }"},
    // of a player below an emperor only
    {"dissolve_empire_war", "NOT_BORDERING",
     "OR = { highest_held_title_tier >= tier_empire any_neighboring_top_liege_realm_owner = { this = D } }"},
    // a landless adventurer pays ten times the claim's price (claim_cb_prestige_cost), the AI's does not
    {"claim_cb", "LANDLESS_CLAIM", "NOT = { has_government = landless_adventurer_government }"},
    // an AI ruler in the godking story pays another price (is_story_godking_trigger)
    {"make_tributary_cb", "GODKING_PRICE", "NOT = { has_variable = mandala_godking }"},
    {"mandala_plunder_cb", "GODKING_PRICE", "NOT = { has_variable = mandala_godking }"},
    {"mandala_raze_capital_structure_cb", "GODKING_PRICE", "NOT = { has_variable = mandala_godking }"},
};
//: The casus belli refused outright: the game starts them for its AI's rulers only, or sells or eases them for those,
//: or asks in them who runs a ruler and they were not read closely (scripts/gen_ai_term_lists.py prints this table).
inline constexpr const char* kAiTermCbs[] = {
    "ep3_laamp_adventurer_county_invasion", "ep3_laamp_adventurer_duchy_invasion",
    "ep3_laamp_adventurer_empire_invasion", "ep3_laamp_adventurer_kingdom_invasion", "fp1_scandi_adventurer_conquest",
    "fp1_varangian_adventurer_conquest", "fp3_seljuk_invasion_cb", "fp3_zanj_rebellion_war", "imperial_expedition_cb",
    "legendary_adventure", "mongol_realm_invasion_war", "mpo_gok_onslaught_cb", "mpo_nomad_duchy_invasion_cb",
    "mpo_nomad_invasion_cb", "pam_challenge_hof_cb", "reclaim_relic_artifact_war",
    "reinstate_guelph_ghibelline_ruler_cb",
};
//: Of those, the ones freer or cheaper only when the war is judged and paid for. While these acts are open (Slots.played_open)
//: they are declared if the bridge has the ruler taken for a played one (Slots.as_played), and refused without that.
inline constexpr const char* kPlayedCbs[] = {
    "fp1_varangian_adventurer_conquest", "legendary_adventure", "imperial_expedition_cb", "reclaim_relic_artifact_war",
    "ep3_laamp_adventurer_county_invasion", "ep3_laamp_adventurer_duchy_invasion",
    "ep3_laamp_adventurer_kingdom_invasion", "ep3_laamp_adventurer_empire_invasion",
};
// Started by an event, a decision or a revolt only, never declared by anyone: their group says can_only_start_via_script
// (common/casus_belli_groups), or is the game's debug one.
inline constexpr const char* kScriptOnlyCbs[] = {
    "azariqa_rebellion_cb", "burgher_war", "ceremonial_claimant_faction_war", "claimant_faction_war",
    "crusading_claim_cb", "debug_artifact_war", "debug_war", "depose_war", "diarch_vassalisation_cb", "domination_cb",
    "ep3_hasan_assassin_war", "ep3_laamp_apprehend_adventurer_cb", "fp3_turkic_invasion_cb",
    "imperial_policy_faction_war", "independence_faction_war", "influence_war_cb", "japan_refused_ritsuryo_cb",
    "liberty_faction_war", "migration_cb", "mpo_great_war_of_defiance_cb", "nation_fracturing_faction_war",
    "nomadic_war", "norman_conquest_cb", "norwegian_invasion_cb", "peasant_war", "populist_war", "raiktor_claim_cb",
    "raiktor_conquest_cb", "refused_liege_demand_war", "remove_regent_cb", "replace_ceremonial_regent_faction_war",
    "restore_ceremonial_liege_faction_war", "sons_of_lothbrok_invasion_cb", "undirected_great_holy_war",
};
inline bool is_played_cb(std::string_view cb) {
    for (const char* x : kPlayedCbs)
        if (cb == x) return true;
    return false;
}
inline bool is_ai_term_cb(std::string_view cb) {
    for (const char* x : kAiTermCbs)
        if (cb == x) return true;
    for (const char* x : kScriptOnlyCbs)
        if (cb == x) return true;
    return false;
}
inline bool terms_closed(std::string_view cb, bool played_open) {
    return is_ai_term_cb(cb) && !(played_open && is_played_cb(cb));
}

// What the declaration's own button does once the war is declared (common/character_interactions/00_war.txt
// declare_war_interaction on_accept), which start_war alone leaves out: a war promised to a vassal is broken, a lover
// may leave, wars vassals wage against the same man end, a permission to declare is spent. Its toasts are left out.
inline std::string declared_war_effects(const std::string& defender) {
    return " save_scope_as = actor " + defender + " = { save_scope_as = recipient }"
           " if = { limit = { exists = var:promised_war var:promised_war = { is_alive = yes this != scope:recipient } }"
           " trigger_event = { id = vassal.2610 days = { 7 10 } } }"
           " if = { limit = { has_relation_lover = scope:recipient NOT = { has_relation_rival = scope:recipient }"
           " any_character_war = { casus_belli = { primary_attacker = scope:actor primary_defender = scope:recipient"
           " any_target_title = { } } } } scope:recipient = { trigger_event = { id = lover.0103 days = { 14 30 } } } }"
           " scope:recipient = { every_character_war = { limit = { primary_attacker = { is_ai = yes"
           " is_vassal_or_below_of = scope:actor } } primary_attacker = { trigger_event = war_event.1001 } } }"
           " if = { limit = { has_variable = admin_permission_to_declare_war }"
           " remove_variable = admin_permission_to_declare_war }"
#ifdef CK3_TARGET_1_21_2
           " if = { limit = { has_variable = has_assembly_approval_declare_war }"
           " remove_variable = has_assembly_approval_declare_war }"
#endif
        ;
}

//: What declare_war asks before it declares, as one condition: the game's can_declare_war of exactly this war, what the
//: casus belli asks of a player and not of a ruler the AI runs (not that `as_played`: the game asks it then), and that the war needs no hook on the ruler's liege, which the
//: button would spend. war_check asks the same. `claimant` is a reference (claimant_ref), "" for none.
inline std::string declare_guard(const std::string& cb, const std::string& claimant, const std::string& title,
                                 const std::string& A, const std::string& D, bool as_played) {
    std::string g = "can_declare_war = { defender = " + D + " casus_belli = " + cb;
    if (claimant.rfind("scope:", 0) == 0) g = "exists = " + claimant + " " + g;
    if (!claimant.empty()) g += " claimant = " + claimant;
    if (!title.empty()) g += " target_titles = { " + title_ref(title) + " }";
    g += " }";
    if (!as_played) {
        g += " NOT = { has_variable = conqueror }";
        for (const auto& pt : kPlayerTerms)
            if (cb == pt.cb) g += " " + why_trigger(pt.trigger, A, D);
    }
#ifdef CK3_TARGET_1_21_2
    g += " NOT = { gdp_is_protected_city_war_target_trigger = { TARGET = " + D + " } }";
#endif
    return g + " save_temporary_scope_as = actor " + D + " = { save_temporary_scope_as = recipient } war_declarer_needs_hook_on_liege = no";
}

inline Composed compose(Template t, const Slots& s) {
    if (!token_ok(s.token)) return refuse("bad_token");
    const std::string ran = log_line(ran_marker(s.token));
    const std::string refused = log_line(refused_marker(s.token));
    auto need = [](const std::string& k) { return is_ident(k); };
    // Every title slot becomes a title: reference (holder_ref / title_ref /
    // province_ref), so each must be a key script resolves.
    auto ref = [](const std::string& k) { return is_script_title_key(k); };
    Composed c;
    switch (t) {
    case Template::kDeclareCheck:
    case Template::kDeclareWar: {
        if (!ref(s.actor_title) || !ref(s.target_title)) return refuse("bad_character_ref");
        if (!need(s.cb)) return refuse("bad_cb_key");
        if (terms_closed(s.cb, s.played_open)) return refuse("cb_terms_for_ai");
        if (is_played_cb(s.cb) && !s.as_played) return refuse("asked_as_played_unavailable");
        if (!s.claimant_title.empty() && !ref(s.claimant_title)) return refuse("bad_claimant_ref");
        if (!s.war_title.empty() && !ref(s.war_title)) return refuse("bad_title_key");
        if (s.court_claimant.on && s.war_title.empty()) return refuse("bad_claimant_ref");
        const std::string A = holder_ref(s.actor_title), D = holder_ref(s.target_title);
        const std::string C = claimant_ref(s.claimant_title, s.court_claimant, "ck3a_claimant");
        std::string war_extra;
        if (!C.empty()) {
            war_extra += " claimant = " + C;
        }
        if (!s.war_title.empty()) {
            war_extra += " target_title = " + title_ref(s.war_title);
        }
        // (1087-1096: 36 refusals with none of the interaction's conditions failing):
        // the game's own probes of the casus belli's part, so a refusal says which part said no:
        // has_cb_on (the casus belli against him at all), and can_declare_war without the claimant
        // and without the title (each passing narrows it to the argument left out).
        std::string probes = " " + log_line(s.token + "_PROBED") + " if = { limit = { NOT = { has_cb_on = { target = " + D + " casus_belli = " + s.cb +
                             " } } } " + log_line(s.token + "_WHY_NO_CB_ON") + " }";
        probes += " if = { limit = { can_declare_war = { defender = " + D + " casus_belli = " + s.cb +
                  " } } " + log_line(s.token + "_PROBE_BARE_OK") + " }";
        if (!s.war_title.empty())
            probes += " if = { limit = { can_declare_war = { defender = " + D + " casus_belli = " + s.cb +
                      " target_titles = { " + title_ref(s.war_title) + " } } } " +
                      log_line(s.token + "_PROBE_TITLE_OK") + " }";
        // (1080.07: two vassalization declarations refused at 50.07 prestige, "which
        // no read names"; the price was 125 a county): the casus belli's own price, evaluated by the game in
        // the refused branch, against your prestige and piety (WHY_PRESTIGE_BELOW_COST) and as marks COST*
        const CbPrice* const price = cb_price_of(s.cb, s.played_open);
        if (price && (!price->needs_title || !s.war_title.empty())) {
            const CbPriceText cost = price_text(*price);
            probes += cost.known ? price_scopes(D, C, s.war_title.empty() ? "" : title_ref(s.war_title)) +
                                       price_block(cost, s.token, "COST", true)
                                 : " " + log_line(s.token + "_COST_UNKNOWN");
        }
        for (const auto& pt : kPlayerTerms) {
            if (s.cb != pt.cb) continue;
            const std::string trig = why_trigger(pt.trigger, A, D);
            probes += " if = { limit = { NOT = { " + trig + " } } " + log_line(s.token + "_WHY_" + pt.word) + " }";
        }
        if (s.court_claimant.on)
            probes += " if = { limit = { NOT = { exists = " + C + " } } " + log_line(s.token + "_WHY_CLAIMANT_NOT_FOUND") + " }";
        c.script = A + " = {" + (s.court_claimant.on ? court_claimant_scope(s.war_title, s.court_claimant, A, "ck3a_claimant") : "") +
                   " if = { limit = { " + declare_guard(s.cb, C, s.war_title, A, D, s.as_played) + " }" +
                   (t == Template::kDeclareCheck ? std::string() : " start_war = { cb = " + s.cb +
                   " target = " + D + war_extra + " }" + declared_war_effects(D)) + " " + ran + " } else = {" +
                   declare_why_listing(s.token, D, A, s.as_played) + probes + " " + refused + " } }";
        break;
    }
    case Template::kGift:
    case Template::kSway: {
        if (!ref(s.actor_title) || !ref(s.target_title)) return refuse("bad_character_ref");
        const char* itype = (t == Template::kGift) ? "gift_interaction" : "sway_interaction";
        // run_interaction checks the interaction's own validity and logs the
        // game's reason ("Interaction cannot be sent. Reason: ...") to error.log;
        // `accept` runs it only when the recipient's AI accepts. The marker says
        // the script ran, not that the interaction did: the read-back decides.
        c.script = std::string("run_interaction = { interaction = ") + itype + " actor = " +
                   holder_ref(s.actor_title) + " recipient = " + holder_ref(s.target_title) +
                   " execute_threshold = accept } " + ran;
        break;
    }
    case Template::kCouncilTask: {
        if (!ref(s.actor_title)) return refuse("bad_character_ref");
        if (!need(s.seat) || s.seat.rfind("councillor_", 0) != 0) return refuse("bad_seat_key");
        if (!need(s.task)) return refuse("bad_task_key");
        if (!s.task_target_char.empty() && !s.task_target_county.empty())
            return refuse("two_task_targets");
        std::string target;
        if (!s.task_target_char.empty()) {
            if (!ref(s.task_target_char)) return refuse("bad_character_ref");
            target = " target = " + holder_ref(s.task_target_char);
        } else if (!s.task_target_county.empty()) {
            if (!ref(s.task_target_county) || s.task_target_county.rfind("c_", 0) != 0)
                return refuse("bad_county_key");
            target = " target = " + province_ref(s.task_target_county);
        }
        const std::string seat = "cp:" + s.seat;
        c.script = holder_ref(s.actor_title) + " = { if = { limit = { exists = " + seat + " } " +
                   seat + " = { set_council_task = { task_type = " + s.task + target + " } } " +
                   ran + " } else = { " + refused + " } }";
        break;
    }
    case Template::kSetPolicy:
    case Template::kClearPolicy: {
        if (!ref(s.actor_title)) return refuse("bad_character_ref");
        const char* var = policy_variable(s.policy);
        if (!var) return refuse("unknown_policy");
        const std::string A = holder_ref(s.actor_title);
        if (t == Template::kSetPolicy) {
            // The variable first, then the mod's event, armed once per character:
            // the event re-arms itself every 3 days while any policy is set and
            // clears kPolicyArmedVar when none is (ck3agent/policy_mod/).
            c.script = A + " = { set_variable = { name = " + var + " value = 1 } if = { limit = { NOT = { has_variable = " +
                       kPolicyArmedVar + " } } set_variable = { name = " + kPolicyArmedVar +
                       " value = 1 } trigger_event = " + kPolicyEvent + " } if = { limit = { has_variable = " +
                       var + " } " + ran + " } else = { " + refused + " } }";
        } else {
            c.script = A + " = { remove_variable = " + var + " if = { limit = { has_variable = " + var +
                       " } " + refused + " } else = { " + ran + " } }";
        }
        break;
    }
    case Template::kProposalSeat: {
        if (!ref(s.actor_title)) return refuse("bad_character_ref");
        const std::string A = holder_ref(s.actor_title), v = kProposalSeatVar;
        // The marker is the only thing that makes the mod capture an offer to this
        // character; nothing else sets it (test_proposal_mod.py polarity row).
        if (s.proposal_on)
            c.script = A + " = { set_variable = { name = " + v + " value = 1 days = " +
                       std::to_string(kProposalSeatDays) + " } if = { limit = { has_variable = " + v +
                       " } " + ran + " } else = { " + refused + " } }";
        else
            c.script = A + " = { remove_variable = " + v + " if = { limit = { has_variable = " + v + " } " +
                       refused + " } else = { " + ran + " } }";
        break;
    }
    case Template::kProposalPolicy: {
        if (!ref(s.actor_title)) return refuse("bad_character_ref");
        if (!proposal_family(s.proposal_class)) return refuse("bad_class");
        if (!word_of(kProposalAnswers, s.proposal_answer)) return refuse("bad_answer");
        const std::string var = std::string(kProposalAnswerVarPrefix) + s.proposal_class;
        const std::string val = std::to_string(s.proposal_answer);
        c.script = holder_ref(s.actor_title) + " = { set_variable = { name = " + var + " value = " + val +
                   " } if = { limit = { has_variable = " + var + " var:" + var + " = " + val + " } " + ran +
                   " } else = { " + refused + " } }";
        break;
    }
    case Template::kProposalList:
    case Template::kProposalAnswer: {
        if (!ref(s.actor_title)) return refuse("bad_character_ref");
        const std::string begin = log_line(s.token + "_BEGIN");
        const std::string end = log_line(s.token + "_END");
        if (t == Template::kProposalList) {
            c.script = holder_ref(s.actor_title) + " = { " + begin + " every_owned_story = { limit = { story_type = " +
                       kProposalStory + " ck3agent_proposal_open_trigger = yes } "
                       "ck3agent_proposal_list_item_effect = yes } " + end + " " + ran + " }";
            break;
        }
        if (!proposal_id_ok(s.proposal_id)) return refuse("bad_proposal_id");
        if (s.proposal_answer != 1 && s.proposal_answer != 2 && s.proposal_answer != 4) return refuse("bad_answer");
        if (s.proposal_by != 1 && s.proposal_by != 3 && s.proposal_by != 6) return refuse("bad_by");
        c.script = holder_ref(s.actor_title) + " = { " + begin + " every_owned_story = { limit = { story_type = " +
                   kProposalStory + " var:ck3agent_proposal_id = " + std::to_string(s.proposal_id) +
                   " } save_scope_as = ck3a_found ck3agent_proposal_answer_effect = { ANSWER = " +
                   std::to_string(s.proposal_answer) + " BY = " + std::to_string(s.proposal_by) +
                   " } } if = { limit = { NOT = { exists = scope:ck3a_found } } " +
                   log_line(std::string(kProposalWordPrefix) + "OUTCOME|refused|not_found") + " } " + end + " " + ran + " }";
        break;
    }
    case Template::kEndWar: {
        // Inside the war scope: the war the actor and the target LEAD on
        // opposite sides. The listing (which terms are open, our score band)
        // is written to debug.log FIRST, so the reading stands beside the write
        // whatever the guard decides; then the guarded end_war. end_war runs
        // the casus belli's own outcome (attacker = the attacker wins); the
        // enemy is not asked.
        if (!ref(s.actor_title)) return refuse("bad_character_ref");
        if (s.enemy_landless ? !s.target_title.empty() : !ref(s.target_title)) return refuse("bad_character_ref");
        if (!s.peace_terms.empty() && !is_peace_terms(s.peace_terms)) return refuse("bad_peace_terms");
        // (1092.01.06: a populist rebel at +100 could not be named by a title):
        // a landless enemy leader is matched as `{ is_landed = no }`, and the war must be the only
        // one the actor leads against such a leader (AMBIGUOUS otherwise: nothing is ended)
        const std::string A = holder_ref(s.actor_title);
        const std::string E = s.enemy_landless ? std::string("{ is_landed = no }") : holder_ref(s.target_title);
        auto mark = [&](const std::string& m) { return log_line(s.token + "_" + m); };
        const std::string between = "OR = { AND = { primary_attacker = " + A + " primary_defender = " + E +
                                    " } AND = { primary_attacker = " + E + " primary_defender = " + A + " } }";
        auto side_score = [&](const std::string& who, const char* op, int v) {
            const std::string n = std::to_string(v);
            return "OR = { AND = { primary_attacker = " + who + " attacker_war_score " + op + " " + n +
                   " } AND = { primary_defender = " + who + " defender_war_score " + op + " " + n + " } }";
        };
        const std::string open_win = side_score(A, ">=", kWeWinScore);
        const std::string open_white = side_score(E, "<", kWhitePeaceEnemyBelow);
        std::string listing = mark("LEADS") + " if = { limit = { " + open_win + " } " + mark("OPEN_WE_WIN") +
                              " } if = { limit = { " + open_white + " } " + mark("OPEN_WHITE_PEACE") + " } " +
                              mark("OPEN_WE_YIELD");
        for (int v : kScoreBands) {
            const std::string band = v < 0 ? "M" + std::to_string(-v) : std::to_string(v);
            listing += " if = { limit = { " + side_score(A, ">=", v) + " } " + mark("SCORE_GE_" + band) + " }";
        }
        std::string act;
        if (s.peace_terms.empty()) {
            act = ran;                                   // read only: the listing is the answer
        } else {
            std::string open, end;
            if (s.peace_terms == "we_win") {
                open = open_win;
                end = "if = { limit = { primary_attacker = " + A + " } end_war = attacker } else = { end_war = defender }";
            } else if (s.peace_terms == "white_peace") {
                open = open_white;
                end = "end_war = white_peace";
            } else {                                     // we_yield: always open
                open = "always = yes";
                end = "if = { limit = { primary_attacker = " + A + " } end_war = defender } else = { end_war = attacker }";
            }
            act = "if = { limit = { any_character_war = { " + between + " " + open +
                  " } } random_character_war = { limit = { " + between + " " + open + " } " + end + " } " +
                  ran + " } else = { " + refused + " }";
            if (s.enemy_landless)
                act = "if = { limit = { any_character_war = { count >= 2 " + between + " } } " + mark("AMBIGUOUS") +
                      " " + refused + " } else = { " + act + " }";
        }
        // The game lets an AI attacker half again as strong as a conqueror win at any score, and a player not (00_war.txt,
        // end_war_attacker_victory_interaction auto_accept): said of any such war, so no victory is sent on those terms.
        const std::string folds = "if = { limit = { any_character_war = { primary_attacker = " + A + " primary_defender = " + E +
            " attacker_war_score < " + std::to_string(kWeWinScore) +
            (s.enemy_landless ? std::string(" primary_defender = { has_variable = conqueror }")
                              : " " + E + " = { has_variable = conqueror }") + " } } " + mark("CONQUEROR_FOLDS") + " } ";
        c.script = A + " = { " + folds + "if = { limit = { any_character_war = { " + between +
                   " } } random_character_war = { limit = { " + between + " } " + listing + " } " + act +
                   " } else = { " + mark("NO_WAR") + " " + refused + " } }";
        break;
    }
    case Template::kGoldReserve: {
        // The actor's own scope only. N = 0 releases the reserve: its gold back to
        // short term (the cap alone "will not correct the current gold").
        if (!ref(s.actor_title)) return refuse("bad_character_ref");
        if (s.reserve_gold < 0 || s.reserve_gold > kReserveMax) return refuse("bad_reserve_amount");
        const std::string n = std::to_string(s.reserve_gold);
        std::string body = "set_reserved_gold_maximum = " + n;
        if (s.reserve_gold == 0) {
            body += " if = { limit = { reserved_gold > 0 } move_budget_gold = { gold = reserved_gold "
                    "from = budget_reserved to = budget_short_term } }";
        } else if (s.reserve_move) {
            for (const auto& src : kReserveSources)
                body += std::string(" if = { limit = { ") + src.trigger + " > 0 } move_budget_gold = { gold = " +
                        src.trigger + " from = " + src.category + " to = budget_reserved } }";
            // The lesser physician costs an AI ruler nothing when his short-term gold is under the price (health.3001 b):
            // the price stays in it, so a reserve does not make him free
            body += " if = { limit = { short_term_gold < low_skill_court_physician_cost reserved_gold >= "
                    "low_skill_court_physician_cost } move_budget_gold = { gold = low_skill_court_physician_cost "
                    "from = budget_reserved to = budget_short_term } }";
        }
        c.script = holder_ref(s.actor_title) + " = { " + body + " " + ran + " }";
        break;
    }
    case Template::kActivity: {
        // The actor's own scope only. The listing (each failing gate, each type's
        // verdict by the game's can_host_activity, its cooldown and the count's
        // AI-value throttle, the activity he is in) is written FIRST, so it stands
        // beside the write whatever the guard decides; then, for a host call, the
        // type is put to his AI, guarded by can_host_activity.
        if (!ref(s.actor_title)) return refuse("bad_character_ref");
        const ActivityType* want = nullptr;
        if (!s.activity.empty()) {
            want = activity_type(s.activity);
            if (!want) return refuse("bad_activity");
        }
        if (s.activity_host && !want) return refuse("activity_required");
        if (s.activity_leave && (s.activity_host || want)) return refuse("leave_takes_no_activity");
        auto mark = [&](const std::string& m) { return log_line(s.token + "_" + m); };
        std::string body = "save_scope_as = ck3a_me";
        for (const auto& g : kActivityGates)
            body += std::string(" if = { limit = { ") + g.trigger + " } " + mark(g.word) + " }";
        // Which branch of the build-focus condition holds, at which province
        body += " if = { limit = { exists = capital_county } capital_county.title_province = { save_scope_as = ck3a_bfp }";
        for (const auto& b : kBuildFocusBranches)
            body += std::string(" if = { limit = { ") + b.trigger + " } " + mark(b.word) + " }";
        body += " }";
        for (const auto& a : kActivityTypes) {
            const std::string w = a.word;
            body += std::string(" if = { limit = { ") + activity_guard(a) + " } " + mark(w + "_CAN_HOST") + " }";
            body += std::string(" if = { limit = { is_activity_type_on_cooldown = ") + a.key + " } " +
                    mark(w + "_COOLDOWN") + " }";
            body += std::string(" if = { limit = { ") + a.axis + " < 100 } " + mark(w + "_AXIS_BELOW_100") + " }";
        }
        body += " if = { limit = { exists = involved_activity } involved_activity = {";
        for (const auto& a : kActivityTypes)
            body += std::string(" if = { limit = { has_activity_type = ") + a.key + " } " +
                    mark(std::string("IN_") + a.word) + " }";
        for (size_t i = 0; i < sizeof kInvolvedActivityTypes / sizeof kInvolvedActivityTypes[0]; ++i)
            body += std::string(" if = { limit = { has_activity_type = ") + kInvolvedActivityTypes[i] + " } " +
                    mark("IN_T_" + std::to_string(i)) + " }";
        body += " if = { limit = { activity_host = scope:ck3a_me } " + mark("HOSTING") + " } } }";
        std::string act;
        if (s.activity_host)
            act = std::string("if = { limit = { ") + activity_guard(*want) + " } ai_attempt_to_host_activity = " +
                  want->key + " " + ran + " } else = { " + refused + " }";
        else if (s.activity_leave)
            // A recorded game refused declarations involved_activity for nine turns while the ruler
            // was a guest at a coronation. This is the game's own way home for a guest, word for word
            // (events/activities/activity_system_events.txt activity_system.0400 "Go home":
            // remove_from_activity = involved_activity, return_home = yes). A host is refused: the
            // game ends a host's activity with invalidate_activity (prison_on_actions.txt), not this.
            act = "if = { limit = { exists = involved_activity NOT = { involved_activity.activity_host = scope:ck3a_me } } "
                  "remove_from_activity = involved_activity return_home = yes " + ran + " } else = { " + refused + " }";
        else
            act = ran;
        c.script = holder_ref(s.actor_title) + " = { " + body + " " + act + " }";
        break;
    }
    case Template::kClaimPriceFacts: {
        // The actor's own scope only, read only: the claim_cb price's legitimacy
        // flag (the two lists, each an if / else_if chain as 00_claim.txt), whether
        // he is an adult (CB_COST_ATTACKER_IS_CHILD x1.5), his sex and his faith's
        // gender doctrine (x0.75 / x1.25 against a ruler of his faith and the other sex).
        if (!ref(s.actor_title)) return refuse("bad_character_ref");
        auto mark = [&](const std::string& m) { return log_line(s.token + "_" + m); };
        auto chain = [&](const auto& list) {
            std::string out;
            bool first = true;
            for (const auto& f : list) {
                out += std::string(first ? " if" : " else_if") + " = { limit = { has_legitimacy_flag = " + f.flag +
                       " } " + mark(f.word) + " }";
                first = false;
            }
            return out;
        };
        std::string body = mark("READ") + chain(kLegitimacyUp) + chain(kLegitimacyDown) +
                           " if = { limit = { is_adult = no } " + mark("CHILD") + " }" +
                           " if = { limit = { is_male = yes } " + mark("MALE") + " }" +
                           " if = { limit = { faith = { has_doctrine = doctrine_gender_male_dominated } } " +
                           mark("FAITH_MALE_DOMINATED") + " } else_if = { limit = { faith = { has_doctrine = "
                           "doctrine_gender_female_dominated } } " + mark("FAITH_FEMALE_DOMINATED") + " }";
        c.script = holder_ref(s.actor_title) + " = { " + body + " " + ran + " }";
        break;
    }
    case Template::kOwnStanding: {
        // <token>_CONQUEROR / _KHAN, and READ when the script ran: to such a ruler, when its AI runs him, the game gives
        // yeses a player does not get (00_revoke_title_interaction.txt, 00_prison_interactions.txt).
        if (!ref(s.actor_title)) return refuse("bad_character_ref");
        c.script = holder_ref(s.actor_title) + " = { if = { limit = { has_variable = conqueror } " +
                   log_line(s.token + "_CONQUEROR") + " } if = { limit = { OR = { has_trait = greatest_of_khans"
                   " has_character_modifier = the_great_khan_modifier } } " + log_line(s.token + "_KHAN") + " } " +
                   log_line(s.token + "_READ") + " " + ran + " }";
        break;
    }
    case Template::kWarCheck: {
        // <token>_CONQUEROR: the ruler is one, whom the guard refuses every war (declare_guard).
        // <token>_W<j>_YES / _NO: whether the game passes the j-th war asked, by the declaration's own guard; no mark for
        // one that could not be named.
        if (!ref(s.actor_title) || !ref(s.target_title)) return refuse("bad_character_ref");
        if (s.wars.empty() || s.wars.size() > 12) return refuse("bad_war_list");
        const std::string A = holder_ref(s.actor_title), D = holder_ref(s.target_title);
        std::string body = " if = { limit = { has_variable = conqueror } " + log_line(s.token + "_CONQUEROR") + " }";
        for (size_t j = 0; j < s.wars.size(); ++j) {
            const auto& w = s.wars[j];
            if (w.cb.empty()) continue;
            if (!need(w.cb)) return refuse("bad_cb_key");
            if (!w.title.empty() && !ref(w.title)) return refuse("bad_title_key");
            if (!w.claimant.empty() && !ref(w.claimant)) return refuse("bad_claimant_ref");
            if (w.court.on && w.title.empty()) return refuse("bad_claimant_ref");
            const std::string m = s.token + "_W" + std::to_string(j), who = "ck3a_claimant_" + std::to_string(j);
            if (terms_closed(w.cb, s.as_played) || !w.offered) { body += " " + log_line(m + "_NO"); continue; }
            if (w.court.on) body += court_claimant_scope(w.title, w.court, A, who);
            body += " if = { limit = { " + declare_guard(w.cb, claimant_ref(w.claimant, w.court, who), w.title, A, D, s.as_played) + " } " + log_line(m + "_YES") +
                    " } else = { " + log_line(m + "_NO") + " }";
        }
        c.script = A + " = {" + body + " " + ran + " }";
        break;
    }
    case Template::kCbPrices: {
        // Read only: the price of declaring each named casus belli on the defender, the game's own cost
        // blocks evaluated in the war's scopes (kCbPrices), marked C<j> by the key's position j in the request;
        // a casus belli whose value reads target_titles with no title given writes <token>_C<j>_NOTITLE, one whose
        // block in the player's files is not this version's <token>_C<j>_UNKNOWN.
        // Every key must be a row of kCbPrices.
        if (!ref(s.actor_title) || !ref(s.target_title)) return refuse("bad_character_ref");
        if (!s.claimant_title.empty() && !ref(s.claimant_title)) return refuse("bad_claimant_ref");
        if (!s.war_title.empty() && !ref(s.war_title)) return refuse("bad_title_key");
        if (s.price_cbs.empty() || s.price_cbs.size() > 6) return refuse("bad_cb_list");
        if (s.court_claimant.on && s.war_title.empty()) return refuse("bad_claimant_ref");
        std::string body = (s.court_claimant.on ? court_claimant_scope(s.war_title, s.court_claimant,
                                                                       holder_ref(s.actor_title), "ck3a_claimant") : "") +
                           price_scopes(holder_ref(s.target_title),
                                        claimant_ref(s.claimant_title, s.court_claimant, "ck3a_claimant"),
                                        s.war_title.empty() ? "" : title_ref(s.war_title)) +
                           " " + log_line(s.token + "_READ");
        for (size_t j = 0; j < s.price_cbs.size(); ++j) {
            const CbPrice* const price = cb_price_of(s.price_cbs[j], s.played_open);
            const std::string w = "C" + std::to_string(j);   // the key's position in the request
            // what the casus belli asks of a player beside the price, as the declaration asks it: <token>_C<j>_WHY_<word>
            bool terms = false;
            for (const auto& pt : kPlayerTerms) {
                if (s.price_cbs[j] != pt.cb) continue;
                terms = true;
                body += " if = { limit = { NOT = { " + why_trigger(pt.trigger, holder_ref(s.actor_title), holder_ref(s.target_title)) +
                        " } } " + log_line(s.token + "_" + w + "_WHY_" + pt.word) + " }";
            }
            if (!price && !terms) return refuse("bad_cb_key");
            if (!price) continue;
            const bool no_title = price->needs_title && s.war_title.empty();
            const CbPriceText cost = no_title ? CbPriceText{} : price_text(*price);
            if (cost.known)
                body += price_block(cost, s.token, w, false);
            else
                body += " " + log_line(s.token + "_" + w + (no_title ? "_NOTITLE" : "_UNKNOWN"));
        }
        c.script = holder_ref(s.actor_title) + " = {" + body + " " + ran + " }";
        break;
    }
    case Template::kSchemeWindow: {
        // Read only. The target is no title's holder as a rule: the bridge names him while the script walks the living.
        if (!ref(s.actor_title)) return refuse("bad_character_ref");
        const scheme_window::Scheme* const w = scheme_window::scheme_of(s.scheme);
        if (!w) return refuse("bad_scheme");
        c.script = holder_ref(s.actor_title) + " = {" +
                   scheme_window::body(*w, [&](const std::string& m) { return log_line(s.token + "_" + m); }) + " " + ran + " }";
        break;
    }
#ifdef CK3_BRIDGE_DEBUG_VERBS
    case Template::kTestFact: {
        if (!ref(s.actor_title)) return refuse("bad_character_ref");
        const test_facts::Fact* const f = test_facts::fact_of(s.scheme.c_str());
        if (!f) return refuse("bad_fact");
        c.script = holder_ref(s.actor_title) + " = {" +
                   test_facts::body(*f, [&](const std::string& m) { return log_line(s.token + "_" + m); }) + " " + ran + " }";
        break;
    }
#endif
    // ── the demo templates (ck3demo/mod/ck3demo/; gated by demo_mode.h) ─────
    // Every one runs the game's own effects on two characters only: the actor
    // (a mind, addressed through his title) and the player (P, the bridge's own
    // read). A why-mark names the guard that refused: WHY_IS_PLAYER (the actor
    // is the human), WHY_NOT_PLAYER (P is not the human any more), WHY_NOT_MIND
    // (the sender carries no mind marker), WHY_QUEUE_FULL (every letter slot taken).
    case Template::kDemoMark: {
        if (!ref(s.actor_title)) return refuse("bad_character_ref");
        if (!s.demo_persona_key.empty() && !is_demo_rt_key(s.demo_persona_key)) return refuse("bad_runtime_key");
        if (!s.demo_on && !s.demo_persona_key.empty()) return refuse("unmark_takes_no_persona");
        auto mark = [&](const std::string& m) { return log_line(s.token + "_" + m); };
        const std::string v = kDemoMindVar, mod = kDemoMindModifier, pv = kDemoPersonaVar;
        if (s.demo_on) {
            std::string body = "set_variable = { name = " + v + " value = yes }";
            if (!s.demo_persona_key.empty())
                body += " set_variable = { name = " + pv + " value = flag:" + s.demo_persona_key + " }";
            body += " if = { limit = { NOT = { has_character_modifier = " + mod +
                    " } } add_character_modifier = { modifier = " + mod + " } }";
            c.script = holder_ref(s.actor_title) + " = { if = { limit = { is_ai = no } " + mark("WHY_IS_PLAYER") +
                       " " + refused + " } else = { " + body + " if = { limit = { has_variable = " + v +
                       " has_character_modifier = " + mod + " } " + ran + " } else = { " + refused + " } } }";
        } else {
            c.script = holder_ref(s.actor_title) + " = { remove_variable = " + v + " remove_variable = " + pv +
                       " remove_character_modifier = " + mod + " if = { limit = { OR = { has_variable = " + v +
                       " has_character_modifier = " + mod + " } } " + refused + " } else = { " + ran + " } }";
        }
        break;
    }
    case Template::kDemoLetter:
    case Template::kDemoToast:
    case Template::kDemoHerald:
    case Template::kDemoVerdict: {
        if (!ref(s.actor_title) || !player_slot_ok(s)) return refuse("bad_character_ref");
        if (!s.player_unlanded && s.actor_title == s.player_title) return refuse("sender_is_player");
        const bool need_title = t == Template::kDemoLetter || t == Template::kDemoVerdict;
        const bool need_body = t != Template::kDemoToast;
        // demo_toast MAY name a runtime key as its line (the pace guard's ck3demo_rt_pace_<i>); none: the courier
        const bool may_title = t == Template::kDemoToast;
        if (need_title ? !is_demo_rt_key(s.demo_title_key)
                       : !s.demo_title_key.empty() && !(may_title && is_demo_rt_key(s.demo_title_key)))
            return refuse("bad_runtime_key");
        if (need_body ? !is_demo_rt_key(s.demo_body_key) : !s.demo_body_key.empty())
            return refuse("bad_runtime_key");
        auto mark = [&](const std::string& m) { return log_line(s.token + "_" + m); };
        const std::string days = " days = " + std::to_string(kDemoVarDays) + " }";
        auto setv = [&](const std::string& name, const std::string& value) {
            return "set_variable = { name = " + name + " value = " + value + days;
        };
        // The guards every one shares, in order: P is the human; the sender is a mind.
        std::string guards = "if = { limit = { is_ai = yes } " + mark("WHY_NOT_PLAYER") + " " + refused +
                             " } else_if = { limit = { NOT = { scope:ck3demo_sender = { has_variable = " +
                             std::string(kDemoMindVar) + " } } } " + mark("WHY_NOT_MIND") + " " + refused + " }";
        if (t != Template::kDemoLetter && s.demo_slot != -1) return refuse("bad_slot");
        if (s.demo_probe && (t != Template::kDemoLetter || s.demo_slot < 0)) return refuse("bad_probe");
        if (t == Template::kDemoLetter && (s.demo_slot < -1 || s.demo_slot >= kDemoLetterSlots))
            return refuse("bad_slot");
        std::string act;
        if (t == Template::kDemoLetter && s.demo_probe) {
            // Read only: is the slot's sender variable absent (no letter holds the slot)?
            const std::string k = std::to_string(s.demo_slot);
            act = " else_if = { limit = { has_variable = ck3demo_ls_" + k + " } " + mark("WHY_SLOT_BUSY") + " " +
                  refused + " } else = { " + mark("SLOT_" + k + "_FREE") + " " + ran + " }";
        } else if (t == Template::kDemoLetter) {
            // demo_slot -1: the first free of the four; 0..3: that slot only (a
            // letter whose words demo_letter_text stored under that slot's keys).
            const int first = s.demo_slot < 0 ? 0 : s.demo_slot;
            const int last = s.demo_slot < 0 ? kDemoLetterSlots : s.demo_slot + 1;
            for (int n = first; n < last; ++n) {
                const std::string k = std::to_string(n);
                act += " else_if = { limit = { NOT = { has_variable = ck3demo_ls_" + k + " } } " +
                       setv("ck3demo_ls_" + k, "scope:ck3demo_sender") + " " +
                       setv("ck3demo_lt_" + k, "flag:" + s.demo_title_key) + " " +
                       setv("ck3demo_lb_" + k, "flag:" + s.demo_body_key) + " trigger_event = ck3demo.1" + k + " " +
                       mark("SLOT_" + k) + " " + ran + " }";
            }
            act += " else = { " + mark(s.demo_slot < 0 ? "WHY_QUEUE_FULL" : "WHY_SLOT_BUSY") + " " + refused + " }";
        } else if (t == Template::kDemoToast) {
            act = std::string(" else = { send_interface_toast = { type = ") + kDemoToastType + " title = " +
                  (s.demo_title_key.empty() ? std::string(kDemoToastTitle) : s.demo_title_key) +
                  " left_icon = scope:ck3demo_sender } " + ran + " }";
        } else if (t == Template::kDemoHerald) {
            act = " else = { " + setv("ck3demo_herald_mind", "scope:ck3demo_sender") + " " +
                  setv("ck3demo_herald_body", "flag:" + s.demo_body_key) + " trigger_event = " + kDemoHeraldEvent +
                  " " + ran + " }";
        } else {
            // offer: the ruined window (end here / fight on) instead of the verdict's; epilogue: the verdict
            // window also shows the account demo_letter_text stored in kDemoEpilogueSlot (never on an offer)
            if (s.demo_offer && s.demo_epilogue) return refuse("offer_takes_no_epilogue");
            act = " else = { " + setv("ck3demo_verdict_sender", "scope:ck3demo_sender") + " " +
                  setv("ck3demo_verdict_title", "flag:" + s.demo_title_key) + " " +
                  setv("ck3demo_verdict_body", "flag:" + s.demo_body_key) + " " +
                  (s.demo_epilogue ? setv("ck3demo_verdict_epilogue", "yes") + " "
                                   : std::string("remove_variable = ck3demo_verdict_epilogue ")) +
                  "trigger_event = " + (s.demo_offer ? kDemoRuinOfferEvent : kDemoVerdictEvent) + " " + ran + " }";
        }
        if (t != Template::kDemoVerdict && (s.demo_offer || s.demo_epilogue)) return refuse("bad_verdict_flag");
        c.script = holder_ref(s.actor_title) + " = { save_scope_as = ck3demo_sender } " +
                   player_ref(s) + " = { " + guards + act + " }";
        break;
    }
    case Template::kDemoPact: {
        // Typed terms before the player: variables on the player and the pact event. The mod's
        // event applies the terms when the player accepts (ck3demo.40) and prints the answer.
        if (!ref(s.actor_title) || !player_slot_ok(s)) return refuse("bad_character_ref");
        if (!s.player_unlanded && s.actor_title == s.player_title) return refuse("sender_is_player");
        if (s.demo_pact_no < 1 || s.demo_pact_no > 9999) return refuse("bad_pact_no");
        if (s.demo_truce_years < 0 || s.demo_truce_years > kDemoPactMaxTruceYears) return refuse("bad_truce_years");
        if (s.demo_gold < -5000 || s.demo_gold > 5000) return refuse("bad_gold");
        if (s.demo_peace < 0 || s.demo_peace > 3) return refuse("bad_peace");
        if (s.demo_vassal < 0 || s.demo_vassal > 2) return refuse("bad_vassal");
        if (s.demo_answer < 0 || s.demo_answer > 2) return refuse("bad_answer");
        if (!s.demo_county.empty() && (s.demo_county.rfind("c_", 0) != 0 || !is_script_title_key(s.demo_county)))
            return refuse("bad_county");
        if (s.demo_county.empty() != (s.demo_county_to == 0) || s.demo_county_to < 0 || s.demo_county_to > 2)
            return refuse("bad_county");
        if (s.demo_truce_years == 0 && s.demo_gold == 0 && !s.demo_alliance && s.demo_peace == 0 &&
            s.demo_vassal == 0 && s.demo_county.empty())
            return refuse("empty_pact");
        auto mark = [&](const std::string& m) { return log_line(s.token + "_" + m); };
        const std::string days = " days = " + std::to_string(kDemoVarDays) + " }";
        auto setv = [&](const std::string& name, const std::string& value) {
            return "set_variable = { name = " + name + " value = " + value + days;
        };
        const int g = s.demo_gold;
        // He cannot promise gold he does not have (WHY_NO_GOLD), nor a county the giver does not hold
        // (WHY_NOT_HOLDER); the window checks both again when the player accepts (ck3demo.40).
        const std::string gold_guard = g > 0 ? " else_if = { limit = { scope:ck3demo_sender = { gold < " +
                                                   std::to_string(g) + " } } " + mark("WHY_NO_GOLD") + " " +
                                                   refused + " }" : std::string();
        const std::string county_guard = s.demo_county.empty() ? std::string() :
            " else_if = { limit = { NOT = { exists = title:" + s.demo_county + ".holder } } " +
            mark("WHY_NOT_HOLDER") + " " + refused + " } else_if = { limit = { NOT = { title:" + s.demo_county +
            ".holder = " + (s.demo_county_to == 1 ? std::string("scope:ck3demo_sender") : std::string("this")) +
            " } } " + mark("WHY_NOT_HOLDER") + " " + refused + " }";
        c.script = holder_ref(s.actor_title) + " = { save_scope_as = ck3demo_sender } " +
                   player_ref(s) + " = { if = { limit = { is_ai = yes } " + mark("WHY_NOT_PLAYER") +
                   " " + refused + " } else_if = { limit = { NOT = { scope:ck3demo_sender = { has_variable = " +
                   std::string(kDemoMindVar) + " } } } " + mark("WHY_NOT_MIND") + " " + refused +
                   " } else_if = { limit = { has_variable = ck3demo_pact_from } " + mark("WHY_PACT_PENDING") + " " +
                   refused + " }" + gold_guard + county_guard + " else = { " +
                   setv("ck3demo_pact_from", "scope:ck3demo_sender") + " " +
                   setv("ck3demo_pact_no", std::to_string(s.demo_pact_no)) + " " +
                   setv("ck3demo_pact_truce", std::to_string(s.demo_truce_years)) + " " +
                   setv("ck3demo_pact_gold_in", std::to_string(g > 0 ? g : 0)) + " " +
                   setv("ck3demo_pact_gold_out", std::to_string(g < 0 ? -g : 0)) + " " +
                   setv("ck3demo_pact_alliance", s.demo_alliance ? "1" : "0") + " " +
                   setv("ck3demo_pact_peace", std::to_string(s.demo_peace)) + " " +
                   setv("ck3demo_pact_vassal", std::to_string(s.demo_vassal)) + " " +
                   setv("ck3demo_pact_answer", std::to_string(s.demo_answer)) + " " +
                   (s.demo_county.empty() ? std::string() :
                    setv("ck3demo_pact_county", "title:" + s.demo_county) + " " +
                    setv("ck3demo_pact_county_to", std::to_string(s.demo_county_to)) + " ") + "trigger_event = " +
                   kDemoPactEvent + " " + ran + " } }";
        break;
    }
    case Template::kDemoBook: {
        // The in-game Chronicle's counts: plain numbers on the player, the note block's index on the actor (a
        // mind). Nothing is fired: the player opens the book himself (a decision, an interaction). A landless
        // player still has his book (player_ref: random_player, as every demo template since np-landless).
        if (!ref(s.actor_title) || !player_slot_ok(s)) return refuse("bad_character_ref");
        if (!s.player_unlanded && s.actor_title == s.player_title) return refuse("sender_is_player");
        if (s.demo_book_pages < 1 || s.demo_book_pages > kDemoBookPagesMax ||
            s.demo_book_letters < 0 || s.demo_book_letters > kDemoBookLettersMax ||
            s.demo_note_ix < -1 || s.demo_note_ix >= kDemoBookNotesMax)
            return refuse("bad_book_counts");
        auto mark = [&](const std::string& m) { return log_line(s.token + "_" + m); };
        const std::string note = s.demo_note_ix < 0
            ? std::string("remove_variable = ck3demo_note_ix")
            : "set_variable = { name = ck3demo_note_ix value = " + std::to_string(s.demo_note_ix) + " }";
        c.script = holder_ref(s.actor_title) + " = { save_scope_as = ck3demo_sender } " +
                   player_ref(s) + " = { if = { limit = { is_ai = yes } " + mark("WHY_NOT_PLAYER") +
                   " " + refused + " } else_if = { limit = { NOT = { scope:ck3demo_sender = { has_variable = " +
                   std::string(kDemoMindVar) + " } } } " + mark("WHY_NOT_MIND") + " " + refused +
                   " } else = { set_variable = { name = ck3demo_book_pages value = " +
                   std::to_string(s.demo_book_pages) + " } set_variable = { name = ck3demo_book_letters value = " +
                   std::to_string(s.demo_book_letters) + " } scope:ck3demo_sender = { " + note + " } " + ran +
                   " } }";
        break;
    }
    case Template::kDemoFlag: {
        // One flag on the player and nothing else: no event, no price. What it means is the mod's to say in its own
        // window. FLAG_WAS_* is the state found, FLAG_IS_* the state left, both asked of the game in this script.
        if (!ref(s.actor_title) || !player_slot_ok(s)) return refuse("bad_character_ref");
        if (!s.player_unlanded && s.actor_title == s.player_title) return refuse("sender_is_player");
        if (!is_demo_flag(s.demo_flag)) return refuse("bad_demo_flag");
        auto mark = [&](const std::string& m) { return log_line(s.token + "_" + m); };
        const std::string has = "has_character_flag = " + s.demo_flag;
        const std::string act = s.demo_on ? "if = { limit = { NOT = { " + has + " } } add_character_flag = " + s.demo_flag + " }"
                                          : "if = { limit = { " + has + " } remove_character_flag = " + s.demo_flag + " }";
        auto told = [&](const char* w) {
            return "if = { limit = { " + has + " } " + mark(std::string("FLAG_") + w + "_ON") + " } else = { " +
                   mark(std::string("FLAG_") + w + "_OFF") + " }";
        };
        c.script = holder_ref(s.actor_title) + " = { save_scope_as = ck3demo_sender } " +
                   player_ref(s) + " = { if = { limit = { is_ai = yes } " + mark("WHY_NOT_PLAYER") +
                   " " + refused + " } else_if = { limit = { NOT = { scope:ck3demo_sender = { has_variable = " +
                   std::string(kDemoMindVar) + " } } } " + mark("WHY_NOT_MIND") + " " + refused +
                   " } else = { " + told("WAS") + " " + act + " " + told("IS") + " " + ran + " } }";
        break;
    }
    case Template::kDemoSeatPlayer: {
        // The human moves onto the title's holder. set_player_character runs in
        // the CURRENT player's scope, as vanilla runs it (game 1.18.3.1:
        // events/game_rule_events.txt game_rule.1142 option c, `is_ai = no` on
        // the root and `scope:elect = { is_ai = yes }`, then
        // `set_player_character = scope:elect`; also
        // events/historical_character_events.txt and common/on_action/death.txt).
        // Guards, in order: P is the human (WHY_NOT_PLAYER); the title has a
        // holder (WHY_NO_HOLDER); he is alive (WHY_DEAD); he is AI-controlled,
        // which also refuses P himself (WHY_NOT_AI). The actor is not in the
        // script: the caller's actor only satisfies do_script_action.
        if (!player_slot_ok(s)) return refuse("bad_character_ref");
        if (!is_demo_seat_title(s.demo_seat_title)) return refuse("bad_title_key");
        auto mark = [&](const std::string& m) { return log_line(s.token + "_" + m); };
        const std::string T = holder_ref(s.demo_seat_title);
        c.script = player_ref(s) + " = { if = { limit = { is_ai = yes } " + mark("WHY_NOT_PLAYER") +
                   " " + refused + " } else_if = { limit = { NOT = { exists = " + T + " } } " +
                   mark("WHY_NO_HOLDER") + " " + refused + " } else_if = { limit = { " + T +
                   " = { is_alive = no } } " + mark("WHY_DEAD") + " " + refused + " } else_if = { limit = { " + T +
                   " = { is_ai = no } } " + mark("WHY_NOT_AI") + " " + refused + " } else = { set_player_character = " +
                   T + " " + ran + " } }";
        break;
    }
    case Template::kDemoLetterText:
        // Native (demo_text_store.h): never a script, whatever its slots hold.
        return refuse("native_template");
    case Template::kDemoLocProbe: {
        // Read only: the game's own localization of a runtime key, written to
        // debug.log between the window markers. The resolved text there (not the
        // key) is the oracle that the file watcher has loaded the key. NOTHING CALLS
        // IT ANY MORE: the live reload it witnessed corrupts the game's heap. It
        // stays for a probe by hand.
        if (!ref(s.actor_title)) return refuse("bad_character_ref");
        if (!is_demo_rt_key(s.demo_body_key)) return refuse("bad_runtime_key");
        c.script = holder_ref(s.actor_title) + " = { " + log_line(s.token + "_BEGIN") + " info_log = " +
                   s.demo_body_key + " " + log_line(s.token + "_END") + " " + ran + " }";
        break;
    }
    default:
        return refuse("unknown_template");
    }
    c.ok = true;
    return c;
}

// ── reading the outcome back from the game's own logs ───────────────────────

enum class Marker : uint8_t { kUnseen = 0, kRan, kRefused };

//: Which of the token's two markers the debug.log text holds (the last wins).
inline Marker marker_in(std::string_view text, const std::string& token) {
    const std::string r = ran_marker(token), f = refused_marker(token);
    size_t pr = std::string::npos, pf = std::string::npos, p = 0;
    // Matched as a whole word, so SACT_1_RAN is not found inside SACT_11_RAN.
    auto find_word = [&](const std::string& w) {
        size_t last = std::string::npos;
        for (p = text.find(w); p != std::string::npos; p = text.find(w, p + 1)) {
            const size_t e = p + w.size();
            const bool start_ok = p == 0 || !(std::isalnum((unsigned char)text[p - 1]) || text[p - 1] == '_');
            const bool end_ok = e >= text.size() || !(std::isalnum((unsigned char)text[e]) || text[e] == '_');
            if (start_ok && end_ok) last = p;
        }
        return last;
    };
    pr = find_word(r);
    pf = find_word(f);
    if (pr == std::string::npos && pf == std::string::npos) return Marker::kUnseen;
    if (pf == std::string::npos) return Marker::kRan;
    if (pr == std::string::npos) return Marker::kRefused;
    return pr > pf ? Marker::kRan : Marker::kRefused;
}

//: Every other mark the token's script wrote (<token>_<WORD>,
//: WORD of [A-Z0-9_], not RAN / REFUSED), in first-seen order, each once.
//: end_war writes its reading this way (LEADS, OPEN_WE_WIN, SCORE_GE_50, ...).
inline std::vector<std::string> token_marks(std::string_view text, const std::string& token,
                                            size_t max_out = 1024) {
    std::vector<std::string> out;
    const std::string pre = token + "_";
    for (size_t p = text.find(pre); p != std::string_view::npos; p = text.find(pre, p + 1)) {
        if (p > 0 && (std::isalnum((unsigned char)text[p - 1]) || text[p - 1] == '_')) continue;
        size_t e = p + pre.size();
        while (e < text.size() && ((text[e] >= 'A' && text[e] <= 'Z') || (text[e] >= '0' && text[e] <= '9') ||
                                   text[e] == '_'))
            ++e;
        if (e < text.size() && (std::isalnum((unsigned char)text[e]))) continue;  // a lower-case tail: not ours
        std::string w(text.substr(p + pre.size(), e - p - pre.size()));
        if (w.empty() || w == "RAN" || w == "REFUSED") continue;
        bool seen = false;
        for (const auto& x : out) seen = seen || x == w;
        if (!seen && out.size() < max_out) out.push_back(w);
    }
    return out;
}

inline const char* marker_name(Marker m) {
    switch (m) {
    case Marker::kRan: return "ran";
    case Marker::kRefused: return "refused";
    default: return "unseen";
    }
}

//: The script-system errors in error.log text that belong to a console effect:
//: each "Script system error!" block whose "Script location: file: effect
//: console command" line closes it. Returns each block's "Error:" text (with its
//: continuation lines, joined by a space), in order. This is the game's own
//: reason for a refused run_interaction ("Interaction cannot be sent. Reason:
//: ... No target selected", a probe). Blocks from anything else (the game's
//: own scripts, a mod's event) are not ours and are skipped.
inline std::vector<std::string> console_effect_errors(std::string_view text, size_t max_out = 8) {
    std::vector<std::string> out;
    std::vector<std::string_view> lines;
    for (size_t s = 0; s <= text.size();) {
        size_t e = text.find('\n', s);
        if (e == std::string_view::npos) e = text.size();
        std::string_view l = text.substr(s, e - s);
        if (!l.empty() && l.back() == '\r') l.remove_suffix(1);
        lines.push_back(l);
        s = e + 1;
        if (e == text.size()) break;
    }
    auto trim = [](std::string_view v) {
        while (!v.empty() && (v.front() == ' ' || v.front() == '\t')) v.remove_prefix(1);
        while (!v.empty() && (v.back() == ' ' || v.back() == '\t')) v.remove_suffix(1);
        return v;
    };
    std::string cur;
    bool in_error = false;
    for (std::string_view l : lines) {
        std::string_view t = trim(l);
        if (t.find("Script system error!") != std::string_view::npos) {
            cur.clear(); in_error = false;
            continue;
        }
        if (t.rfind("Error:", 0) == 0) {
            cur = std::string(trim(t.substr(6)));
            in_error = true;
            continue;
        }
        if (t.rfind("Script location:", 0) == 0) {
            if (in_error && t.find("effect console command") != std::string_view::npos &&
                out.size() < max_out)
                out.push_back(cur);
            cur.clear(); in_error = false;
            continue;
        }
        if (in_error && !t.empty() && t.front() != '[') {
            if (!cur.empty()) cur += ' ';
            cur += std::string(t);
        } else if (!t.empty() && t.front() == '[') {
            in_error = false; cur.clear();
        }
    }
    return out;
}

// ── the proposal queue's lines ──────────────────────────────────
// The mod writes `CK3AGENT_PROPOSAL_<WORD>|f1|f2|...` (the effects file's
// header names every word and field); the game prefixes its own
// "[time][D][file:line]: file: ... line: N (ctx): ". Numbers are printed by
// localization data functions (ScriptValue|0, Character.GetID), so a field is
// read leniently for grouping commas and a ".000" tail, and anything else is
// unread (-1), never a guessed number.

inline std::vector<std::string_view> split_lines(std::string_view text) {
    std::vector<std::string_view> out;
    for (size_t s = 0; s < text.size();) {
        size_t e = text.find('\n', s);
        if (e == std::string_view::npos) e = text.size();
        std::string_view l = text.substr(s, e - s);
        if (!l.empty() && l.back() == '\r') l.remove_suffix(1);
        out.push_back(l);
        s = e + 1;
    }
    return out;
}

//: A number the game printed: digits with optional ',' / ' ' grouping and an
//: optional all-zero fraction. -1 when it is anything else.
inline long long loc_int(std::string_view f) {
    std::string d;
    size_t i = 0;
    while (i < f.size() && f[i] == ' ') ++i;
    for (; i < f.size(); ++i) {
        const char ch = f[i];
        if (ch >= '0' && ch <= '9') d += ch;
        else if (ch == ',' || ch == ' ') continue;
        else break;
    }
    if (i < f.size()) {
        if (f[i] != '.') return -1;
        for (++i; i < f.size(); ++i)
            if (f[i] != '0' && f[i] != ' ') return -1;
    }
    if (d.empty() || d.size() > 15) return -1;
    return std::stoll(d);
}

//: The `CK3AGENT_PROPOSAL_...` text of a debug.log line, split on '|'; empty
//: when the line holds none.
inline std::vector<std::string> proposal_parts(std::string_view line) {
    std::vector<std::string> parts;
    const size_t p = line.find(kProposalWordPrefix);
    if (p == std::string_view::npos) return parts;
    std::string_view t = line.substr(p);
    while (!t.empty() && (t.back() == ' ' || t.back() == '\t' || t.back() == '\r')) t.remove_suffix(1);
    size_t s = 0;
    for (;;) {
        const size_t e = t.find('|', s);
        parts.emplace_back(t.substr(s, e == std::string_view::npos ? std::string_view::npos : e - s));
        if (e == std::string_view::npos) break;
        s = e + 1;
    }
    return parts;
}

//: A date the mod printed as y.m.d (three loc_int fields): "Y.M.D", or "".
inline std::string proposal_date(std::string_view f) {
    long long v[3];
    size_t s = 0;
    for (int k = 0; k < 3; ++k) {
        size_t e = f.find('.', s);
        if (k < 2 && e == std::string_view::npos) return {};
        std::string_view piece = f.substr(s, (k < 2) ? e - s : std::string_view::npos);
        v[k] = loc_int(piece);
        if (v[k] < 0) return {};
        s = e + 1;
    }
    return std::to_string(v[0]) + "." + std::to_string(v[1]) + "." + std::to_string(v[2]);
}

//: One HELD / RESOLVED / VOID line as the contract's {word, fields[], date}.
//:   HELD      fields: id, kind, class, actor_id, recipient_id
//:   RESOLVED  fields: id, answer, by, rule, kind, class
//:             (rule = "class_policy:<class>=<answer>" when by is rule, else "")
//:   VOID      fields: id, reason, kind, class
//: A code the bridge does not know is kept as "unknown:<raw>", never dropped.
struct ProposalLogLine {
    std::string word;
    std::vector<std::string> fields;
    std::string date;
};
inline bool parse_proposal_log_line(std::string_view line, ProposalLogLine* out) {
    const auto p = proposal_parts(line);
    if (p.empty()) return false;
    auto num = [](const std::string& f) {
        const long long v = loc_int(f);
        return v < 0 ? "unread:" + f : std::to_string(v);
    };
    auto code = [](auto& table, const std::string& f) -> std::string {
        const char* w = word_of(table, loc_int(f));
        return w ? std::string(w) : "unknown:" + f;
    };
    ProposalLogLine r;
    r.word = p[0];
    if (r.word == "CK3AGENT_PROPOSAL_HELD" && p.size() == 7) {
        r.fields = {num(p[1]), p[2], p[3], num(p[4]), num(p[5])};
        r.date = proposal_date(p[6]);
    } else if (r.word == "CK3AGENT_PROPOSAL_RESOLVED" && p.size() == 7) {
        const std::string ans = code(kProposalAnswers, p[2]), by = code(kProposalBy, p[3]);
        r.fields = {num(p[1]), ans, by, by == "rule" ? "class_policy:" + p[5] + "=" + ans : "", p[4], p[5]};
        r.date = proposal_date(p[6]);
    } else if (r.word == "CK3AGENT_PROPOSAL_VOID" && p.size() == 6) {
        r.fields = {num(p[1]), code(kProposalVoid, p[2]), p[3], p[4]};
        r.date = proposal_date(p[5]);
    } else {
        return false;
    }
    *out = std::move(r);
    return true;
}

//: The lines a template call wrote between <token>_BEGIN and <token>_END
//: (whole-word markers; the last BEGIN wins). complete = both were seen.
struct ProposalWindow { bool begun = false, complete = false; std::vector<std::string> lines; };
inline ProposalWindow proposal_window(std::string_view text, const std::string& token) {
    const std::string b = token + "_BEGIN", e = token + "_END";
    auto ends_with_word = [](std::string_view l, const std::string& w) {
        size_t p = l.rfind(w);
        if (p == std::string_view::npos) return false;
        const size_t q = p + w.size();
        const bool start_ok = p == 0 || !(std::isalnum((unsigned char)l[p - 1]) || l[p - 1] == '_');
        const bool end_ok = q >= l.size() || !(std::isalnum((unsigned char)l[q]) || l[q] == '_');
        return start_ok && end_ok;
    };
    ProposalWindow w;
    for (std::string_view l : split_lines(text)) {
        if (ends_with_word(l, b)) { w = ProposalWindow{}; w.begun = true; continue; }
        if (!w.begun || w.complete) continue;
        if (ends_with_word(l, e)) { w.complete = true; continue; }
        if (l.find(kProposalWordPrefix) != std::string_view::npos) w.lines.emplace_back(l);
    }
    return w;
}

//: demo_loc_probe's reading: every line between <token>_BEGIN and <token>_END
//: (the last BEGIN wins), the game's own prefix kept. The key resolved when the
//: line carries the text, not the key (ck3demo/letters/post.py judges it: the
//: bridge does not know the text).
struct DemoWindow { bool begun = false, complete = false; std::vector<std::string> lines; };
inline DemoWindow demo_window(std::string_view text, const std::string& token) {
    const std::string b = token + "_BEGIN", e = token + "_END";
    auto has_word = [](std::string_view l, const std::string& w) {
        for (size_t p = l.find(w); p != std::string_view::npos; p = l.find(w, p + 1)) {
            const size_t q = p + w.size();
            const bool start_ok = p == 0 || !(std::isalnum((unsigned char)l[p - 1]) || l[p - 1] == '_');
            const bool end_ok = q >= l.size() || !(std::isalnum((unsigned char)l[q]) || l[q] == '_');
            if (start_ok && end_ok) return true;
        }
        return false;
    };
    DemoWindow w;
    for (std::string_view l : split_lines(text)) {
        if (has_word(l, b)) { w = DemoWindow{}; w.begun = true; continue; }
        if (!w.begun || w.complete) continue;
        if (has_word(l, e)) { w.complete = true; continue; }
        if (w.lines.size() < 16) w.lines.emplace_back(l.substr(0, 1024));
    }
    return w;
}

//: One item of proposal_list's reply. -1 = absent (secondaries) or unread.
struct ProposalItem {
    long long id = -1, actor_id = -1, recipient_id = -1, secondary_actor_id = -1, secondary_recipient_id = -1;
    long long age_days_min = -1;
    std::string kind, cls, war_name;
    bool has_war = false;
    std::vector<std::string> options;
};
//: The ITEM lines of a window and the lines that follow each (secondaries, the
//: war's name, the options). Lines before the first ITEM are not an item's.
inline std::vector<ProposalItem> proposal_items(const std::vector<std::string>& lines) {
    std::vector<ProposalItem> out;
    for (const auto& l : lines) {
        const auto p = proposal_parts(l);
        if (p.empty()) continue;
        if (p[0] == "CK3AGENT_PROPOSAL_ITEM" && p.size() == 7) {
            ProposalItem it;
            it.id = loc_int(p[1]);
            it.kind = p[2];
            it.cls = p[3];
            it.actor_id = loc_int(p[4]);
            it.recipient_id = loc_int(p[5]);
            const long long steps = loc_int(p[6]);
            it.age_days_min = steps < 0 ? -1 : steps * 10;
            out.push_back(std::move(it));
            continue;
        }
        if (out.empty() || p.size() != 2) continue;
        ProposalItem& it = out.back();
        if (p[0] == "CK3AGENT_PROPOSAL_ITEM_SECONDARY_ACTOR") it.secondary_actor_id = loc_int(p[1]);
        else if (p[0] == "CK3AGENT_PROPOSAL_ITEM_SECONDARY_RECIPIENT") it.secondary_recipient_id = loc_int(p[1]);
        else if (p[0] == "CK3AGENT_PROPOSAL_ITEM_WAR") { it.war_name = p[1]; it.has_war = true; }
        else if (p[0] == "CK3AGENT_PROPOSAL_ITEM_OPTION" && is_ident(p[1])) it.options.push_back(p[1]);
    }
    return out;
}

//: proposal_answer's outcome: the last OUTCOME line of the window.
struct ProposalOutcome { std::string outcome, reason; };
inline ProposalOutcome proposal_outcome(const std::vector<std::string>& lines) {
    ProposalOutcome o;
    for (const auto& l : lines) {
        const auto p = proposal_parts(l);
        if (p.size() == 3 && p[0] == "CK3AGENT_PROPOSAL_OUTCOME") {
            o.outcome = p[1];
            o.reason = p[2] == "none" ? "" : p[2];
        }
    }
    return o;
}

}  // namespace bridge::script_tpl
