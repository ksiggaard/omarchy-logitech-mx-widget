# SPDX-License-Identifier: GPL-3.0-or-later
"""Feature 0x4531 — MultiPlatform (host OS mode: Windows/Linux, macOS, ...)."""

from __future__ import annotations

from dataclasses import dataclass

from mousemaster.hidpp.constants import FeatureID
from mousemaster.hidpp.features.base import Feature

_GET_INFO = 0x00
_GET_DESCRIPTOR = 0x01
_GET_HOST_PLATFORM = 0x02
_SET_HOST_PLATFORM = 0x03

OS_TIZEN = 0x0001
OS_WINDOWS = 0x0100
OS_WINDOWS_EMBEDDED = 0x0200
OS_LINUX = 0x0400
OS_CHROME = 0x0800
OS_ANDROID = 0x1000
OS_MACOS = 0x2000
OS_IOS = 0x4000
OS_WEBOS = 0x8000

#: Modes the panel exposes. Windows and Linux share one firmware platform.
MODE_WINDOWS = "windows"
MODE_MAC = "mac"
SUPPORTED_MODES = (MODE_WINDOWS, MODE_MAC)

CAP_SET_HOST_PLATFORM = 0x0200
CAP_OS_DETECTION = 0x0100


@dataclass(frozen=True)
class PlatformDescriptor:
    platform_index: int
    descriptor_index: int
    os_mask: int
    from_version: int
    from_revision: int
    to_version: int
    to_revision: int


@dataclass(frozen=True)
class PlatformOption:
    mode: str
    platform_index: int
    os_mask: int


@dataclass(frozen=True)
class PlatformState:
    supported: bool
    can_set: bool
    host: int
    platform_index: int | None
    mode: str
    source: int
    auto_platform_index: int | None
    options: tuple[PlatformOption, ...]


def mode_for_mask(os_mask: int) -> str:
    """Map an OS bitmask to the two panel modes; mixed/other masks stay unknown."""
    mask = int(os_mask)
    windows = bool(mask & (OS_WINDOWS | OS_WINDOWS_EMBEDDED | OS_LINUX | OS_CHROME))
    mac = bool(mask & OS_MACOS)
    if windows and not mac:
        return MODE_WINDOWS
    if mac and not windows:
        return MODE_MAC
    return ""


class MultiPlatform(Feature):
    FEATURE_ID = int(FeatureID.MULTIPLATFORM)

    def _read_descriptors(self, count: int) -> list[PlatformDescriptor]:
        descriptors: list[PlatformDescriptor] = []
        for index in range(max(0, min(count, 16))):
            response = bytes(self._call(_GET_DESCRIPTOR, bytes([index, 0, 0])))
            if len(response) < 8:
                continue
            descriptors.append(
                PlatformDescriptor(
                    platform_index=response[0],
                    descriptor_index=response[1],
                    os_mask=int.from_bytes(response[2:4], "big"),
                    from_version=response[4],
                    from_revision=response[5],
                    to_version=response[6],
                    to_revision=response[7],
                )
            )
        return descriptors

    def read(self) -> PlatformState:
        info = bytes(self._call(_GET_INFO, bytes([0, 0, 0])))
        if len(info) < 7:
            raise ValueError("short MultiPlatform info reply")
        capabilities = int.from_bytes(info[0:2], "big")
        can_set = bool(capabilities & CAP_SET_HOST_PLATFORM)
        descriptor_count = info[3]
        host = info[5]
        current_index = info[6] if info[6] != 0xFF else None

        descriptors = self._read_descriptors(descriptor_count)
        options: list[PlatformOption] = []
        seen: set[int] = set()
        for descriptor in descriptors:
            mode = mode_for_mask(descriptor.os_mask)
            if mode == "" or descriptor.platform_index in seen or any(o.mode == mode for o in options):
                continue
            seen.add(descriptor.platform_index)
            options.append(
                PlatformOption(
                    mode=mode,
                    platform_index=descriptor.platform_index,
                    os_mask=descriptor.os_mask,
                )
            )
        options.sort(key=lambda item: 0 if item.mode == MODE_WINDOWS else 1)

        # Read the selected platform for the current host. Some firmware answers
        # 0xFF correctly and some only answers the explicit slot, so fall back.
        host_platform = b""
        for selector in (host, 0xFF):
            try:
                host_platform = bytes(self._call(_GET_HOST_PLATFORM, bytes([selector, 0, 0])))
                if len(host_platform) >= 3:
                    break
            except Exception:  # noqa: BLE001 - try the fallback selector
                continue
        platform_index = None
        source = 0
        auto_index = None
        if len(host_platform) >= 3:
            if host_platform[2] != 0xFF:
                platform_index = host_platform[2]
            source = host_platform[3] if len(host_platform) > 3 else 0
            if len(host_platform) > 4 and host_platform[4] != 0xFF:
                auto_index = host_platform[4]
        mode = next((item.mode for item in options if item.platform_index == platform_index), "")
        return PlatformState(
            supported=True,
            can_set=can_set,
            host=host,
            platform_index=platform_index,
            mode=mode,
            source=source,
            auto_platform_index=auto_index,
            options=tuple(options),
        )

    def set_mode(self, mode: str) -> PlatformState:
        state = self.read()
        if not state.can_set:
            raise ValueError("this keyboard does not let software select the host platform")
        option = next((item for item in state.options if item.mode == mode), None)
        if option is None:
            raise ValueError(f"the keyboard does not offer platform mode {mode!r}")
        # Options+ addresses the current host slot explicitly and does not rely
        # on the reply; read back afterwards to confirm.
        self._call(_SET_HOST_PLATFORM, bytes([state.host, option.platform_index, 0]))
        return self.read()
