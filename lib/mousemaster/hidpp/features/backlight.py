# SPDX-License-Identifier: GPL-3.0-or-later
"""Feature 0x1982 — Backlight2 for MX Keys and MX Mechanical keyboards.

Layout follows the hardware-verified implementations in Solaar and OpenLogi.
Read and write payloads use different layouts: a read returns two option bytes
(low options + capability flags), while a write carries options and the mode
in one byte and leaves the effect untouched with 0xFF.
"""

from __future__ import annotations

from dataclasses import dataclass

from mousemaster.hidpp.constants import FeatureID
from mousemaster.hidpp.device import HidppError, NoResponse
from mousemaster.hidpp.features.base import Feature

_GET_CONFIG = 0x00
_SET_CONFIG = 0x01
_GET_INFO = 0x02
_EFFECT_UNCHANGED = 0xFF
_EFFECT_STATIC = 0x00

MODE_NONE = 0
MODE_AUTO = 1
MODE_TEMP_MANUAL = 2
MODE_PERMANENT_MANUAL = 3


@dataclass(frozen=True)
class BacklightConfig:
    raw: bytes
    enabled: bool
    options: int
    capabilities: int
    mode: int
    effect: int
    level: int
    hands_out: int
    hands_in: int
    powered: int
    not_powered: int

    @property
    def auto_supported(self) -> bool:
        return bool(self.capabilities & 0x08)

    @property
    def temp_manual_supported(self) -> bool:
        return bool(self.capabilities & 0x10)

    @property
    def permanent_manual_supported(self) -> bool:
        return bool(self.capabilities & 0x20)

    @property
    def manual_supported(self) -> bool:
        return self.permanent_manual_supported or self.temp_manual_supported

    @property
    def battery_save(self) -> bool:
        return bool(self.options & 0x04)

    @property
    def battery_save_supported(self) -> bool:
        return bool(self.capabilities & 0x04)


@dataclass(frozen=True)
class BacklightInfo:
    levels: int
    current_level: int
    status: int
    effect: int
    oob_hands_out: int
    oob_hands_in: int
    oob_powered: int
    oob_not_powered: int


class Backlight2(Feature):
    FEATURE_ID = int(FeatureID.BACKLIGHT2)

    def get_config(self) -> BacklightConfig:
        response = bytes(self._call(_GET_CONFIG))
        if len(response) < 6:
            raise ValueError("short backlight configuration reply")
        padded = response.ljust(16, b"\x00")
        return BacklightConfig(
            raw=padded,
            enabled=bool(padded[0] & 0x01),
            options=padded[1],
            capabilities=padded[2],
            mode=(padded[1] >> 3) & 0x03,
            effect=int.from_bytes(padded[3:5], "little"),
            level=padded[5],
            hands_out=int.from_bytes(padded[6:8], "little"),
            hands_in=int.from_bytes(padded[8:10], "little"),
            powered=int.from_bytes(padded[10:12], "little"),
            not_powered=int.from_bytes(padded[12:14], "little"),
        )

    def get_info(self) -> BacklightInfo | None:
        """Live levels/status; only feature version 3 implements this."""
        try:
            response = bytes(self._call(_GET_INFO))
        except (HidppError, NoResponse):
            return None
        if len(response) < 4:
            return None
        padded = response.ljust(12, b"\x00")
        return BacklightInfo(
            levels=padded[0],
            current_level=padded[1],
            status=padded[2],
            effect=padded[3],
            oob_hands_out=int.from_bytes(padded[4:6], "little"),
            oob_hands_in=int.from_bytes(padded[6:8], "little"),
            oob_powered=int.from_bytes(padded[8:10], "little"),
            oob_not_powered=int.from_bytes(padded[10:12], "little"),
        )

    def set_config(
        self,
        current: BacklightConfig,
        *,
        enabled: bool,
        mode: int,
        level: int,
        battery_save: bool,
    ) -> None:
        """Write a complete configuration, preserving effect and timers."""
        options = (current.options & 0xE0) | (current.options & 0x03)
        options = (options & ~0x18) | ((mode & 0x03) << 3)
        if battery_save:
            options |= 0x04
        else:
            options &= ~0x04
        payload = bytearray(16)
        payload[0] = 1 if enabled else 0
        payload[1] = options & 0xFF
        # Version 3 keyboards (MX Keys S / Mini, MX Mechanical) can be left in
        # a reactive effect that ignores a held brightness level. Selecting
        # the plain static effect makes the level control visibly act on the
        # LEDs. Older Backlight2 versions keep their existing effect.
        payload[2] = _EFFECT_STATIC if self.version >= 3 else _EFFECT_UNCHANGED
        payload[3] = max(0, min(255, int(level))) & 0xFF
        payload[4:6] = current.hands_out.to_bytes(2, "little")
        payload[6:8] = current.hands_in.to_bytes(2, "little")
        payload[8:10] = current.powered.to_bytes(2, "little")
        payload[10:12] = current.not_powered.to_bytes(2, "little")
        self._call(_SET_CONFIG, bytes(payload))
