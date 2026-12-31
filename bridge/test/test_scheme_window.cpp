// test_scheme_window.cpp -- what a player's window shows before befriend, court and seduce (scheme_window.h): the script, and,
// with the game's folder as first argument, the tables held to the game's files (`pins` as second prints them).
#include "script_templates.h"
#include <cstdio>
#include <fstream>
#include <map>
#include <set>
#include <sstream>
namespace sw = bridge::scheme_window;
using bridge::script_tpl::Slots;
using bridge::script_tpl::Template;
static int bad = 0;
#define CHECK(c) do { if (!(c)) { ++bad; std::printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); } } while (0)
static std::string bare(std::string_view s) { std::string o; for (char c : s) if (static_cast<unsigned char>(c) > ' ') o += c; return o; }
static bool has(const std::string& s, const std::string& w) { return s.find(w) != std::string::npos; }

static size_t extras(const std::string& type) { size_t n = 0; for (const auto& x : sw::kExtras) n += type == x.type; return n; }
// seduce has no sums of 1.21.2 and stays refused there
#ifdef CK3_TARGET_1_21_2
static bool ported(const sw::Scheme& s) { return std::strcmp(s.type, "seduce") != 0; }
#else
static bool ported(const sw::Scheme&) { return true; }
#endif

int main(int argc, char** argv) {
    // the script
    std::map<std::string, std::string> body;
    for (const sw::Scheme& s : sw::kSchemes) {
        Slots in;
        in.actor_title = "c_leinster"; in.token = "SACT_9"; in.scheme = s.interaction;
        const auto c = bridge::script_tpl::compose(Template::kSchemeWindow, in);
        CHECK(c.ok);
        body[s.type] = c.script;
        int depth = 0, low = 0;
        for (char x : c.script) { depth += (x == '{') - (x == '}'); if (depth < low) low = depth; }
        CHECK(depth == 0 && low == 0 && c.script.rfind("title:c_leinster.holder = {", 0) == 0);
        CHECK(has(c.script, "every_living_character = { limit = { is_ai = yes } save_scope_as = target info_log = \"SACT_9_PICKED\" }"));
        // one `is_ai` only: the bridge answers the first trigger asked, and that is the pick's
        size_t n = 0;
        for (size_t p = 0; (p = c.script.find("is_ai", p)) != std::string::npos; ++p) ++n;
        CHECK(n == 1);
        // nothing that changes the world
        for (const char* w : {"set_variable", "add_", "start_scheme", "trigger_event", "create_", "remove_", "change_", "stress_impact"}) {
            std::string t = c.script;
            for (size_t p; (p = t.find("add = ")) != std::string::npos;) t.erase(p, 6);
            if (has(t, w)) { ++bad; std::printf("FAIL %s writes: %s\n", s.type, w); }
        }
        CHECK(c.script.size() < 16000 && has(c.script, "SACT_9_RAN"));
        // every mark the script can write is one the reader of the game's log takes, as the game writes it: at the line's end
        size_t marks = 0;
        for (size_t p = 0; (p = c.script.find("info_log = \"SACT_9_", p)) != std::string::npos; ++marks) {
            p += 12;
            const std::string line = c.script.substr(p, c.script.find('"', p) - p), word = line.substr(7);
            const auto got = bridge::script_tpl::token_marks("[Game][I]: line: 1: " + line + "\n", "SACT_9");
            if (word != "RAN" && (got.size() != 1 || got[0] != word)) { ++bad; std::printf("FAIL %s: the mark %s is not read\n", s.type, word.c_str()); }
        }
        CHECK(marks > 30 && has(c.script, "{ scheme_type = befriend } } } info_log = \"SACT_9_RUNS_BEFRIEND\""));
    }
    CHECK(has(body["seduce"], "SECRET") && !has(body["befriend"], "SECRET") && !has(body["courting"], "SECRET"));
    CHECK(has(body["courting"], "SOULMATE") && !has(body["seduce"], "\"SACT_9_SOULMATE") && !has(body["befriend"], "STRESS_"));
    // What the window keeps under one name stays there: no mark for a condition inside "Scheme Modifiers"
    for (const auto& [type, script] : body) {
        std::set<std::string> marks;
        for (size_t p = 0; (p = script.find("SACT_9_P_", p)) != std::string::npos;) {
            p += 9;
            marks.insert(script.substr(p, script.find('"', p) - p));
        }
        for (const char* w : {"might_cheat", "adulterer", "honor", "secret", "compat"}) CHECK(!has(script, w));
        CHECK(marks.count("MODIFIERS_HURTS") && marks.size() == 10 + 11 + 2 * extras(type));
    }
    {
        Slots in;
        in.actor_title = "c_leinster"; in.token = "SACT_9"; in.scheme = "sway_interaction";
        CHECK(!bridge::script_tpl::compose(Template::kSchemeWindow, in).ok);
        in.scheme = "seduce_interaction"; in.actor_title = "c_leinster holder";
        CHECK(!bridge::script_tpl::compose(Template::kSchemeWindow, in).ok);
    }
    // the facts a live test puts into its world (a debug build): whole scripts, one about a target names him by its first `is_ai`
    CHECK(bridge::script_tpl::template_by_name("test_fact") == Template::kTestFact);
    for (const auto& f : bridge::test_facts::kFacts) {
        Slots in;
        in.actor_title = "c_leinster"; in.token = "SACT_9"; in.scheme = f.name;
        const auto c = bridge::script_tpl::compose(Template::kTestFact, in);
        int depth = 0, low = 0;
        for (char x : c.script) { depth += (x == '{') - (x == '}'); if (depth < low) low = depth; }
        CHECK(c.ok && depth == 0 && low == 0 && has(c.script, "SACT_9_DONE") && has(c.script, "SACT_9_RAN"));
        CHECK(has(c.script, "SACT_9_PICKED") == f.on_target && has(c.script, "is_ai") == f.on_target && has(f.effect, "scope:target") == f.on_target);
    }
    {
        Slots in;
        in.actor_title = "c_leinster"; in.token = "SACT_9"; in.scheme = "kill_him";
        CHECK(!bridge::script_tpl::compose(Template::kTestFact, in).ok);
    }
    // a block of a script file
    const char* text = "# a = { no }\r\na = { # x }\r\n\tb = { c = 1 }\r\n}\r\nab = { d }\r\n";
    CHECK(sw::block_of(text, "a") == "a={b={c=1}}" && sw::block_of(text, "b") == "b={c=1}" && sw::block_of(text, "z").empty());
    // files that are not there, or changed, are refused by the block's name
    for (const sw::Scheme& s : sw::kSchemes)
        CHECK(sw::files_differ(s, [](const char*) { return std::string(); }) == "base_odds_prediction_target_is_char_value");

    if (argc > 1) {
        std::map<std::string, std::string> files;
        auto read = [&](const char* rel) -> const std::string& {
            auto it = files.find(rel);
            if (it == files.end()) {
                std::ifstream f(std::string(argv[1]) + "/" + rel, std::ios::binary);
                std::stringstream all;
                all << f.rdbuf();
                it = files.emplace(rel, all.str()).first;
            }
            return it->second;
        };
        if (argc > 2) {
            std::printf("// Written by test_scheme_window <game> pins, from the game's files: the blocks scheme_window.h was written from.\n"
                        "inline constexpr Pinned kPins[] = {\n");
            for (const auto& p : sw::kPins)
                std::printf("    {\"%s\", \"%s\", \"%s\", %lluull},\n", p.scheme, p.file, p.key,
                            static_cast<unsigned long long>(p.scheme[0] && !ported(*sw::scheme_of(std::string(p.scheme) == "befriend" ? "befriend_interaction"
                                : std::string(p.scheme) == "courting" ? "court_interaction" : "seduce_interaction")) ? 0
                                : sw::fnv(sw::block_of(read(p.file), p.key))));
            std::printf("};\n");
            return 0;
        }
        for (const auto& p : sw::kPins) CHECK(!sw::block_of(read(p.file), p.key).empty());
        for (const sw::Scheme& s : sw::kSchemes) {
            const std::string why = sw::files_differ(s, read);
            if (!ported(s)) { CHECK(!why.empty()); continue; }
            if (!why.empty()) { ++bad; std::printf("FAIL %s: %s differs\n", s.type, why.c_str()); }
            // a changed file is seen
            CHECK(sw::files_differ(s, [&](const char* f) { std::string t = read(f); const size_t p = t.find(s.misc); if (p != std::string::npos) t.insert(t.find('{', p) + 1, " add = 1 "); return t; }) != "");
            // the odds are the sum the scheme's own block makes
            const std::string odds = sw::block_of(read(s.file), "odds_prediction"), mine = bare(body[s.type]);
            CHECK(has(odds, "add=base_odds_prediction_target_is_char_value") && has(odds, bare(std::string("add=") + s.skill_value)) &&
                  has(odds, bare(std::string("add=") + s.misc)) && has(odds, "min=0"));
            size_t adds = 0;
            for (size_t p = 0; (p = odds.find("add=", p)) != std::string::npos; ++p) ++adds;
            size_t inside = 0;
            for (const auto& x : sw::kExtras) {
                if (std::strcmp(x.type, s.type)) continue;
                const std::string v = bare(x.add), named = std::string("desc=") + x.desc;
                if (v[0] == '{') {                 // written out in the block, with its name between its two halves
                    std::string t = odds;
                    size_t p = t.find(named);
                    if (p == std::string::npos) p = t.find("desc=\"" + std::string(x.desc)), p != std::string::npos ? void(t.erase(p, named.size() + 2)) : void();
                    else t.erase(p, named.size());
                    CHECK(has(t, "add=" + v));
                    ++inside;                      // the `add` inside it
                } else {                           // a value by its name: its own block has the window's name for it
                    CHECK(has(odds, "add=" + v) && has(sw::block_of(read("common/script_values/00_scheme_values.txt"), v), named));
                }
            }
            CHECK(adds == 3 + extras(s.type) + inside);
            // one name for all that is inside the modifiers
            const std::string misc = sw::block_of(read("common/script_values/00_scheme_values.txt"), s.misc);
            size_t names = 0;
            for (size_t p = 0; (p = misc.find("desc=", p)) != std::string::npos; ++p) ++names;
            CHECK(names == 1 && has(misc, "desc=scheme_odds.misc_modifiers"));
        }
        // every named part of the first sum is in the table, with its own condition
        const std::string values = "common/script_values/00_scheme_values.txt";
        const std::string guts = sw::block_of(read(values.c_str()), "base_odds_prediction_guts_value") +
                                 sw::block_of(read(values.c_str()), "base_odds_prediction_target_is_char_value");
        size_t names = 0;
        for (size_t p = 0; (p = guts.find("desc=", p)) != std::string::npos; ++p) ++names;
        CHECK(names == 2 + sizeof sw::kParts / sizeof *sw::kParts);
        for (const auto& p : sw::kParts) {
            const size_t d = guts.find(std::string("desc=scheme_odds.") + p.desc + "}"), w = guts.find("limit={" + bare(p.when) + "}add={value=");
            CHECK(d != std::string::npos && w != std::string::npos && w < d && d - w < bare(p.when).size() + 40);
        }
    }
    std::printf(bad ? "test_scheme_window: %d FAILED\n" : "test_scheme_window: ok\n", bad);
    return bad ? 1 : 0;
}
