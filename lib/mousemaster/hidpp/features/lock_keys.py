# SPDX-License-Identifier: GPL-3.0-or-later
"""Feature 0x4220 — Lock Key State (Num Lock, Caps Lock, Scroll Lock)."""

from __future__ import annotations

from dataclasses import dataclass

from mousemaster.hidpp.constants import FeatureID
from mousemaster.hidpp.features.base import Feature

_GET_STATE = 0x00


@dataclass(frozen=True)
class LockState:
    num_lock: bool
    caps_lock: bool
    scroll_lock: bool


def lock_state_from_mask(mask: int) -> LockState:
    """Decode byte 0 of getLockState / an unsolicited lock-state report."""
    value = int(mask) & 0xFF
    return LockState(
        num_lock=bool(value & 0x01),
        caps_lock=bool(value & 0x02),
        scroll_lock=bool(value & 0x04),
    )


class LockKeyState(Feature):
    FEATURE_ID = int(FeatureID.LOCK_KEY_STATE)

    def read(self) -> LockState:
        response = self._call(_GET_STATE)
        if not response:
            raise ValueError("empty lock key state reply")
        return lock_state_from_mask(response[0])
