# SPDX-License-Identifier: GPL-3.0-or-later
"""Feature 0x1000 — the older Battery Status used by some Logitech keyboards."""

from __future__ import annotations

from dataclasses import dataclass

from mousemaster.hidpp.constants import FeatureID
from mousemaster.hidpp.features.base import Feature

_GET_STATUS = 0x00


@dataclass(frozen=True)
class LegacyBatteryStatus:
    percentage: int | None
    charging: bool
    status_code: int


class BatteryStatus(Feature):
    FEATURE_ID = int(FeatureID.BATTERY_STATUS)

    def get_status(self) -> LegacyBatteryStatus:
        response = self._call(_GET_STATUS)
        if len(response) < 3:
            raise ValueError("short battery status reply")
        level = int(response[0])
        status = int(response[2])
        percentage = level if 0 < level <= 100 else None
        # 0 = discharging, 1 = recharging, 2 = almost full, 3 = full,
        # 4 = slow recharge, 5/6 = battery errors.
        charging = status in (1, 2, 4)
        return LegacyBatteryStatus(percentage=percentage, charging=charging, status_code=status)
