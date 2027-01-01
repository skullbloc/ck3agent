// test_demo_templates.cpp — the demo product's fixed templates
// (script_templates.h demo_*) and its runtime switch (demo_mode.h). NO GAME.
//
// THE CLAIMS:
//  1. each demo template composes the exact script below: the actor (a mind)
//     and the player (the bridge's own read) through their titles, the runtime
//     keys as flags, the guards' why-marks and the token's RAN / REFUSED;
//  2. no slot can carry script: a runtime key is kDemoRtPrefix + [a-z0-9_]+ or
//     it is refused and nothing is composed (hostile keys below);
//  3. the switch: exactly "1" turns it on; off, the templates are refused before
//     an argument is read, and on, the auto-respond unpause and the UI-input
//     verbs are off. The call sites are read from the source (argv[1] = bridge/)
//     so a moved or deleted gate reds here;
//  4. demo_loc_probe's window reader (nothing calls the probe any more: the
//     live reload it witnessed corrupts the game's heap; it stays for a probe
//     by hand);
//  5. demo_letter_text (demo_text_store.h): the words a slot may store
//     (is_demo_letter_text: well-formed UTF-8, <= kDemoLetterTextCap bytes, no
//     markup or control character), its plan (a slot 0..3, clear takes no
//     text), and the engine-call sequence run against FAKE engine functions:
//     the game-state guard brackets every call, a busy slot is never written,
//     the strings are handed over as the engine's copy effect hands them;
//     demo_letter's slot; the handler's call site and the handshake's
//     capability field, read from the source;
//  6. the in-game Chronicle: demo_letter_text's book line (one key
//     ck3demo_b<n>, always overwritten, never a slot) and demo_book (the
//     counts on the player, the note block's index on the mind).
//
// argv[2] = "expect_on" when ctest runs it with CK3_BRIDGE_DEMO=1 (the second
// registration), else the process must see the switch OFF (the default).
//
// Built twice: plain (must pass) and -DDEMO_TPL_RAW_CONTROL, registered
// WILL_FAIL: compose takes the caller's keys as script, and the test's text
// check takes any bytes. Every "refused" check of parts 2 and 5 then fails.

#include "script_templates.h"
#include "demo_mode.h"
#include "demo_text_store.h"

#include <map>
#include <vector>

#include <cstdio>
#include <cstring>
#include <fstream>
#include <sstream>
#include <string>

using namespace bridge::script_tpl;

#ifdef DEMO_TPL_RAW_CONTROL
static Composed compose_raw(Template, const Slots& s) {
    Composed c; c.ok = true;
    c.script = s.actor_title + " " + s.demo_title_key + " " + s.demo_body_key + " " + s.demo_persona_key + " " +
               s.demo_seat_title;
    return c;
}
#define compose compose_raw
// The sanitiser mutant: a text check that lets anything of the right size through
// (the `[` it lets in would open a data function in the letter window).
static bool text_ok_raw(std::string_view t) { return !t.empty() && t.size() <= kDemoLetterTextCap; }
#define TEXT_OK text_ok_raw
#else
#define TEXT_OK is_demo_letter_text
#endif

static int g_fail = 0;
#define CHECK(cond, what)                                                      \
    do {                                                                       \
        if (!(cond)) { std::printf("FAIL: %s\n", what); ++g_fail; }            \
        else std::printf("ok: %s\n", what);                                    \
    } while (0)

static Slots base() {
    Slots s;
    s.actor_title = "d_munster";
    s.player_title = "c_ossory";
    s.token = "SACT_9";
    return s;
}

static std::string read_file(const std::string& p) {
    std::ifstream f(p);
    std::stringstream ss; ss << f.rdbuf();
    return ss.str();
}

//: The body of the function whose signature starts at `sig` (brace matched).
static std::string body_of(const std::string& src, const std::string& sig) {
    const size_t p = src.find(sig);
    if (p == std::string::npos) return {};
    size_t b = src.find('{', p);
    int depth = 0;
    for (size_t i = b; i < src.size(); ++i) {
        if (src[i] == '{') ++depth;
        else if (src[i] == '}' && --depth == 0) return src.substr(b, i - b + 1);
    }
    return {};
}

