// birth_date.h: a character's day of birth, told only when it agrees with the age the game gives him.
//
// character::BIRTH_DATE (+0x60) is the raw date the script's year of birth is taken from. The 16-bit number at +0x6C was
// served in its place: it is -1 on whoever was asked, so every reply said "birth_date": -1, and a listing sorted by age was in no order.
//
// Header-only and engine-free: test_game_date.cpp.
#pragma once

#include <cstdint>

#include "game_date.h"

namespace bridge::birth_date {

//: whole years from one raw date to another (every year of the game has 365 days)
inline int32_t years(int32_t from, int32_t to) {
    return (ck3::game_date::raw_to_total_days(to) - ck3::game_date::raw_to_total_days(from)) / ck3::game_date::DAYS_PER_YEAR;
}

//: does `born` make a living character `age` years old today. The age is a number the game keeps and raises on birthdays,
//: and it is not always the years between the two dates: the day before a birthday it already counts it, and a birthday on
//: the day after a save was loaded is not counted (the 1098.10.10 save, loaded on 09.15: all 14 people asked who were born
//: on 10.11 a year more, all 15 born on 09.16 a year less, nobody else). Their day of birth is as good as anyone's.
inline bool agrees(int32_t born, int32_t today, int32_t age) {
    if (born <= 0 || today < born || age < 0) return false;
    const int32_t y = years(born, today);
    return age == y || age == y - 1 || age == years(born, today + ck3::game_date::TICKS_PER_DAY);
}

}  // namespace bridge::birth_date
