// asked_as_played.h -- the seat's ruler asked as a played ruler, for one evaluation.
//
// The game takes the seat's ruler for one its AI plays (is_ai = yes). Some scripted conditions have
// a branch for such an actor only, and that branch reads what no player is shown of the target
// (common/schemes/scheme_types/befriend_scheme.txt: does another befriend him; seduce_scheme.txt: his
// lovers, secret ones counted), so any yes or no tells it. While a PlayedScope is armed on this thread,
// the trigger `is_ai` answers "no" about that ONE character; every other character keeps the engine's
// answer, and nothing of the world is written.
//
// PURE (no engine): the scope, the answer, the tickets and the name tables. The slot override that asks
// this and the reads of the world are in ai_eval_hook.cpp. Host test: bridge/test/test_asked_as_played.cpp.
#pragma once
#include <atomic>
#include <cstdint>
#include <cstring>
#include <mutex>
#include <string>
#include <vector>

#include "played_places.h"
#include "reopened.h"

namespace bridge {
namespace played {

inline constexpr uint16_t kScopeCharacter = 4;   // the scope value's type tag of a character

struct ScopeState { uint32_t actor = 0; uint32_t answered = 0; };
inline ScopeState& scope_state() { static thread_local ScopeState s; return s; }

// Armed for `actor` (his whole id, generation included); 0 arms nothing. Declare it OUTSIDE the
// sigsetjmp it must survive: a siglongjmp runs no destructor of what it leaves, and this one then runs
// at the function's return as usual. Restores what was armed before it.
class PlayedScope {
public:
    explicit PlayedScope(uint32_t actor) : prev_(scope_state()) { scope_state() = ScopeState{actor, 0}; }
    ~PlayedScope() { end(); }
    PlayedScope(const PlayedScope&) = delete;
    PlayedScope& operator=(const PlayedScope&) = delete;
    void end() { if (open_) { open_ = false; scope_state() = prev_; } }
    uint32_t answered() const { return open_ ? scope_state().answered : 0; }
private:
    ScopeState prev_;
    bool open_ = true;
};

// The actor for a scope inside the engine's own check: a ticket's, else whoever is armed already (the
// bridge's pipeline calls that same check inside its scope; 0 here would ask it as an AI).
inline uint32_t ticket_or_current(uint32_t ticket) { return ticket ? ticket : scope_state().actor; }

// The trigger asks "is this character the AI's?": is the answer ours ("no") rather than the engine's?
inline bool answers_as_played(uint16_t type, uint32_t id) {
    ScopeState& s = scope_state();
    if (s.actor == 0 || type != kScopeCharacter || id != s.actor) return false;
    ++s.answered;
    return true;
}

// ── a character of the bridge's own script, by id ─────────────────────────────────────────────
// Script names a character by his title, and most a scheme aims at hold none. A script of ours may instead walk every living
// character with `limit = { is_ai = yes }`: while a PickScope is armed on this thread, the first `is_ai` trigger asked, which is
// that one, answers yes of the character named and no of every other. Any other trigger is answered as ever.
struct PickState { uint32_t id = 0; const void* self = nullptr; uint32_t asked = 0, yes = 0; };
inline PickState& pick_state() { static thread_local PickState p; return p; }
class PickScope {
public:
    explicit PickScope(uint32_t id) : prev_(pick_state()) { pick_state() = PickState{id, nullptr, 0, 0}; }
    ~PickScope() { pick_state() = prev_; }
    PickScope(const PickScope&) = delete;
    PickScope& operator=(const PickScope&) = delete;
    PickState now() const { return pick_state(); }
private:
    PickState prev_;
};
// 1 or 0 where the answer is the pick's, -1 where it is not.
inline int pick_answer(const void* self, uint16_t type, uint32_t id) {
    PickState& p = pick_state();
    if (!p.id || !self) return -1;
    if (!p.self) p.self = self;
    if (p.self != self) return -1;
    ++p.asked;
    const bool he = type == kScopeCharacter && id == p.id;
    p.yes += he;
    return he;
}

// ── tickets ──────────────────────────────────────────────────────────────────────────────────
// The game asks the same conditions again when the posted command is checked and executed
// (INTERACTION_TRY_SEND). A send the bridge asked as played leaves a ticket; that call then runs in the
// same scope. A ticket is the command's: only a command's check takes it (`send_step`), and it ends with the command,
// carried out or refused. One left over would have the ruler's own AI, sending the same to the same man, heard as a player.
struct Ticket {
    uintptr_t itype = 0;
    uint32_t actor = 0, recipient = 0, sec_actor = 0, sec_recipient = 0;
    int uses = 0;
};
inline constexpr int kTicketUses = 3;      // the most a command may take: CanExecute, Execute, one spare

// Whose call of INTERACTION_TRY_SEND is it? A command hands it the context inside itself, at +0x20 behind its vtable;
// its Execute calls it from one place. Everyone else (the AI weighing, a window, the bridge's pipeline) asks about a
// context of his own.
enum class SendStep : uint8_t { Other, Check, Execute };
inline SendStep send_step(uintptr_t before_ctx, uintptr_t cmd_vtable, uintptr_t ret, uintptr_t execute_ret) {
    if (!cmd_vtable || before_ctx != cmd_vtable) return SendStep::Other;
    return ret == execute_ret ? SendStep::Execute : SendStep::Check;
}
// Is the command over with this call? Execute asks last; a check that says no has the command dropped.
inline bool ticket_over(SendStep s, bool yes) { return s == SendStep::Execute || (s == SendStep::Check && !yes); }
inline constexpr size_t kTickets = 16;

class TicketRing {
public:
    void add(Ticket t) {
        if (!t.itype || !t.actor) return;
        std::lock_guard<std::mutex> g(m_);
        t.uses = kTicketUses;
        ring_[next_++ % kTickets] = t;
        any_.store(true, std::memory_order_release);
    }
    // The actor to ask as played for this context, or 0.
    uint32_t take(const Ticket& c) {
        if (!any_.load(std::memory_order_acquire)) return 0;
        std::lock_guard<std::mutex> g(m_);
        bool live = false;
        uint32_t who = 0;
        for (Ticket& t : ring_) {
            if (t.uses <= 0) continue;
            if (!who && t.itype == c.itype && t.actor == c.actor && t.recipient == c.recipient &&
                t.sec_actor == c.sec_actor && t.sec_recipient == c.sec_recipient) {
                --t.uses;
                who = t.actor;
            }
            live = live || t.uses > 0;
        }
        any_.store(live, std::memory_order_release);
        return who;
    }
    // The command is over, or was never posted: its ticket goes, whatever uses it had left. True when there was one.
    bool drop(const Ticket& c) {
        std::lock_guard<std::mutex> g(m_);
        bool live = false, gone = false;
        for (Ticket& t : ring_) {
            if (!gone && t.uses > 0 && t.itype == c.itype && t.actor == c.actor && t.recipient == c.recipient &&
                t.sec_actor == c.sec_actor && t.sec_recipient == c.sec_recipient) {
                t = Ticket{};
                gone = true;
            }
            live = live || t.uses > 0;
        }
        any_.store(live, std::memory_order_release);
        return gone;
    }
    bool any() const { return any_.load(std::memory_order_acquire); }
    int live() {
        std::lock_guard<std::mutex> g(m_);
        int n = 0;
        for (const Ticket& t : ring_) n += t.uses > 0;
        return n;
    }
    void clear() {
        std::lock_guard<std::mutex> g(m_);
        for (Ticket& t : ring_) t = Ticket{};
        any_.store(false, std::memory_order_release);
    }
private:
    std::mutex m_;
    std::atomic<bool> any_{false};
    Ticket ring_[kTickets];
    size_t next_ = 0;
};

// ── the witness: how often the slot was called, and how often it answered "no" ───────────────
// Which of the bridge's calls this thread is in, marked by the CALLER of the pipeline and by the TRY_SEND
// hook, apart from the scope: a scope that stayed armed answers "no" with no call open, and that is what
// no_outside counts. query_asked_as_played (debug builds) reads all of it.
enum class Where : uint8_t {
    Outside = 0,
    Pipeline = 1,   // an interaction's check or send
    Ticket = 2,     // the same send, asked again when its command runs
    Act = 3,        // a decision or a declaration: its reads, its check and what it does at once
    Answer = 4,     // the option a rule of ours takes in an event
    Later = 5,      // an event such an act put off by some days, when it fires
    Place = 6,      // no call of ours at all: a place of the script answered so for him wherever it is asked (played_places.h)
};
inline constexpr int kWheres = 7;
inline Where& where_state() { static thread_local Where w = Where::Outside; return w; }

class BridgeCall {
public:
    explicit BridgeCall(Where w) : prev_(where_state()) { where_state() = w; }
    ~BridgeCall() { where_state() = prev_; }
    BridgeCall(const BridgeCall&) = delete;
    BridgeCall& operator=(const BridgeCall&) = delete;
private:
    Where prev_;
};

struct alignas(64) ThreadRow {
    std::atomic<int> tid{0};
    std::atomic<uint64_t> calls{0};
    std::atomic<uint64_t> no[kWheres] = {};                      // our "no", by Where
    std::atomic<uint64_t> watched{0}, watched_no{0};         // asked outside our calls about the watched ruler;
                                                             // answered "no", by us or by the engine
};
inline constexpr int kRows = 128;
struct Witness {
    ThreadRow rows[kRows + 1];                               // the last one: every thread past kRows (tid 0)
    std::atomic<int> used{0};
    std::atomic<uint32_t> watch{0};                          // a character's id, low 24 bits
    std::atomic<uint64_t> stale{0};                          // scopes or marks a sweep had to clear
    std::atomic<uint64_t> marked{0}, marked_run{0};          // events queued with the mark (kMark), and run with it
};
inline Witness& witness() { static Witness w; return w; }

inline ThreadRow& thread_row(int (*tid)()) {
    static thread_local ThreadRow* mine = nullptr;
    if (!mine) {
        Witness& w = witness();
        const int i = w.used.fetch_add(1, std::memory_order_relaxed);
        mine = &w.rows[i < kRows ? i : kRows];
        if (i < kRows) mine->tid.store(tid(), std::memory_order_relaxed);
    }
    return *mine;
}

// The slot's answer, counted: ours for the ruler a scope of this thread names, else `engine()`.
template <class Engine>
inline uint8_t counted_answer(uint16_t type, uint32_t id, int (*tid)(), Engine engine, const void* self = nullptr) {
    constexpr auto rx = std::memory_order_relaxed;
    ThreadRow& r = thread_row(tid);
    r.calls.fetch_add(1, rx);
    const Where at = where_state();
    const bool ours = answers_as_played(type, id);
    if (ours) r.no[static_cast<int>(at)].fetch_add(1, rx);
    else if (answers_by_place(self, type, id)) {          // apart from the questions about the watched ruler: he alone is meant
        r.no[static_cast<int>(Where::Place)].fetch_add(1, rx);
        return 0;
    }
    const uint8_t a = ours ? uint8_t{0} : engine();
    const uint32_t him = witness().watch.load(rx);
    if (at == Where::Outside && him && type == kScopeCharacter && (id & 0xFFFFFF) == him) {
        r.watched.fetch_add(1, rx);
        if (!a) r.watched_no.fetch_add(1, rx);
    }
    return a;
}

// ── a rule's answer to an event ──────────────────────────────────────────────────────────────
// The game asks its picker for an option, then carries that option out in the same call. The picker's hook leaves here
// whose answer it was; the hook on the carrying out takes it, once, and only for that very option.
struct Answer { uintptr_t event = 0, ctx = 0; int option = -1; uint32_t actor = 0; };
inline Answer& pending_answer() { static thread_local Answer a; return a; }
inline uint32_t take_answer(uintptr_t event, uintptr_t ctx, int option) {
    const Answer a = pending_answer();
    pending_answer() = Answer{};
    return a.actor && a.event == event && a.ctx == ctx && a.option == option ? a.actor : 0;
}

// Between two of the bridge's calls nothing may be armed on this thread. A jump past the frames that
// declared a scope (the drain's outer recovery) runs no destructor: cleared here, and counted.
inline bool sweep_stale() {
    pending_answer() = Answer{};
    if (scope_state().actor == 0 && where_state() == Where::Outside && pick_state().id == 0) return false;
    scope_state() = ScopeState{};
    pick_state() = PickState{};
    where_state() = Where::Outside;
    witness().stale.fetch_add(1, std::memory_order_relaxed);
    return true;
}

// ── events that come later ───────────────────────────────────────────────────────────────────
// An event an act puts off by some days is queued with a copy of its saved scopes, and those pass on to whatever that
// event queues in turn. One more saved scope, kMark = the ruler, says there whose act it follows from; when the event
// fires, a scope for him is held while it does. The mark is in the save like the event's own scopes.
inline constexpr const char* kMark = "ck3agent_asked_as_played";

// One saved scope of an event: a name's id and a value (ck3_offsets.h namespace saved_scopes).
struct SavedScope { uint32_t name; uint32_t pad; uint16_t type; uint8_t pad2[6]; uint64_t value; };
static_assert(sizeof(SavedScope) == 0x18, "the engine's saved scope is 0x18 bytes");

// The ruler the mark names among `n` saved scopes, or 0.
inline uint32_t marked_ruler(const SavedScope* a, int n, uint32_t mark) {
    if (!a || !mark || n <= 0 || n > 4096) return 0;
    for (int i = 0; i < n; ++i)
        if (a[i].name == mark && a[i].type == kScopeCharacter) return static_cast<uint32_t>(a[i].value);
    return 0;
}

// ── which interactions, and what each needs ──────────────────────────────────────────────────
// What the script expects of a secondary character that the ENGINE's send does not check: whom the
// window lists (populate_*_list) and which of them it lets be picked (can_be_picked, asked by the send
// only for a title or a set target).
enum class Second : uint8_t { None, OwnVassal, OwnCourt };

struct Rule {
    const char* name;
    bool as_played;          // asked in a PlayedScope: its gates read is_ai of the actor
    Second sec_actor;
    Second sec_recipient;
    bool pick;               // can_be_picked asked for each secondary character
    bool needs_war;
    bool needs_title;
    bool to_self;            // the recipient must be the actor himself
};

inline constexpr Rule kRules[] = {
    // asked as played
    {"befriend_interaction", true, Second::None, Second::None, false, false, false, false},
    {"seduce_interaction", true, Second::None, Second::None, false, false, false, false},
    {"court_interaction", true, Second::None, Second::None, false, false, false, false},
    {"grant_vassal_interaction", true, Second::OwnVassal, Second::None, true, false, false, false},
    {"purchase_truce_interaction", true, Second::None, Second::None, false, false, false, false},
    // no gate of these reads is_ai of the actor
    {"invite_to_court_interaction", false, Second::None, Second::None, false, false, false, false},
    {"recruit_guest_interaction", false, Second::None, Second::None, false, false, false, false},
    {"kick_from_court_interaction", false, Second::None, Second::None, false, false, false, false},
    {"pay_ransom_interaction", false, Second::None, Second::None, false, false, false, false},
    {"ransom_me_interaction", false, Second::None, Second::None, false, false, false, false},
    {"move_to_dungeon_interaction", false, Second::None, Second::None, false, false, false, false},
    {"move_to_house_arrest_interaction", false, Second::None, Second::None, false, false, false, false},
    {"offer_fealty_interaction", false, Second::None, Second::None, false, false, false, false},
    {"grant_independence_interaction", false, Second::None, Second::None, false, false, false, false},
    {"demand_payment_interaction", false, Second::None, Second::None, false, false, false, false},
    {"share_known_secrets_interaction", false, Second::None, Second::None, false, false, false, false},
    {"request_excommunication_interaction", false, Second::None, Second::None, false, false, false, false},
    // the guardian and the ward are the bridge's to give: asked as played its `redirect` picks a random
    // courtier as guardian (00_education_interactions.txt:21), so it is not
    {"educate_child_interaction", false, Second::OwnCourt, Second::OwnCourt, true, false, false, true},
    {"call_house_member_to_war_interaction", false, Second::None, Second::None, false, true, false, false},
    {"call_dynasty_member_to_war_interaction", false, Second::None, Second::None, false, true, false, false},
    {"vassal_claim_liege_title_interaction", false, Second::None, Second::None, false, false, true, false},
};

inline const Rule* rule_for(const char* name) {
    for (const Rule& r : kRules)
        if (name && std::strcmp(name, r.name) == 0) return &r;
    return nullptr;
}

// The same, while its switch is on (reopened.h).
inline const Rule* open_rule_for(const char* name) {
    const Rule* r = rule_for(name);
    if (!r || !reopened::on(reopened::act_of(name))) return nullptr;
#ifdef _WIN32
    if (reopened::act_of(name) == reopened::Act::Acts) return nullptr;     // acts_reopened()
#endif
    return r;
}

// What a send lacks before anything is asked of the game, or nullptr.
inline const char* missing_argument(const Rule& r, uint32_t actor, uint32_t target, uint32_t sec_actor,
                                    uint32_t sec_recipient, bool has_war, bool has_title) {
    if (r.to_self && (actor & 0xFFFFFF) != (target & 0xFFFFFF)) return "target_must_be_yourself";
    if (r.sec_actor != Second::None && (sec_actor & 0xFFFFFF) == 0) return "secondary_actor_required";
    if (r.sec_recipient != Second::None && (sec_recipient & 0xFFFFFF) == 0) return "secondary_recipient_required";
    if (r.needs_war && !has_war) return "war_id_required";
    if (r.needs_title && !has_title) return "title_id_required";
    return nullptr;
}

// Would the window list this title: one the recipient holds himself? `holder` 0 or -1 = none, or not read: a refusal.
inline const char* title_not_offered(uint32_t holder, uint32_t target) {
    const uint32_t h = holder & 0xFFFFFF;
    return h && h != 0xFFFFFF && h == (target & 0xFFFFFF) ? nullptr : "title_not_held_by_target";
}

// Would the window list this secondary character? `liege` is whose vassal he is, `court` whose court he
// is in (0 = none, or not read: a refusal, never a pass).
inline bool listed(Second want, uint32_t actor, uint32_t who, uint32_t liege, uint32_t court) {
    const uint32_t a = actor & 0xFFFFFF, w = who & 0xFFFFFF;
    if (!a || !w) return false;
    switch (want) {
        case Second::None: return true;
        case Second::OwnVassal: return w != a && (liege & 0xFFFFFF) == a;
        case Second::OwnCourt: return w == a || (court & 0xFFFFFF) == a;
    }
    return false;
}

}  // namespace played

// The decisions, wars, orders and answers asked as a played ruler's, and the interactions beside the three schemes: open?
// Not on Windows, where the events an act puts off are not mapped (chain_ready). The schemes need none of those.
inline bool acts_reopened() {
#ifdef _WIN32
    return false;
#else
    return reopened::on(reopened::Act::Acts);
#endif
}

// ai_eval_hook.cpp
void init_asked_as_played();
bool asked_as_played_ready();
// Why seduce may not start for this ruler (his full id), or nullptr: the two places of played_places.h are found, are still
// what they were, and he is among the rulers they are answered for. Looking for them again starts here when they moved.
const char* seduce_places_refusal(uint32_t full_id);
// The same for task_find_secrets on another ruler's court, with the switch of the other acts.
const char* spy_places_refusal(uint32_t full_id);
// A script file of the game beside its program, or "".
std::string game_script_text(const char* rel);
// On the game thread after each drain, on the crash path too: clears and logs what a jump left armed.
void asked_as_played_sweep();
// The full id of a ruler a session holds, or 0 for anyone else: only he is ever asked as a played one.
uint32_t seat_ruler(uint32_t id);
// Whether an act may be carried out as played: the trigger's hook is in, and whatever events the act sets off are
// answered so too, at once (events_at_once) or when they fire (chain_ready). `later`: some of them come days later.
bool act_as_played_ready(bool later);
bool chain_ready();
// Whether the option a rule of ours takes is carried out as played.
bool answers_ready();
// Whether an event fired without delay runs inside the call that fires it (it does, but for the daily fan-out).
bool events_at_once();
// A decision taken as the player's window takes it: the game's own order, checked and carried out in this call with the
// ruler asked as a played one (action_handlers.cpp). `reason` "" = taken.
// What the window of a decision has him choose: "" nothing, "option" one of a list its order can be given, "unlisted" a person,
// title or place the bridge has no list of: refused, the game would pick unasked. null: not read (Windows, 1.18).
const char* decision_choice(uintptr_t decision);
// Why the game's AI way may not take this decision for a ruler: its window has a choice, which the AI would make for him. Else null.
inline const char* choice_left_to_the_ai(uintptr_t decision) {
    const char* c = decision_choice(decision);
    return !c || !*c ? nullptr : *c == 'o' ? "decision_option_unavailable" : "decision_choice_unlisted";
}
struct DecisionOutcome {
    std::string reason;                    // our word for a refusal
    std::string words;                     // the game's words, or what went wrong
    std::string option;                    // the option taken, of a decision that has a list
    std::vector<std::string> options;      // what the game would let him take now, when `option` was the trouble
    std::vector<std::string> shut;         // with none open: what its window shows him and does not let him take
    // "code" or "code: words", as the server splits it
    std::string refusal() const {
        std::string w = words;
        for (size_t i = 0; i < options.size(); ++i) w += (i ? ", " : "the options open now: ") + options[i];
        for (size_t i = 0; options.empty() && i < shut.size(); ++i) w += (i ? ", " : "shown but not open now: ") + shut[i];
        return w.empty() ? reason : reason + ": " + w;
    }
};
// Whether this decision goes that way for this ruler: his full id, or 0 (the game's AI takes it, as before) with
// *why set when it may not go either way.
uint32_t decision_as_played(uint32_t actor_id, const char* name, const char** why);
DecisionOutcome take_decision_as_played(uint32_t full_id, void* decision, const char* name, const char* option);
// The scope INTERACTION_TRY_SEND runs in for this context: the actor of a ticket it matches, or 0. `ret`: the call's
// return address; `step` is told, for asked_as_played_over() once the call has answered.
uint32_t asked_as_played_actor(uintptr_t ctx, uintptr_t ret, played::SendStep* step);
void asked_as_played_over(uintptr_t ctx, played::SendStep step, bool yes);
// marriage_observation_hook.cpp: is INTERACTION_TRY_SEND hooked, so that a ticket is honoured? Without it a
// send asked as played would be asked as an AI when it runs, and dropped or not by the hidden fact.
bool interaction_try_send_hooked();
}  // namespace bridge