int main(int argc, char** argv) {
    const std::string R = "info_log = \"SACT_9_RAN\"", F = "info_log = \"SACT_9_REFUSED\"";
    auto M = [](const char* w) { return std::string("info_log = \"SACT_9_") + w + "\""; };
    const std::string guards =
        "if = { limit = { is_ai = yes } " + M("WHY_NOT_PLAYER") + " " + F +
        " } else_if = { limit = { NOT = { scope:ck3demo_sender = { has_variable = ck3demo_mind } } } " +
        M("WHY_NOT_MIND") + " " + F + " }";
    const std::string head = "title:d_munster.holder = { save_scope_as = ck3demo_sender } title:c_ossory.holder = { ";

    // ── 1. the templates ────────────────────────────────────────────────────
    {
        Slots s = base(); s.demo_on = true; s.demo_persona_key = "ck3demo_rt_persona_1";
        Composed c = compose(Template::kDemoMark, s);
        CHECK(c.ok, "demo_mark on composes");
        CHECK(c.script ==
              "title:d_munster.holder = { if = { limit = { is_ai = no } " + M("WHY_IS_PLAYER") + " " + F +
              " } else = { set_variable = { name = ck3demo_mind value = yes } "
              "set_variable = { name = ck3demo_persona value = flag:ck3demo_rt_persona_1 } "
              "if = { limit = { NOT = { has_character_modifier = ck3demo_mind_modifier } } "
              "add_character_modifier = { modifier = ck3demo_mind_modifier } } "
              "if = { limit = { has_variable = ck3demo_mind has_character_modifier = ck3demo_mind_modifier } " + R +
              " } else = { " + F + " } } }",
              "demo_mark on: the marker, the persona flag, the modifier; never on the player");
        s.demo_persona_key.clear();
        CHECK(compose(Template::kDemoMark, s).script.find("ck3demo_persona") == std::string::npos,
              "demo_mark without a persona sets none");
        s.demo_on = false;
        c = compose(Template::kDemoMark, s);
        CHECK(c.ok && c.script ==
              "title:d_munster.holder = { remove_variable = ck3demo_mind remove_variable = ck3demo_persona "
              "remove_character_modifier = ck3demo_mind_modifier if = { limit = { OR = { has_variable = ck3demo_mind "
              "has_character_modifier = ck3demo_mind_modifier } } " + F + " } else = { " + R + " } }",
              "demo_mark off: all three removed, RAN only when none is left");
    }
    {
        Slots s = base(); s.demo_title_key = "ck3demo_rt_a1"; s.demo_body_key = "ck3demo_rt_b1";
        Composed c = compose(Template::kDemoLetter, s);
        CHECK(c.ok, "demo_letter composes");
        std::string want = head + guards;
        for (int n = 0; n < kDemoLetterSlots; ++n) {
            const std::string k = std::to_string(n);
            want += " else_if = { limit = { NOT = { has_variable = ck3demo_ls_" + k + " } } "
                    "set_variable = { name = ck3demo_ls_" + k + " value = scope:ck3demo_sender days = 60 } "
                    "set_variable = { name = ck3demo_lt_" + k + " value = flag:ck3demo_rt_a1 days = 60 } "
                    "set_variable = { name = ck3demo_lb_" + k + " value = flag:ck3demo_rt_b1 days = 60 } "
                    "trigger_event = ck3demo.1" + k + " " + M(("SLOT_" + k).c_str()) + " " + R + " }";
        }
        want += " else = { " + M("WHY_QUEUE_FULL") + " " + F + " } }";
        CHECK(c.script == want, "demo_letter: guards, then the first free of four slots, else QUEUE_FULL");
    }
    {
        Slots s = base();
        Composed c = compose(Template::kDemoToast, s);
        CHECK(c.ok && c.script == head + guards +
              " else = { send_interface_toast = { type = event_toast_effect_neutral title = ck3demo_toast_courier "
              "left_icon = scope:ck3demo_sender } " + R + " } }",
              "demo_toast: the courier toast with the mind's portrait");
    }
    {
        Slots s = base(); s.demo_body_key = "ck3demo_rt_cast";
        Composed c = compose(Template::kDemoHerald, s);
        CHECK(c.ok && c.script == head + guards +
              " else = { set_variable = { name = ck3demo_herald_mind value = scope:ck3demo_sender days = 60 } "
              "set_variable = { name = ck3demo_herald_body value = flag:ck3demo_rt_cast days = 60 } "
              "trigger_event = ck3demo.1 " + R + " } }",
              "demo_herald: the mind and the cast's key, then ck3demo.1");
    }
    {
        Slots s = base(); s.demo_title_key = "ck3demo_rt_vt"; s.demo_body_key = "ck3demo_rt_vb";
        Composed c = compose(Template::kDemoVerdict, s);
        CHECK(c.ok && c.script == head + guards +
              " else = { set_variable = { name = ck3demo_verdict_sender value = scope:ck3demo_sender days = 60 } "
              "set_variable = { name = ck3demo_verdict_title value = flag:ck3demo_rt_vt days = 60 } "
              "set_variable = { name = ck3demo_verdict_body value = flag:ck3demo_rt_vb days = 60 } "
              "remove_variable = ck3demo_verdict_epilogue trigger_event = ck3demo.30 " + R + " } }",
              "demo_verdict: two keys and the mind, then ck3demo.30");
        Slots e = s; e.demo_epilogue = true;
        Composed ce = compose(Template::kDemoVerdict, e);
        CHECK(ce.ok && ce.script.find("set_variable = { name = ck3demo_verdict_epilogue value = yes days = 60 } "
                                      "trigger_event = ck3demo.30 ") != std::string::npos,
              "demo_verdict epilogue: the window is told the account is stored, then ck3demo.30");
        Slots o = s; o.demo_offer = true;
        Composed co = compose(Template::kDemoVerdict, o);
        CHECK(co.ok && co.script.find("trigger_event = ck3demo.50 ") != std::string::npos &&
              co.script.find("ck3demo.30") == std::string::npos && co.script.find(guards) != std::string::npos,
              "demo_verdict offer: the same guards and variables, the ruined window ck3demo.50 instead");
        Slots oe = o; oe.demo_epilogue = true;
        Slots lo = base(); lo.demo_title_key = "ck3demo_rt_a1"; lo.demo_body_key = "ck3demo_rt_b1"; lo.demo_offer = true;
        Slots le = lo; le.demo_offer = false; le.demo_epilogue = true;
        CHECK(compose(Template::kDemoVerdict, oe).why == "offer_takes_no_epilogue" &&
              compose(Template::kDemoLetter, lo).why == "bad_verdict_flag" &&
              compose(Template::kDemoLetter, le).why == "bad_verdict_flag",
              "offer and epilogue: demo_verdict only, and never both");
    }
    {
        // The player who holds no title script resolves (a landless adventurer, an unlanded heir) is random_player.
        const std::string uhead = "title:d_munster.holder = { save_scope_as = ck3demo_sender } random_player = { ";
        Slots u = base(); u.player_title = ""; u.player_unlanded = true;
        u.demo_title_key = "ck3demo_rt_a1"; u.demo_body_key = "ck3demo_rt_b1";
        Slots ul = u;
        Composed cl = compose(Template::kDemoLetter, ul);
        CHECK(cl.ok && cl.script.rfind(uhead + guards, 0) == 0 && cl.script.find("c_ossory") == std::string::npos,
              "unlanded player: demo_letter goes to random_player behind the same guards");
        Slots ut = u; ut.demo_title_key.clear(); ut.demo_body_key.clear();
        Slots uh = ut; uh.demo_body_key = "ck3demo_rt_cast";
        Slots uv = u;
        Slots up = u; up.demo_title_key.clear(); up.demo_body_key.clear(); up.demo_pact_no = 3; up.demo_truce_years = 5;
        Slots us = u; us.demo_title_key.clear(); us.demo_body_key.clear(); us.demo_seat_title = "c_ossory";
        CHECK(compose(Template::kDemoToast, ut).script.rfind(uhead + guards, 0) == 0 &&
              compose(Template::kDemoHerald, uh).script.rfind(uhead + guards, 0) == 0 &&
              compose(Template::kDemoVerdict, uv).script.rfind(uhead + guards, 0) == 0 &&
              compose(Template::kDemoPact, up).script.rfind(uhead + "if = { limit = { is_ai = yes } " +
                                                            M("WHY_NOT_PLAYER"), 0) == 0 &&
              compose(Template::kDemoSeatPlayer, us).script.rfind("random_player = { if = { limit = { is_ai = yes } " +
                                                                  M("WHY_NOT_PLAYER"), 0) == 0,
              "unlanded player: toast, herald, verdict, pact and seat_player address him the same way");
        Slots bad = u; bad.player_title = "c_ossory";
        Slots none = base(); none.player_title = ""; none.demo_title_key = "ck3demo_rt_a1"; none.demo_body_key = "ck3demo_rt_b1";
        CHECK(compose(Template::kDemoLetter, bad).why == "bad_character_ref" &&
              compose(Template::kDemoLetter, none).why == "bad_character_ref",
              "unlanded takes no title key, and a landed player still needs one");
    }
    {
        Slots s = base(); s.demo_body_key = "ck3demo_rt_x9";
        Composed c = compose(Template::kDemoLocProbe, s);
        CHECK(c.ok && c.script == "title:d_munster.holder = { info_log = \"SACT_9_BEGIN\" info_log = ck3demo_rt_x9 "
                                  "info_log = \"SACT_9_END\" " + R + " }",
              "demo_loc_probe: the key bare (the game localizes it) between the window markers");
    }
    {
        Slots s = base(); s.player_title = "k_england"; s.demo_seat_title = "c_ossory";
        Composed c = compose(Template::kDemoSeatPlayer, s);
        const std::string T = "title:c_ossory.holder";
        CHECK(c.ok && c.script ==
              "title:k_england.holder = { if = { limit = { is_ai = yes } " + M("WHY_NOT_PLAYER") + " " + F +
              " } else_if = { limit = { NOT = { exists = " + T + " } } " + M("WHY_NO_HOLDER") + " " + F +
              " } else_if = { limit = { " + T + " = { is_alive = no } } " + M("WHY_DEAD") + " " + F +
              " } else_if = { limit = { " + T + " = { is_ai = no } } " + M("WHY_NOT_AI") + " " + F +
              " } else = { set_player_character = " + T + " " + R + " } }",
              "demo_seat_player: in P's scope; guards P human, a holder, alive, AI; then set_player_character");
        CHECK(c.script.find("d_munster") == std::string::npos, "demo_seat_player: the actor is not in the script");
        for (const char* ok : {"c_ossory", "d_munster", "k_ireland", "e_britannia", "c_a1_b2"}) {
            Slots t = base(); t.demo_seat_title = ok;
            CHECK(compose(Template::kDemoSeatPlayer, t).ok, (std::string("a seat title: ") + ok).c_str());
        }
        Slots np = base(); np.player_title = ""; np.demo_seat_title = "c_ossory";
        CHECK(compose(Template::kDemoSeatPlayer, np).why == "bad_character_ref", "no player read, no seat");
    }
    CHECK(template_by_name("demo_seat_player") == Template::kDemoSeatPlayer,
          "demo_seat_player reaches its template");
    CHECK(template_by_name("demo_mark") == Template::kDemoMark &&
          template_by_name("demo_letter") == Template::kDemoLetter &&
          template_by_name("demo_toast") == Template::kDemoToast &&
          template_by_name("demo_herald") == Template::kDemoHerald &&
          template_by_name("demo_verdict") == Template::kDemoVerdict &&
          template_by_name("demo_loc_probe") == Template::kDemoLocProbe &&
          template_by_name("demo_letter_text") == Template::kDemoLetterText,
          "the seven names reach their templates");
    // ── demo_pact: the terms, their guards (ck3demo.40 applies them) ───────
    {
        Slots s = base(); s.demo_pact_no = 4; s.demo_gold = 120;
        Composed c = compose(Template::kDemoPact, s);
        CHECK(c.ok && c.script.find("scope:ck3demo_sender = { gold < 120 } } " + M("WHY_NO_GOLD")) != std::string::npos,
              "demo_pact: gold he pays is guarded by the gold he holds (WHY_NO_GOLD)");
        s.demo_gold = -120;
        CHECK(compose(Template::kDemoPact, s).script.find("WHY_NO_GOLD") == std::string::npos,
              "demo_pact: gold the player pays is checked by his window, not here");
        Slots t = base(); t.demo_pact_no = 4; t.demo_truce_years = kDemoPactMaxTruceYears;
        CHECK(compose(Template::kDemoPact, t).ok && kDemoPactMaxTruceYears == 10, "a truce of 10 years composes");
        t.demo_truce_years = kDemoPactMaxTruceYears + 1;
        CHECK(compose(Template::kDemoPact, t).why == "bad_truce_years", "a truce over the cap is refused");
        Slots w = base(); w.demo_pact_no = 4; w.demo_peace = 3; w.demo_answer = 1;
        c = compose(Template::kDemoPact, w);
        CHECK(c.ok && c.script.find("name = ck3demo_pact_peace value = 3") != std::string::npos &&
              c.script.find("name = ck3demo_pact_answer value = 1") != std::string::npos,
              "peace alone is a pact; the answer marker reaches the window");
        w.demo_peace = 4;
        CHECK(compose(Template::kDemoPact, w).why == "bad_peace", "an unknown peace is refused");
        Slots v = base(); v.demo_pact_no = 4; v.demo_vassal = 3;
        CHECK(compose(Template::kDemoPact, v).why == "bad_vassal", "an unknown vassalage is refused");
        v.demo_vassal = 1;
        CHECK(compose(Template::kDemoPact, v).ok, "vassalage alone is a pact");
        Slots k = base(); k.demo_pact_no = 4; k.demo_county = "c_desmond"; k.demo_county_to = 1;
        c = compose(Template::kDemoPact, k);
        CHECK(c.ok && c.script.find("NOT = { title:c_desmond.holder = scope:ck3demo_sender } } " +
                                    M("WHY_NOT_HOLDER")) != std::string::npos &&
              c.script.find("name = ck3demo_pact_county value = title:c_desmond") != std::string::npos,
              "a county he cedes must be his (WHY_NOT_HOLDER) and reaches the window as a title");
        const char* bad_counties[] = {"d_munster", "c_", "c_a}", "c_a b", "c_a=b", "c_$x$", "C_desmond"};
        int cleaked = 0;
        for (const char* b : bad_counties) { Slots x = k; x.demo_county = b; cleaked += compose(Template::kDemoPact, x).ok; }
        Slots x = k; x.demo_county_to = 0;
        cleaked += compose(Template::kDemoPact, x).ok;
        x = k; x.demo_county.clear();
        cleaked += compose(Template::kDemoPact, x).ok;
        CHECK(cleaked == 0, "no bad county key or direction composes");
        Slots e = base(); e.demo_pact_no = 4;
        CHECK(compose(Template::kDemoPact, e).why == "empty_pact", "no terms, no pact");
    }
    {
        int n = 0;
        for (const auto& t : kTemplates) n += is_demo_template(t.t) ? 1 : 0;
        CHECK(n == 11 && is_demo_template(Template::kDemoFlag) && is_demo_template(Template::kDemoSeatPlayer) && is_demo_template(Template::kDemoLetterText) &&
              is_demo_template(Template::kDemoPact) && is_demo_template(Template::kDemoBook) &&
              !is_demo_template(Template::kGift) && !is_demo_template(Template::kDeclareWar),
              "is_demo_template: exactly the eleven (the gate's set)");
    }
    {
        CHECK(demo_actor_unowned_ok(true, "script_action", "demo_letter") &&
              demo_actor_unowned_ok(true, "script_action", "demo_seat_player") &&
              demo_actor_unowned_ok(true, "script_action", "demo_loc_probe"),
              "ownership by title: a demo template in a demo game");
        CHECK(!demo_actor_unowned_ok(false, "script_action", "demo_letter"),
              "... never outside a demo game");
        CHECK(!demo_actor_unowned_ok(true, "script_action", "gift") &&
              !demo_actor_unowned_ok(true, "script_action", "declare_war") &&
              !demo_actor_unowned_ok(true, "script_action", "") &&
              !demo_actor_unowned_ok(true, "script_action", "demo_") &&
              !demo_actor_unowned_ok(true, "script_action", "DEMO_LETTER"),
              "... never for another template, an empty or a near name");
        CHECK(!demo_actor_unowned_ok(true, "send_interaction", "demo_letter") &&
              !demo_actor_unowned_ok(true, "pause_game", "demo_letter") &&
              !demo_actor_unowned_ok(true, "set_speed", "demo_letter"),
              "... never for another verb, a clock verb included");
    }

    // ── 2. no slot carries script ───────────────────────────────────────────
    {
        const char* hostile[] = {
            "", "ck3demo_rt_", "ck3demo_rt", "ck3demo_rt_A", "ck3demo_rt_a b", "ck3demo_rt_a}", "ck3demo_rt_a{",
            "ck3demo_rt_a=b", "ck3demo_rt_a\"", "ck3demo_rt_a$x$", "ck3demo_rt_a[x]", "ck3demo_rt_a#", "ck3demo_rt_a\n",
            "ck3demo_rt_a.b", "ck3demo_rt_a-b", "ck3demo_rt_a|b", "ck3demo_rt_a\\", "rt_ck3demo_a", "x ck3demo_rt_a",
            "ck3demo.1.t", "ck3demo_mind_modifier", "CK3DEMO_RT_A",
            "ck3demo_rt_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",  // 97
        };
        int leaked = 0;
        for (const char* k : hostile) {
            std::string shown;
            for (const char* q = k; *q; ++q) shown += (*q >= 32 && *q < 127) ? std::string(1, *q) : std::string("\\x");
            CHECK(!is_demo_rt_key(k), ("not a runtime key: [" + shown + "]").c_str());
            Slots a = base(); a.demo_title_key = k; a.demo_body_key = "ck3demo_rt_b";
            Slots b = base(); b.demo_title_key = "ck3demo_rt_a"; b.demo_body_key = k;
            Slots h = base(); h.demo_body_key = k;
            Slots m = base(); m.demo_on = true; m.demo_persona_key = k;
            Slots p = base(); p.demo_body_key = k;
            leaked += compose(Template::kDemoLetter, a).ok;
            leaked += compose(Template::kDemoLetter, b).ok;
            leaked += compose(Template::kDemoVerdict, a).ok;
            leaked += compose(Template::kDemoHerald, h).ok;
            leaked += compose(Template::kDemoLocProbe, p).ok;
            leaked += (k[0] != 0) && compose(Template::kDemoMark, m).ok;   // "" = no persona: allowed
            Slots st = base(); st.demo_seat_title = k;
            leaked += compose(Template::kDemoSeatPlayer, st).ok;
        }
        const char* bad_seats[] = {"", "c_", "b_ossory", "h_order", "x_c_ossory", "C_ossory", "c_Ossory", "c_os sory",
                                   "c_ossory}", "c_ossory.holder", "c_a=b", "c_\"x\"", "c_$a$", "c_ossory\n", "d-munster",
                                   "c_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"};
        int seat_leaked = 0;
        for (const char* k : bad_seats) {
            Slots st = base(); st.demo_seat_title = k;
            seat_leaked += compose(Template::kDemoSeatPlayer, st).ok;
            seat_leaked += is_demo_seat_title(k);
        }
        CHECK(seat_leaked == 0, "no bad seat title composes (b_/h_/dynamic/upper/script/97 chars)");
        CHECK(leaked == 0, "no hostile key composes in any demo template");
        CHECK(is_demo_rt_key("ck3demo_rt_0") && is_demo_rt_key("ck3demo_rt_20261211_a1b2c3d4"),
              "a fresh key the writer makes is a runtime key");
    }
    {
        Slots s = base(); s.demo_title_key = "ck3demo_rt_a"; s.demo_body_key = "ck3demo_rt_b";
        Slots t = s; t.actor_title = "x_script_846";
        CHECK(!compose(Template::kDemoLetter, t).ok, "a dynamic title is no sender");
        t = s; t.player_title = "";
        CHECK(!compose(Template::kDemoLetter, t).ok && compose(Template::kDemoLetter, t).why == "bad_character_ref",
              "no player read, no letter");
        t = s; t.player_title = "d_munster";
        CHECK(compose(Template::kDemoLetter, t).why == "sender_is_player", "the player never writes to himself");
        t = s; t.token = "SACT_x";
        CHECK(!compose(Template::kDemoLetter, t).ok, "a bad token composes nothing");
        Slots tt = base(); tt.demo_body_key = "ck3demo_rt_b";
        CHECK(!compose(Template::kDemoToast, tt).ok, "the toast takes no body key");
        Slots tk = base(); tk.demo_title_key = "ck3demo_rt_pace_0";
        const Composed ct = compose(Template::kDemoToast, tk);
        CHECK(ct.ok && ct.script.find("title = ck3demo_rt_pace_0 left_icon") != std::string::npos &&
                  ct.script.find("ck3demo_toast_courier") == std::string::npos,
              "the toast takes a runtime key as its line");
        Slots tb = base(); tb.demo_title_key = "ck3demo_mind_answers_toast";
        CHECK(!compose(Template::kDemoToast, tb).ok && compose(Template::kDemoToast, tb).why == "bad_runtime_key",
              "the toast's line is a runtime key or nothing (never a static or vanilla key)");
        Slots hh = base(); hh.demo_body_key = "ck3demo_rt_b"; hh.demo_title_key = "ck3demo_rt_a";
        CHECK(!compose(Template::kDemoHerald, hh).ok, "the herald takes one key, not two");
        Slots ll = base(); ll.demo_title_key = "ck3demo_rt_a";
        CHECK(!compose(Template::kDemoLetter, ll).ok, "a letter needs a body");
        Slots mm = base(); mm.demo_on = false; mm.demo_persona_key = "ck3demo_rt_p";
        CHECK(compose(Template::kDemoMark, mm).why == "unmark_takes_no_persona", "unmark takes no persona");
    }

    // ── 3. the switch ───────────────────────────────────────────────────────
    namespace dm = bridge::demo_mode;
    CHECK(dm::env_on("1"), "\"1\" is on");
    CHECK(!dm::env_on(nullptr) && !dm::env_on("") && !dm::env_on("0") && !dm::env_on("yes") &&
          !dm::env_on(" 1") && !dm::env_on("1 ") && !dm::env_on("true") && !dm::env_on("11"),
          "unset, empty, 0, yes, spaced, true, 11: off");
    CHECK(dm::verb_refused(true, "inject_mouse_click") && dm::verb_refused(true, "select_observe_default") &&
          dm::verb_refused(true, "enter_observe_mode"),
          "demo on: the three UI-input verbs are refused");
    CHECK(!dm::verb_refused(false, "inject_mouse_click") && !dm::verb_refused(false, "enter_observe_mode"),
          "demo off: they are not (the debug-verb rule still applies, elsewhere)");
    CHECK(!dm::verb_refused(true, "script_action") && !dm::verb_refused(true, "pause_game") &&
          !dm::verb_refused(true, nullptr),
          "demo on: other verbs pass this check");
    CHECK(dm::auto_respond_allowed(false) && !dm::auto_respond_allowed(true),
          "the event-pause release: allowed off, never on");
    const bool expect_on = argc > 2 && std::strcmp(argv[2], "expect_on") == 0;
    CHECK(dm::on() == expect_on, expect_on ? "this process (CK3_BRIDGE_DEMO=1): on"
                                           : "this process (CK3_BRIDGE_DEMO unset, the default): off");

    // The call sites, read from the source.
    if (argc > 1) {
        const std::string root = argv[1];
        const std::string ah = read_file(root + "/src/action_handlers.cpp");
        const std::string sa = body_of(ah, "bool do_script_action(const char* params_json");
        const size_t gate = sa.find("st::is_demo_template(t) && !bridge::demo_mode::on()");
        CHECK(gate != std::string::npos && sa.find("return refuse(bridge::demo_mode::kRefusalOff", gate) != std::string::npos,
              "do_script_action refuses a demo template with the switch off");
        CHECK(gate != std::string::npos && gate < sa.find("resolve_actor(params_json)") &&
              gate < sa.find("json_get_string(params_json, \"title_key\")"),
              "... before the actor or any argument is read");
        const std::string bi = read_file(root + "/src/bridge_init.cpp");
        const size_t call = bi.find("int dismissed = auto_respond_pending_events();");
        const size_t branch = bi.rfind("} else if (", call);
        CHECK(call != std::string::npos && branch != std::string::npos &&
              bi.substr(branch, call - branch).find("bridge::demo_mode::auto_respond_allowed(bridge::demo_mode::on())") !=
                  std::string::npos,
              "bridge_init: the drain's auto-respond branch is gated on the switch");
        const std::string eh = read_file(root + "/src/event_handler.cpp");
        const std::string ar = body_of(eh, "int auto_respond_pending_events() {");
        const size_t cw = ar.find("clock_write(ClockWrite::Unpause, ClockOrigin::AutoRespond)");
        const size_t ag = ar.find("bridge::demo_mode::auto_respond_allowed(bridge::demo_mode::on())");
        CHECK(cw != std::string::npos && ag != std::string::npos && ag < cw &&
              ar.find("clock_write", ag) == cw,
              "event_handler: the auto-respond unpause is gated on the switch (second lock)");
        const std::string dr = read_file(root + "/src/dispatch_router.cpp");
        const std::string da = body_of(dr, "bool dispatch_action(const char* action_type, const char* params_json,");
        const size_t vg = da.find("bridge::demo_mode::verb_refused(bridge::demo_mode::on(), action_type)");
        CHECK(vg != std::string::npos && vg < da.find("current_session()"),
              "dispatch_action: UI-input verbs refused before any session rule");
        const size_t obs = da.find("if (session->is_observe()) {");
        const size_t ex = da.find("bridge::script_tpl::demo_actor_unowned_ok(");
        const size_t own = da.find("bridge::validate_actor_ownership(");
        CHECK(obs != std::string::npos && ex != std::string::npos && own != std::string::npos && obs < ex &&
              ex < own && da.find("if (!demo_unowned &&", ex) < own &&
              da.find("bridge::demo_mode::on(), action_type", ex) == da.find("bridge::demo_mode::on()", ex),
              "dispatch_action: the demo ownership exemption sits after the observe refusal, gates only the "
              "ownership check, and asks the switch");
        // Every clock write of origin AutoRespond in the tree is that one line.
        int n_ar = 0;
        for (const std::string* f : {&ah, &bi, &eh, &dr})
            for (size_t p = f->find("ClockOrigin::AutoRespond);"); p != std::string::npos;
                 p = f->find("ClockOrigin::AutoRespond);", p + 1))
                ++n_ar;
        CHECK(n_ar == 1, "one AutoRespond clock write in the files that could hold one");
    } else {
        CHECK(false, "argv[1] (the bridge source dir) is required for the call-site rows");
    }

    // ── 4. the loc probe's window ───────────────────────────────────────────
    {
        const std::string log =
            "[12:00:01][I][effect_impl.cpp:83]: SACT_8_BEGIN\n"
            "[12:00:01][I][effect_impl.cpp:83]: old\n"
            "[12:00:02][I][effect_impl.cpp:83]: SACT_9_BEGIN\n"
            "[12:00:02][I][effect_impl.cpp:83]: Your cousin writes, unhurried.\n"
            "[12:00:02][I][effect_impl.cpp:83]: SACT_9_END\n"
            "[12:00:02][I][effect_impl.cpp:83]: SACT_9_RAN\n";
        DemoWindow w = demo_window(log, "SACT_9");
        CHECK(w.complete && w.lines.size() == 1 && w.lines[0].find("Your cousin writes") != std::string::npos,
              "the window holds exactly the probed line");
        CHECK(!demo_window("SACT_9_BEGIN\nx\n", "SACT_9").complete, "no END: incomplete, never a reading");
        CHECK(!demo_window("SACT_99_BEGIN\nx\nSACT_99_END\n", "SACT_9").begun, "SACT_9 is not found inside SACT_99");
    }

    // ── 5. demo_letter_text ─────────────────────────────────────────────────
    {
        const char* bad[] = {
            "", "a[b", "a]b", "$key$", "#bold#", "say \"x\"", "back\\slash", "@icon!", "{", "}",
            "line\nbreak", "tab\there", "cr\r", "del\x7f", "c1 \xc2\x85 next", "\xc2\xa7Ycolour", "\xc2\xa3icon",
            "soft\xc2\xadhyphen", "ls\xe2\x80\xa8", "ps\xe2\x80\xa9", "rlo\xe2\x80\xae", "zw\xe2\x80\x8bsp",
            "wj\xe2\x81\xa0", "\xef\xbb\xbf" "bom", "pua\xee\x80\x80", "overlong\xc0\xaf", "overlong\xe0\x80\xaf",
            "surrogate\xed\xa0\x80", "cut\xe2\x82", "lone\x80", "fe\xef\xbf\xbe", "big\xf4\x90\x80\x80",
            "tag\xf3\xa0\x80\x81",
        };
        int let_through = 0;
        for (const char* t : bad) {
            if (TEXT_OK(t)) { ++let_through; std::printf("  let through: [%s]\n", t); }
        }
        CHECK(let_through == 0, "no markup, control, format, private-use or malformed text is storable");
        CHECK(!TEXT_OK(std::string(kDemoLetterTextCap + 1, 'a')), "601 bytes: over the cap");
        int forbidden_ascii_through = 0;
        for (const char* q = kDemoTextForbiddenAscii; *q; ++q)
            forbidden_ascii_through += TEXT_OK(std::string("x") + *q + "y");
        CHECK(forbidden_ascii_through == 0, "every kDemoTextForbiddenAscii character is refused");
        CHECK(is_demo_letter_text(std::string(kDemoLetterTextCap, 'a')), "600 bytes: at the cap");
        CHECK(is_demo_letter_text("Cousin, it's late; the Ui Neill gather at Tara.") &&
              is_demo_letter_text("Brian B\xc3\xb3ruma's grandson \xe2\x80\x94 well met") &&
              is_demo_letter_text("I\xe2\x80\x99ll come (soon), 3/4 of my men: yes!"),
              "plain words, an apostrophe, accents, a dash and a curly quote are storable");
        CHECK(demo_text_key(0, true) == "ck3demo_l0_title" && demo_text_key(3, false) == "ck3demo_l3_body",
              "the slot keys: ck3demo_l<n>_title / _body");
        CHECK(std::string(kDemoCapabilitiesJsonLinux) ==
                  "[\"demo_letter_text\",\"demo_pact\",\"demo_player_unlanded\",\"demo_verdict_offer\","
                  "\"demo_verdict_epilogue\",\"demo_book\",\"demo_flag\"]",
              "the Linux handshake lists the verbs and the unlanded player / verdict flags and the book");
        CHECK(std::string(kDemoCapabilitiesJsonWindows) ==
                  "[\"demo_pact\",\"demo_player_unlanded\",\"demo_verdict_offer\",\"demo_verdict_epilogue\",\"demo_flag\"]",
              "the Windows handshake leaves out demo_letter_text and demo_book (on 1.18, where they have not run in a game)");
#if defined(_WIN32) && !defined(CK3_TARGET_1_21_2)
        CHECK(std::string(kDemoCapabilitiesJson) == kDemoCapabilitiesJsonWindows, "this build lists the Windows set");
#else
        CHECK(std::string(kDemoCapabilitiesJson) == kDemoCapabilitiesJsonLinux, "this build lists the Linux set");
#endif
        Slots ep = base(); ep.demo_slot = kDemoEpilogueSlot; ep.demo_text_body = "An account."; ep.demo_text_title = "T";
        Slots e5 = ep; e5.demo_slot = kDemoEpilogueSlot + 1;
        CHECK(bridge::demo_text::plan(ep).ok && bridge::demo_text::plan(ep).body_key == "ck3demo_l4_body" && bridge::demo_text::plan(e5).why == "bad_slot",
              "demo_letter_text: slot 4 is the verdict window's account, 5 is refused");

        namespace dt = bridge::demo_text;
        Slots p = base(); p.demo_slot = 2; p.demo_text_title = "A letter"; p.demo_text_body = "Come to Cashel.";
        dt::Plan pl = dt::plan(p);
        CHECK(pl.ok && pl.title_key == "ck3demo_l2_title" && pl.body_key == "ck3demo_l2_body" && !pl.clear,
              "plan: slot 2 stores under its own keys");
        Slots q = p; q.demo_slot = -1;
        Slots r4 = p; r4.demo_slot = kDemoEpilogueSlot + 1;   // 4 is the verdict window's account (below)
        Slots c1 = p; c1.demo_clear = true;
        Slots c2 = base(); c2.demo_slot = 1; c2.demo_clear = true;
        Slots b1 = p; b1.demo_text_body = "x[y]";
        Slots b2 = p; b2.demo_text_title = "";
        CHECK(dt::plan(q).why == "bad_slot" && dt::plan(r4).why == "bad_slot", "plan: a slot outside 0..4 is refused");
        CHECK(dt::plan(c1).why == "clear_takes_no_text" && dt::plan(c2).ok && dt::plan(c2).clear,
              "plan: clear takes no text");
        CHECK(dt::plan(b1).why == "bad_text" && dt::plan(b2).why == "bad_text", "plan: the words are re-validated");
        CHECK(compose(Template::kDemoLetterText, p).why == "native_template", "compose never makes it a script");

        // The engine sequence against fakes: a store, a guard that must bracket every call.
        struct Fake {
            std::map<std::string, std::string> store;
            int depth = 0, ctor = 0, dtor = 0, unguarded = 0, sets = 0, last_mode = -1;
            std::vector<std::string> log;
        };
        static Fake F;
        static const std::string kEmpty;
        dt::Ops ops;
        ops.guard_ctor = [](void*, int mode, const char* where) {
            ++F.depth; ++F.ctor; F.last_mode = mode; F.log.push_back(std::string("ctor:") + where);
        };
        ops.guard_dtor = [](void*) { --F.depth; ++F.dtor; F.log.push_back("dtor"); };
        ops.get = [](void*, const char* k, uint64_t n) -> const std::string* {
            if (F.depth != 1) ++F.unguarded;
            auto it = F.store.find(std::string(k, n));
            return it == F.store.end() ? &kEmpty : &it->second;
        };
        ops.set = [](void*, std::string* k, std::string* v) {
            if (F.depth != 1) ++F.unguarded;
            ++F.sets;
            F.store[*k] = std::move(*v);   // the engine moves out of both
            k->clear();
        };
        ops.remove = [](void*, const char* k, uint64_t n) {
            if (F.depth != 1) ++F.unguarded;
            F.store.erase(std::string(k, n));
        };
        int player = 0;
        dt::Result res = dt::run(ops, &player, pl);
        CHECK(std::string(res.outcome) == "stored" && res.read_back_match && F.store["ck3demo_l2_title"] == "A letter" &&
              F.store["ck3demo_l2_body"] == "Come to Cashel." && F.store.size() == 2,
              "run: an empty slot is stored and read back");
        CHECK(F.ctor == 1 && F.dtor == 1 && F.depth == 0 && F.unguarded == 0 && F.last_mode == 2 &&
              F.log.front() == std::string("ctor:") + dt::kGuardWhere && F.log.back() == "dtor",
              "run: one exclusive guard (mode 2) brackets every engine call");
        Slots p2 = p; p2.demo_text_body = "Another.";
        res = dt::run(ops, &player, dt::plan(p2));
        CHECK(std::string(res.outcome) == "slot_busy" && F.store["ck3demo_l2_body"] == "Come to Cashel." && F.sets == 2,
              "run: a slot holding words is never overwritten (slot_busy, nothing written)");
        Slots p3 = p2; p3.demo_overwrite = true;
        res = dt::run(ops, &player, dt::plan(p3));
        CHECK(std::string(res.outcome) == "stored" && res.read_back_match && F.store["ck3demo_l2_body"] == "Another.",
              "run: overwrite=true replaces words a letter whose slot was probed free left behind");
        Slots c4 = base(); c4.demo_slot = 2; c4.demo_clear = true; c4.demo_overwrite = true;
        CHECK(dt::plan(c4).why == "clear_takes_no_text", "plan: clear takes no overwrite either");
        Slots c3 = base(); c3.demo_slot = 2; c3.demo_clear = true;
        res = dt::run(ops, &player, dt::plan(c3));
        CHECK(std::string(res.outcome) == "cleared" && res.read_back_match && F.store.count("ck3demo_l2_body") == 0 &&
              F.store.count("ck3demo_l2_title") == 0,
              "run: clear removes the slot's two keys");
        CHECK(F.ctor == F.dtor && F.depth == 0 && F.unguarded == 0, "run: every guard taken is released");

        // demo_letter's slot
        Slots ls = base(); ls.demo_title_key = "ck3demo_rt_stored_title"; ls.demo_body_key = "ck3demo_rt_stored_body";
        ls.demo_slot = 1;
        Composed lc = compose(Template::kDemoLetter, ls);
        CHECK(lc.ok && lc.script.find("ck3demo_ls_1 } }") != std::string::npos &&
              lc.script.find("ck3demo_ls_0") == std::string::npos && lc.script.find("ck3demo_ls_2") == std::string::npos &&
              lc.script.find("SACT_9_WHY_SLOT_BUSY") != std::string::npos &&
              lc.script.find("WHY_QUEUE_FULL") == std::string::npos,
              "demo_letter slot=1: that slot only, else SLOT_BUSY");
        Slots pr = ls; pr.demo_probe = true;
        Composed pc = compose(Template::kDemoLetter, pr);
        CHECK(pc.ok && pc.script.find("else_if = { limit = { has_variable = ck3demo_ls_1 } info_log = \"SACT_9_WHY_SLOT_BUSY\"") !=
                  std::string::npos &&
              pc.script.find("SACT_9_SLOT_1_FREE") != std::string::npos &&
              pc.script.find("set_variable") == std::string::npos && pc.script.find("trigger_event") == std::string::npos,
              "demo_letter probe: asks whether slot 1 is free, sets nothing, fires nothing");
        Slots pn = pr; pn.demo_slot = -1;
        Slots ph = base(); ph.demo_body_key = "ck3demo_rt_herald"; ph.demo_probe = true;
        CHECK(compose(Template::kDemoLetter, pn).why == "bad_probe" && compose(Template::kDemoHerald, ph).why == "bad_probe",
              "a probe needs a slot, and only demo_letter probes");
        Slots l4 = ls; l4.demo_slot = kDemoLetterSlots;
        Slots lh = base(); lh.demo_body_key = "ck3demo_rt_herald"; lh.demo_slot = 0;
        CHECK(compose(Template::kDemoLetter, l4).why == "bad_slot" && compose(Template::kDemoHerald, lh).why == "bad_slot",
              "a slot outside 0..3, or on another template, is refused");

        // The pins name the offsets header's functions.
        if (argc > 1) {
            const std::string off = read_file(std::string(argv[1]) + "/../re/offsets/ck3_offsets.h");
            int named = 0;
            for (const dt::Pin& pin : dt::kPins) {
                char hex[32];
                std::snprintf(hex, sizeof hex, "0x%08llx", static_cast<unsigned long long>(pin.rva));
                named += off.find(hex) != std::string::npos;
            }
            CHECK(named == static_cast<int>(sizeof(dt::kPins) / sizeof(dt::kPins[0])),
                  "every pinned engine function is an entry of ck3_offsets.h");
            const std::string ah = read_file(std::string(argv[1]) + "/src/action_handlers.cpp");
            const std::string sa = body_of(ah, "bool do_script_action(const char* params_json");
            const size_t gate = sa.find("st::is_demo_template(t) && !bridge::demo_mode::on()");
            const size_t call = sa.find("return do_demo_letter_text(params_json, actor_id, response_out);");
            CHECK(gate != std::string::npos && call != std::string::npos && gate < call &&
                  sa.find("reject_player_actor(actor") < call,
                  "do_script_action reaches demo_letter_text only after the switch and the actor checks");
            const std::string lt = body_of(ah, "static bool do_demo_letter_text(");
            CHECK(lt.find("demo_human_player_id()") != std::string::npos &&
                  lt.find("!pins::pin_matches(") != std::string::npos &&
                  lt.find("!pins::pin_matches(") < lt.find("dt::run(ops, player, plan)") &&
                  lt.find("dt::plan(s)") < lt.find("dt::run(ops, player, plan)"),
                  "demo_letter_text: the player is the game's own, the plan and the pins come before any call");
            const std::string ipc = read_file(std::string(argv[1]) + "/src/ipc_server.cpp");
            const std::string pl = sa.substr(sa.find("auto player_slot = "), 600);
            CHECK(pl.find("player_unlanded = true") != std::string::npos &&
                  pl.find("character_not_found") < pl.find("player_unlanded = true") &&
                  sa.find("target_not_script_addressable\", \"player\"") == std::string::npos,
                  "do_script_action: a player with no script title is unlanded, never refused; a missing one is");
            CHECK(ipc.find("bridge::demo_mode::on() ? bridge::script_tpl::kDemoCapabilitiesJson : \"[]\"") !=
                      std::string::npos,
                  "the handshake lists demo_capabilities only in a demo game");
        }
    }

    // ── 6. the in-game Chronicle ────────────────────────────────────────────
    {
        namespace dt = bridge::demo_text;
        CHECK(demo_book_key(0) == "ck3demo_b0" && demo_book_key(kDemoBookLines - 1) == "ck3demo_b95",
              "the book's keys: ck3demo_b0 .. ck3demo_b95");
        Slots l = base(); l.demo_line = 7; l.demo_text_body = "15 September 1066: the game begins.";
        dt::Plan pl = dt::plan(l);
        CHECK(pl.ok && pl.line && pl.body_key == "ck3demo_b7" && pl.title_key.empty() && pl.overwrite,
              "plan: a book line is one key, always overwritten");
        Slots both = l; both.demo_slot = 1;
        Slots lo = l; lo.demo_line = kDemoBookLines;
        Slots ln = l; ln.demo_line = -5;
        Slots lt = l; lt.demo_text_title = "x";
        Slots lw = l; lw.demo_overwrite = true;
        Slots lb = l; lb.demo_text_body = "a [GetPlayer] b";
        Slots le = l; le.demo_text_body = "";
        Slots lc = base(); lc.demo_line = 3; lc.demo_clear = true;
        Slots lct = lc; lct.demo_text_body = "x";
        CHECK(dt::plan(both).why == "slot_and_line", "plan: a slot and a line together are refused");
        CHECK(dt::plan(lo).why == "bad_line" && dt::plan(ln).why == "bad_line", "plan: a line outside 0..95 is refused");
        CHECK(dt::plan(lt).why == "line_takes_one_text" && dt::plan(lw).why == "line_takes_one_text",
              "plan: a line takes one text and no overwrite flag");
        CHECK(dt::plan(lb).why == "bad_text" && dt::plan(le).why == "bad_text", "plan: a line's text is re-validated");
        CHECK(dt::plan(lc).ok && dt::plan(lc).clear && dt::plan(lct).why == "clear_takes_no_text",
              "plan: a line's clear takes no text");

        struct Fake { std::map<std::string, std::string> store; int depth = 0, unguarded = 0, ctor = 0, dtor = 0; };
        static Fake G;
        static const std::string kEmpty;
        dt::Ops ops;
        ops.guard_ctor = [](void*, int, const char*) { ++G.depth; ++G.ctor; };
        ops.guard_dtor = [](void*) { --G.depth; ++G.dtor; };
        ops.get = [](void*, const char* k, uint64_t n) -> const std::string* {
            if (G.depth != 1) ++G.unguarded;
            auto it = G.store.find(std::string(k, n));
            return it == G.store.end() ? &kEmpty : &it->second;
        };
        ops.set = [](void*, std::string* k, std::string* v) {
            if (G.depth != 1) ++G.unguarded;
            G.store[*k] = std::move(*v);
            k->clear();
        };
        ops.remove = [](void*, const char* k, uint64_t n) {
            if (G.depth != 1) ++G.unguarded;
            G.store.erase(std::string(k, n));
        };
        int player = 0;
        dt::Result r = dt::run(ops, &player, pl);
        CHECK(std::string(r.outcome) == "stored" && r.read_back_match && G.store.size() == 1 &&
              G.store["ck3demo_b7"] == "15 September 1066: the game begins.",
              "run: a line is stored under its one key");
        Slots l2 = l; l2.demo_text_body = "Rewritten.";
        r = dt::run(ops, &player, dt::plan(l2));
        CHECK(std::string(r.outcome) == "stored" && G.store["ck3demo_b7"] == "Rewritten." && G.store.size() == 1,
              "run: a line holding words is replaced (the director owns it; never slot_busy)");
        Slots c = base(); c.demo_line = 7; c.demo_clear = true;
        r = dt::run(ops, &player, dt::plan(c));
        CHECK(std::string(r.outcome) == "cleared" && r.read_back_match && G.store.empty(), "run: a line is cleared");
        CHECK(G.ctor == G.dtor && G.depth == 0 && G.unguarded == 0, "run: the guard brackets every line call");
        G.store["ck3demo_l0_body"] = "a letter";
        r = dt::run(ops, &player, dt::plan(l));
        CHECK(G.store["ck3demo_l0_body"] == "a letter", "run: a line never touches a letter slot's words");

        // demo_book
        Slots b = base(); b.demo_book_pages = 2; b.demo_book_letters = 3; b.demo_note_ix = 0;
        Composed bc = compose(Template::kDemoBook, b);
        CHECK(bc.ok && bc.script == head + guards +
              " else = { set_variable = { name = ck3demo_book_pages value = 2 } "
              "set_variable = { name = ck3demo_book_letters value = 3 } "
              "scope:ck3demo_sender = { set_variable = { name = ck3demo_note_ix value = 0 } } " + R + " } }",
              "demo_book: the counts on the player, the note index on the mind; nothing fired");
        Slots bn = b; bn.demo_note_ix = -1;
        CHECK(compose(Template::kDemoBook, bn).script.find("scope:ck3demo_sender = { remove_variable = ck3demo_note_ix }") !=
                  std::string::npos, "demo_book note=-1: the mind's note index is removed");
        int bad = 0;
        for (int v : {0, kDemoBookPagesMax + 1, -1}) { Slots x = b; x.demo_book_pages = v; bad += compose(Template::kDemoBook, x).why == "bad_book_counts"; }
        for (int v : {-1, kDemoBookLettersMax + 1}) { Slots x = b; x.demo_book_letters = v; bad += compose(Template::kDemoBook, x).why == "bad_book_counts"; }
        for (int v : {-2, kDemoBookNotesMax}) { Slots x = b; x.demo_note_ix = v; bad += compose(Template::kDemoBook, x).why == "bad_book_counts"; }
        CHECK(bad == 7, "demo_book: every count out of range is refused (bad_book_counts)");
        Slots bp = b; bp.player_title = "d_munster";
        CHECK(compose(Template::kDemoBook, bp).why == "sender_is_player", "demo_book: the player is never the actor");
        // a landless player still has his book (np-landless x np-chronicle): random_player, behind the same guards
        Slots bu = b; bu.player_title = ""; bu.player_unlanded = true;
        Composed bcu = compose(Template::kDemoBook, bu);
        CHECK(bcu.ok && bcu.script.rfind("title:d_munster.holder = { save_scope_as = ck3demo_sender } random_player = { ", 0) == 0 &&
                  bcu.script.find("c_ossory") == std::string::npos,
              "demo_book: an unlanded player's counts go to random_player");
        CHECK(template_by_name("demo_book") == Template::kDemoBook, "demo_book reaches its template");
        CHECK(demo_actor_unowned_ok(true, "script_action", "demo_book"), "demo_book: a demo template (ownership by title)");

        // demo_flag
        const std::string FL = "ck3demo_flag_cause_standing", has = "has_character_flag = " + FL;
        auto told = [&](const char* w) {
            return "if = { limit = { " + has + " } " + log_line(base().token + "_FLAG_" + w + "_ON") + " } else = { " +
                   log_line(base().token + "_FLAG_" + w + "_OFF") + " }";
        };
        Slots f = base(); f.demo_flag = FL; f.demo_on = true;
        Composed fc = compose(Template::kDemoFlag, f);
        CHECK(fc.ok && fc.script == head + guards + " else = { " + told("WAS") + " if = { limit = { NOT = { " + has +
              " } } add_character_flag = " + FL + " } " + told("IS") + " " + R + " } }",
              "demo_flag on: the state found, the flag on the player, the state left; nothing else");
        f.demo_on = false;
        fc = compose(Template::kDemoFlag, f);
        CHECK(fc.ok && fc.script == head + guards + " else = { " + told("WAS") + " if = { limit = { " + has +
              " } remove_character_flag = " + FL + " } " + told("IS") + " " + R + " } }", "demo_flag off: cleared, asked again");
        int named = 0;
        for (const std::string& k : {std::string(), std::string("ck3demo_flag_"), std::string("ck3demo_mind"), std::string("ck3demo_flag_A"),
                                     std::string("ck3demo_flag_x }"), std::string("is_ck3demo_flag_x"), std::string("ck3demo_flag_x y"),
                                     "ck3demo_flag_" + std::string(41, 'a')}) {
            Slots x = f; x.demo_flag = k; named += compose(Template::kDemoFlag, x).why == "bad_demo_flag"; }
        CHECK(named == 8, "demo_flag: every other name is refused (bad_demo_flag)");
        Slots fm = f; fm.demo_flag = "ck3demo_flag_" + std::string(40, 'a');
        CHECK(compose(Template::kDemoFlag, fm).ok, "demo_flag: forty more characters are the most");
        Slots fp = f; fp.player_title = "d_munster";
        CHECK(compose(Template::kDemoFlag, fp).why == "sender_is_player", "demo_flag: the player is never the actor");
        CHECK(template_by_name("demo_flag") == Template::kDemoFlag && demo_actor_unowned_ok(true, "script_action", "demo_flag") &&
              !demo_actor_unowned_ok(false, "script_action", "demo_flag"), "demo_flag: reached by name, in a demo game only");
    }

    std::printf("%s (%d failed)\n", g_fail ? "FAILED" : "PASSED", g_fail);
    return g_fail ? 1 : 0;
}
