// include/council_holder.h: who sits in a council seat, ONE definition for query_council, query_council_tasks
// and appoint_councillor.
//
// A council seat's object (CActiveCouncilTask, re/offsets/ck3_offsets.h active_council_task) carries:
//   +0x38 COUNCIL_POS_COUNCILLOR_ID  `owner`: who sits there now; 0xFFFFFF: nobody;
//   +0x30 LAST_APPOINTED_COUNCILLOR  `last_appointed_councillor`: whom the ruler appointed last. It stays when he
//                                    dies or leaves, and it is empty on a seat nobody was ever appointed to by hand.
// The second was taken for the seat's "display" holder and asked first, so a seat its councillor had left showed him
// still in it, not `vacant`: 86 of 2,752 seats against the save of 1098.10.10, each of them the save's
// last_appointed_councillor; where both are set and the seat is filled they are the same person (1,359 of 1,359).
#pragma once
#include <cstdint>

namespace council_holder {

inline bool is_id(uint32_t v) { return v != 0 && v != 0xFFFFFFu; }

// The seat's holder from its raw `owner` (masked here to 24 bits); 0xFFFFFF for an empty seat.
inline uint32_t resolve(uint32_t owner_raw) {
    const uint32_t s = owner_raw & 0xFFFFFFu;
    return is_id(s) ? s : 0xFFFFFFu;
}

}  // namespace council_holder
