// cb_price_file.h — a casus belli's price, read from the player's own game files.
//
// The library holds no price of its own: a row (cb_prices_<version>.inc) names the casus belli, the file it stands in and
// the SHA-256 of its two values as the files of the version this library is built for have them. The values are taken
// from the file beside the running game and used only when they hash to the row's: any other text is not run and
// tells no price.
#pragma once

#include <string>
#include <string_view>

#include "os/sha256.h"
#include "script_templates.h"

namespace bridge::script_tpl {

//: The text without its byte-order mark and comments, every run of white space one blank (scripts/gen_cb_prices.py folds the same way).
inline std::string fold_script(std::string_view t) {
    if (t.substr(0, 3) == "\xEF\xBB\xBF") t.remove_prefix(3);
    std::string o;
    bool gap = false;
    for (size_t i = 0; i < t.size(); ++i) {
        if (t[i] == '#')
            while (i < t.size() && t[i] != '\n') ++i;
        if (i >= t.size()) break;
        if (t[i] == ' ' || (t[i] >= '\t' && t[i] <= '\r')) { gap = true; continue; }
        if (gap && !o.empty()) o += ' ';
        gap = false;
        o += t[i];
    }
    return o;
}

//: The value of the last `key` at depth `at` of folded text: its block, braces and all, or its one word. "" = none.
inline std::string_view script_value(std::string_view t, std::string_view key, int at) {
    std::string_view found;
    int depth = 0;
    auto word = [](char c) {
        return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '_' || c == '.' || c == ':' || c == '@';
    };
    for (size_t i = 0; i < t.size(); ++i) {
        if (t[i] == '{') { ++depth; continue; }
        if (t[i] == '}') { --depth; continue; }
        if (depth != at || t.compare(i, key.size(), key) != 0 || (i && word(t[i - 1]))) continue;
        size_t v = i + key.size();
        if (v < t.size() && t[v] == ' ') ++v;
        if (v >= t.size() || t[v] != '=') continue;
        if (++v < t.size() && t[v] == ' ') ++v;
        size_t e = v;
        if (v < t.size() && t[v] == '{') {
            int d = 0;
            for (; e < t.size(); ++e) {
                if (t[e] == '{') ++d;
                if (t[e] == '}' && --d == 0) { ++e; break; }
            }
            if (d != 0) return {};
        } else {
            while (e < t.size() && t[e] != ' ' && t[e] != '}') ++e;
        }
        found = t.substr(v, e - v);
        if (e > i) i = e - 1;
    }
    return found;
}

//: The row's two values out of its file's text; known only when they hash to the row's.
inline CbPriceText price_from_file(std::string_view file_text, const CbPrice& row) {
    const std::string t = fold_script(file_text);
    const std::string_view cost = script_value(script_value(t, row.cb, 0), "cost", 1);
    CbPriceText out;
    out.prestige = script_value(cost, "prestige", 1);
    out.piety = script_value(cost, "piety", 1);
    const std::string both = out.prestige + "\n" + out.piety;
    char hex[65];
    os::sha256_hex(both.data(), both.size(), hex);
    if (std::string_view(hex) != row.sha256) return {};
    out.known = true;
    return out;
}

}  // namespace bridge::script_tpl
