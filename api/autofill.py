"""
Pure-Python scarcity-first weighted matching engine (spec.md section 5).

Algorithm:
1. Preserve Locked Slots — slots where `locked == True` are kept in the
   output with their assigned discord_id, but that player is removed from
   the available signup pool.
2. Scarcity-First Ordering — remaining unlocked slots are sorted ascending
   by the number of available signups whose [choice_1, choice_2, choice_3]
   contains that slot's weapon (rare tanks/supports filled before common DPS).
3. Weighted scoring per candidate:
   total_score = pref_weight + attendance_bonus + jitter
   - pref_weight: 100 / 60 / 30 for choice_1 / choice_2 / choice_3
   - attendance_bonus: min(ctas_attended * 2, 30)
   - jitter: random.uniform(0.0, 1.0)
4. Assignment — highest-scoring available player takes the slot, their
   choice_rank (1/2/3) is recorded, they are removed from the pool. Slots
   with zero eligible candidates are marked OPEN (discord_id=None).
5. Flex Fill (optional, `allow_flex=True`) — after strict matching, leftover
   players (whose top 3 contains no remaining slot weapon) are assigned to
   leftover OPEN slots by attendance score, flagged `flex=True` with
   `choice_rank=None`. Flex never runs before strict, so it cannot steal a
   slot from a player who actually picked that weapon.
6. Preserve-assigned mode (`preserve_assigned=True`, used by the caller's
   "flex-fill OPEN slots only" action) — every already-assigned slot is kept
   as-is (like a locked slot for this run); only unassigned slots are filled.
"""

import random
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any

PREF_WEIGHTS = {1: 100, 2: 60, 3: 30}


@dataclass
class AutofillResult:
    assignments: List[Dict[str, Any]] = field(default_factory=list)
    open_slots: List[int] = field(default_factory=list)
    flex_slots: List[int] = field(default_factory=list)


class AutofillEngine:
    """Run the scarcity-first matching algorithm over an event roster."""

    def __init__(self, ctas_attended_by_player: Optional[Dict[str, int]] = None):
        self.ctas_attended_by_player = ctas_attended_by_player or {}

    def _choice_rank(self, player_builds: Dict[str, Optional[str]], weapon: str) -> Optional[int]:
        for rank, choice in ((1, player_builds.get("choice_1")),
                              (2, player_builds.get("choice_2")),
                              (3, player_builds.get("choice_3"))):
            if choice and weapon and choice.lower() == weapon.lower():
                return rank
        return None

    def run(
        self,
        roster: List[Dict[str, Any]],
        signups: List[str],
        builds: Dict[str, Dict[str, Optional[str]]],
        allow_flex: bool = True,
        preserve_assigned: bool = False,
    ) -> AutofillResult:
        """
        roster:   list of slot dicts {"slot_idx": int, "weapon": str,
                     "discord_id": str|None, "locked": bool}
        signups:  list of discord_id strings (signed-up players)
        builds:   dict discord_id -> {"choice_1": weapon|None,
                     "choice_2": weapon|None, "choice_3": weapon|None}
        allow_flex: after strict top-3 matching, fill leftover OPEN slots
                      with leftover players (flagged flex=True).
        preserve_assigned: keep every already-assigned slot untouched this
                      run (only unassigned slots are filled); locked slots
                      are always preserved either way.
        """
        result = AutofillResult()
        # Track assignments by slot_idx (preserved slots keep their assignment).
        assignments: Dict[int, Dict[str, Any]] = {}

        def is_preserved(slot) -> bool:
            return bool(slot.get("locked")) or bool(preserve_assigned and slot.get("discord_id"))

        # Available pool: signups minus players already preserved on a slot.
        available: List[str] = list(signups)
        for slot in roster:
            if is_preserved(slot) and slot.get("discord_id"):
                if slot["discord_id"] in available:
                    available.remove(slot["discord_id"])

        # Preserved slots are kept as-is (`flex` = assigned player did not
        # pick this weapon in their top 3).
        for slot in roster:
            if is_preserved(slot):
                pid = slot.get("discord_id")
                rank = self._choice_rank(builds.get(pid, {}), slot["weapon"]) if pid else None
                assignments[slot["slot_idx"]] = {
                    "slot_idx": slot["slot_idx"],
                    "weapon": slot["weapon"],
                    "discord_id": pid,
                    "choice_rank": rank,
                    "locked": bool(slot.get("locked")),
                    "flex": bool(pid and rank is None),
                }

        def eligible_for(weapon: str) -> List[str]:
            """Available players whose builds contain `weapon` in any choice."""
            return [
                pid for pid in available
                if self._choice_rank(builds.get(pid, {}), weapon) is not None
            ]

        # Scarcity: count of eligible players per weapon.
        def scarcity(weapon: str) -> int:
            return len(eligible_for(weapon))

        # Unlocked slots, sorted ascending by scarcity.
        unlocked = [s for s in roster if not is_preserved(s)]
        unlocked.sort(key=lambda s: scarcity(s["weapon"]))

        for slot in unlocked:
            weapon = slot["weapon"]
            candidates = eligible_for(weapon)
            if not candidates:
                # OPEN slot: no eligible candidate.
                assignments[slot["slot_idx"]] = {
                    "slot_idx": slot["slot_idx"],
                    "weapon": weapon,
                    "discord_id": None,
                    "choice_rank": None,
                    "locked": False,
                    "flex": False,
                }
                result.open_slots.append(slot["slot_idx"])
                continue

            # Score each candidate and pick the highest.
            best_pid = None
            best_rank = None
            best_score = float("-inf")
            for pid in candidates:
                rank = self._choice_rank(builds.get(pid, {}), weapon)
                pref_weight = PREF_WEIGHTS.get(rank, 30)
                ctas = self.ctas_attended_by_player.get(pid, 0)
                attendance_bonus = min(ctas * 2, 30)
                jitter = random.uniform(0.0, 1.0)
                score = pref_weight + attendance_bonus + jitter
                if score > best_score:
                    best_score = score
                    best_pid = pid
                    best_rank = rank

            # Assign: remove from available pool.
            available.remove(best_pid)
            assignments[slot["slot_idx"]] = {
                "slot_idx": slot["slot_idx"],
                "weapon": weapon,
                "discord_id": best_pid,
                "choice_rank": best_rank,
                "locked": False,
                "flex": False,
            }

        # Flex fill: leftover players -> leftover OPEN slots. Strict matching
        # already ran, so nobody loses a slot they actually picked to a flex
        # assignment. Score is attendance-only (no preference applies).
        if allow_flex and available and result.open_slots:
            for slot_idx in sorted(result.open_slots):
                if not available:
                    break
                slot = next(s for s in roster if s["slot_idx"] == slot_idx)
                best_pid, best_score = None, float("-inf")
                for pid in available:
                    score = min((self.ctas_attended_by_player.get(pid, 0) or 0) * 2, 30) + random.uniform(0.0, 1.0)
                    if score > best_score:
                        best_pid, best_score = pid, score
                available.remove(best_pid)
                assignments[slot_idx] = {
                    "slot_idx": slot_idx,
                    "weapon": slot["weapon"],
                    "discord_id": best_pid,
                    "choice_rank": None,
                    "locked": bool(slot.get("locked")),
                    "flex": True,
                }
                result.flex_slots.append(slot_idx)
            result.open_slots = sorted(set(result.open_slots) - set(result.flex_slots))

        # Emit in slot_idx order.
        for idx in sorted(assignments):
            result.assignments.append(assignments[idx])
        return result
