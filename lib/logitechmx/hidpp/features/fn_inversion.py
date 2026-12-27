# SPDX-License-Identifier: GPL-3.0-or-later
"""Keyboard Fn inversion: 0x40A3 (multi-host), 0x40A2 and 0x40A0.

Inversion on means a bare F-key performs its printed media function; inversion
off means it sends F1-F12. Logitech MX Widget presents this as "Fn lock (F1-F12
first)", where Fn lock on == inversion off.
"""

from __future__ import annotations

from dataclasses import dataclass

from logitechmx.hidpp.constants import FeatureID
from logitechmx.hidpp.device import Hidpp20Device, HidppError, NoResponse

MULTI_HOST = int(FeatureID.FN_INVERSION_MULTI_HOST)
WITH_DEFAULT = int(FeatureID.FN_INVERSION_WITH_DEFAULT)
LEGACY = int(FeatureID.FN_INVERSION)
HOSTS_INFO = int(FeatureID.HOSTS_INFO)

_API_GET = 0x00
_API_SET = 0x01


@dataclass(frozen=True)
class FnLockState:
    feature: str
    supported: bool
    fn_lock: bool
    default_fn_lock: bool | None


class FnInversion:
    def __init__(self, device: Hidpp20Device) -> None:
        self.device = device

    def feature_id(self) -> int | None:
        for fid in (MULTI_HOST, WITH_DEFAULT, LEGACY):
            try:
                if self.device.supports(fid):
                    return fid
            except (HidppError, NoResponse):
                continue
        return None

    def read(self) -> FnLockState:
        fid = self.feature_id()
        if fid is None:
            return FnLockState("", False, False, None)

        if fid == MULTI_HOST:
            response = bytes(self.device.call(fid, _API_GET, bytes([0xFF, 0, 0])))
            if len(response) < 2 or response[1] not in (0, 1):
                raise ValueError("invalid Fn inversion reply")
            default = None
            if len(response) > 2 and response[2] in (0, 1):
                default = not bool(response[2])
            return FnLockState(
                feature=f"0x{fid:04X}",
                supported=True,
                fn_lock=not bool(response[1]),
                default_fn_lock=default,
            )

        response = bytes(self.device.call(fid, _API_GET, bytes([0, 0, 0])))
        if not response:
            raise ValueError("empty Fn inversion reply")
        if fid == WITH_DEFAULT:
            state = response[0]
            default = response[1] if len(response) > 1 and response[1] in (0, 1) else None
            if state not in (0, 1):
                raise ValueError("invalid Fn inversion reply")
            return FnLockState(
                feature=f"0x{fid:04X}",
                supported=True,
                fn_lock=not bool(state),
                default_fn_lock=None if default is None else not bool(default),
            )
        state = response[0] & 0x0F
        if state not in (0, 1):
            raise ValueError("invalid Fn inversion reply")
        return FnLockState(f"0x{fid:04X}", True, not bool(state), None)

    def _current_host(self) -> int:
        try:
            response = bytes(self.device.call(HOSTS_INFO, 0x00))
        except (HidppError, NoResponse):
            return 0xFF
        return response[3] if len(response) > 3 else 0xFF

    def set(self, fn_lock: bool) -> FnLockState:
        fid = self.feature_id()
        if fid is None:
            raise NoResponse("this keyboard has no Fn inversion feature")
        inversion = 0 if fn_lock else 1

        if fid == MULTI_HOST:
            # The MX Keys S firmware ignores 0xFF writes, so address the host
            # reported by HostsInfo explicitly and verify the read-back.
            host = self._current_host()
            self.device.call(fid, _API_SET, bytes([host, inversion, 0]))
            state = self.read()
            if state.fn_lock != fn_lock and host != 0xFF:
                self.device.call(fid, _API_SET, bytes([0xFF, inversion, 0]))
                state = self.read()
            return state

        self.device.call(fid, _API_SET, bytes([inversion, 0, 0]))
        return self.read()
