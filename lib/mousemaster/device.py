# SPDX-License-Identifier: GPL-3.0-or-later
"""Discovery and high-level features of Logitech HID++ mice and keyboards."""

from __future__ import annotations

import errno
import logging
import os
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

from mousemaster import keyboard as keyboard_domain
from mousemaster.hidpp.constants import FeatureID
from mousemaster.hidpp.device import Hidpp20Device, HidppError, NoResponse
from mousemaster.hidpp.features.battery import UnifiedBattery
from mousemaster.hidpp.features.battery_status import BatteryStatus as LegacyBattery
from mousemaster.hidpp.features.backlight import Backlight2
from mousemaster.hidpp.features.controls import ReprogControls
from mousemaster.hidpp.features.fn_inversion import FnInversion
from mousemaster.hidpp.features.haptic import Haptic
from mousemaster.hidpp.features.info import DeviceFriendlyName, DeviceName, DeviceType
from mousemaster.hidpp.features.lock_keys import LockKeyState
from mousemaster.hidpp.features.multi_platform import SUPPORTED_MODES, MultiPlatform
from mousemaster.hidpp.features.scroll import (
    ClassicSmartShift,
    HiResWheel,
    SmartShift,
    ThumbWheel,
    WheelMode,
)
from mousemaster.hidpp.transport import HidrawTransport, HidrawNode, discover_nodes

logger = logging.getLogger(__name__)

RECEIVER_INDEXES = range(1, 7)
DIRECT_INDEX = 0xFF

#: USB product IDs of Logitech receivers (Bolt, Unifying, nano).
RECEIVER_PRODUCTS = frozenset({0xC548, 0xC52B, 0xC532, 0xC539, 0xC534, 0xC517, 0xC52F, 0xC521})
MOUSE_KINDS = (DeviceType.MOUSE, DeviceType.TOUCHPAD, DeviceType.TRACKBALL)
KEYBOARD_KINDS = (DeviceType.KEYBOARD, DeviceType.NUMPAD)

#: Software IDs are 4 bits. The daemon allocates session slots from
#: SESSION_SOFTWARE_IDS and uses PROBE_SOFTWARE_ID for discovery, while short
#: lived CLI diagnostics use 1..5 derived from the process id. Keeping these
#: apart stops one process mistaking another's replies for its own.
PROBE_SOFTWARE_ID = 15
SESSION_SOFTWARE_IDS = (14, 13, 12, 11, 9, 8, 7, 6)


def _process_software_id() -> int:
    return 1 + (os.getpid() % 5)


@dataclass(frozen=True)
class DeviceIdentity:
    name: str
    friendly_name: str
    kind: DeviceType
    node: Path
    device_index: int

    @property
    def is_mouse(self) -> bool:
        return self.kind in MOUSE_KINDS

    @property
    def is_keyboard(self) -> bool:
        return self.kind in KEYBOARD_KINDS

    @property
    def device_kind(self) -> str:
        return "keyboard" if self.is_keyboard else "mouse"

    @property
    def display_name(self) -> str:
        # DeviceName is the marketing model name ("MX Mechanical Mini");
        # DeviceFriendlyName is often an abbreviated firmware label
        # ("MX MCHNCL M"), so use it only when DeviceName is empty.
        return self.name or self.friendly_name

    @property
    def connection(self) -> str:
        return "direct" if self.device_index == DIRECT_INDEX else "receiver"

    @property
    def form_factor(self) -> str:
        return keyboard_domain.keyboard_form_factor(self.display_name) if self.is_keyboard else ""

    @property
    def endpoint_key(self) -> str:
        return f"{self.node.name}:{self.device_index}"


class LogiDevice:
    """One Logitech device reachable over a HID++ transport."""

    def __init__(
        self,
        transport: HidrawTransport,
        device_index: int,
        *,
        identity: DeviceIdentity | None = None,
        software_id: int | None = None,
    ) -> None:
        self.transport = transport
        self.device_index = device_index
        self.hidpp = Hidpp20Device(
            transport, device_index, software_id=software_id or _process_software_id()
        )
        self._identity = identity

    @cached_property
    def identity(self) -> DeviceIdentity:
        if self._identity is not None:
            return self._identity
        names = DeviceName(self.hidpp)
        friendly = DeviceFriendlyName(self.hidpp)
        self._identity = DeviceIdentity(
            name=names.get_name(),
            friendly_name=friendly.get_name() if friendly.available else "",
            kind=names.get_type(),
            node=self.transport.path,
            device_index=self.device_index,
        )
        return self._identity

    @property
    def name(self) -> str:
        return self.identity.display_name

    @property
    def connection(self) -> str:
        return self.identity.connection

    @property
    def kind(self) -> str:
        return self.identity.device_kind

    @property
    def fileno(self) -> int:
        return self.transport.fileno

    def _feature(self, cls):
        feature = cls(self.hidpp)
        return feature if feature.available else None

    @cached_property
    def control_infos(self):
        """Static HID++ control table, read once per connection.

        ReprogControls.listControls sends one HID++ request per control
        (dozens on a keyboard), so re-reading it on every state publish or
        health check made the event loop block for seconds.
        """
        controls = self.controls
        if controls is None:
            return []
        try:
            return controls.list_controls()
        except (HidppError, NoResponse, OSError, ValueError):
            return []

    @cached_property
    def unified_battery(self) -> UnifiedBattery | None:
        return self._feature(UnifiedBattery)

    @cached_property
    def legacy_battery(self) -> LegacyBattery | None:
        return self._feature(LegacyBattery)

    def read_battery(self) -> tuple[int | None, bool] | None:
        """Return (percentage or None, charging) using 0x1004 then 0x1000."""
        if self.unified_battery is not None:
            try:
                status = self.unified_battery.get_status()
                return status.percentage, bool(status.is_charging)
            except (HidppError, NoResponse, OSError, ValueError):
                pass
        if self.legacy_battery is not None:
            try:
                status = self.legacy_battery.get_status()
                return status.percentage, status.charging
            except (HidppError, NoResponse, OSError, ValueError):
                pass
        return None

    def close(self) -> None:
        self.transport.close()


class MouseDevice(LogiDevice):
    """A Logitech mouse with scroll, controls and haptic features."""

    @cached_property
    def wheel(self) -> HiResWheel | None:
        return self._feature(HiResWheel)

    @cached_property
    def smartshift(self) -> SmartShift | ClassicSmartShift | None:
        # MX Master 4 / Anywhere 3S expose SmartShift Enhanced (0x2111);
        # MX Master 3 uses the older 0x2110 feature.
        enhanced = self._feature(SmartShift)
        if enhanced is not None:
            return enhanced
        return self._feature(ClassicSmartShift)

    @cached_property
    def thumbwheel(self) -> ThumbWheel | None:
        return self._feature(ThumbWheel)

    @cached_property
    def controls(self) -> ReprogControls | None:
        return self._feature(ReprogControls)

    @cached_property
    def haptic(self) -> Haptic | None:
        return self._feature(Haptic)

    def toggle_wheel_mode(self) -> str:
        """Flip between ratchet and free-spin through SmartShift 0x2111."""
        if self.smartshift is None:
            raise NoResponse("this mouse has no SmartShift feature")
        state = self.smartshift.get_state()
        target = WheelMode.FREESPIN if state.mode is WheelMode.RATCHET else WheelMode.RATCHET
        self.smartshift.set_state(mode=target)
        logger.info("wheel mode -> %s", target.name)
        return target.name


class KeyboardDevice(LogiDevice):
    """A Logitech keyboard with Backlight2, Fn inversion and remappable keys."""

    @cached_property
    def controls(self) -> ReprogControls | None:
        return self._feature(ReprogControls)

    @cached_property
    def backlight(self) -> Backlight2 | None:
        return self._feature(Backlight2)

    @cached_property
    def fn_inversion(self) -> FnInversion:
        return FnInversion(self.hidpp)

    @cached_property
    def lock_keys(self) -> LockKeyState | None:
        return self._feature(LockKeyState)

    @cached_property
    def multiplatform(self) -> MultiPlatform | None:
        return self._feature(MultiPlatform)

    def read_locks(self) -> dict | None:
        if self.lock_keys is None:
            return None
        return keyboard_domain.lock_state_dict(self.lock_keys.read())

    def read_platform(self) -> dict | None:
        if self.multiplatform is None:
            return None
        try:
            return keyboard_domain.platform_state_dict(self.multiplatform.read())
        except (HidppError, NoResponse, OSError, ValueError):
            return None

    def apply_os_mode(self, override: str | None) -> tuple[bool, dict | None]:
        """Read host-OS mode and, when an override is set, select it."""
        if self.multiplatform is None:
            return False, None
        try:
            state = self.multiplatform.read()
            changed = False
            if override in SUPPORTED_MODES and state.can_set and state.mode != override:
                state = self.multiplatform.set_mode(override)
                changed = True
            return changed, keyboard_domain.platform_state_dict(state)
        except (HidppError, NoResponse, OSError, ValueError):
            return False, self.read_platform()

    def list_keys(self) -> list[dict]:
        try:
            return keyboard_domain.list_keyboard_keys(self.controls, self.control_infos)
        except (HidppError, NoResponse, OSError):
            return []

    def read_backlight_state(self) -> dict | None:
        if self.backlight is None:
            return None
        return keyboard_domain.read_backlight_state(self.backlight)

    def apply_backlight(self, overrides: dict) -> tuple[bool, dict | None]:
        if self.backlight is None:
            return False, None
        return keyboard_domain.apply_backlight(self.backlight, overrides)

    def read_fn_state(self) -> dict | None:
        try:
            state = self.fn_inversion.read()
        except (HidppError, NoResponse, OSError, ValueError):
            return None
        if not state.supported:
            return None
        return keyboard_domain.fn_state_dict(state)

    def apply_fn_lock(self, override: bool | None) -> tuple[bool, dict | None]:
        try:
            changed, state = keyboard_domain.apply_fn_lock(self.fn_inversion, override)
        except (HidppError, NoResponse, OSError, ValueError):
            return False, self.read_fn_state()
        return changed, state


@dataclass(frozen=True)
class DiscoveredDevice:
    identity: DeviceIdentity
    kind: str
    node: Path
    index: int

    @property
    def key(self) -> str:
        return self.identity.endpoint_key


@dataclass
class Inventory:
    devices: list[DiscoveredDevice] = field(default_factory=list)
    permission_denied: bool = False
    hidpp_nodes: int = 0
    error: str = ""

    @property
    def mouse(self) -> DiscoveredDevice | None:
        return next((item for item in self.devices if item.kind == "mouse"), None)

    @property
    def keyboards(self) -> list[DiscoveredDevice]:
        return [item for item in self.devices if item.kind == "keyboard"]


# Backwards-compatible name used by older call sites.
Discovery = Inventory


def open_discovered(discovered: DiscoveredDevice, *, software_id: int | None = None) -> LogiDevice:
    transport = HidrawTransport(discovered.node)
    transport.open()
    cls = KeyboardDevice if discovered.kind == "keyboard" else MouseDevice
    return cls(
        transport,
        discovered.index,
        identity=discovered.identity,
        software_id=software_id,
    )


def _is_receiver_node(node: HidrawNode) -> bool:
    return node.product_id in RECEIVER_PRODUCTS or "receiver" in node.name.lower()


def _probe_identity(
    transport: HidrawTransport, index: int, *, timeout: float = 0.4
) -> DeviceIdentity | None:
    device = LogiDevice(transport, index, software_id=PROBE_SOFTWARE_ID)
    device.hidpp.timeout = timeout
    device.hidpp.retries = 0
    try:
        if device.hidpp.feature_index(int(FeatureID.DEVICE_NAME)) is None:
            return None
        identity = device.identity
    except (NoResponse, HidppError, OSError, ValueError):
        return None
    if identity.is_mouse or identity.is_keyboard:
        return identity
    return None


def discover_all(
    skip_keys: set[str] | None = None,
    *,
    include_receivers: bool = True,
    patient: bool = False,
) -> Inventory:
    """Find mice and keyboards across Logitech receivers and Bluetooth.

    ``skip_keys`` are endpoints a daemon session already owns; skipping them
    keeps periodic rescans fast and avoids sending competing requests to a
    device that is already being polled. ``include_receivers=False`` leaves
    receiver nodes alone, so a frequent scan for direct Bluetooth devices
    does not contend with devices already handled through a receiver.
    """
    nodes: list[HidrawNode] = discover_nodes()
    inventory = Inventory(hidpp_nodes=len(nodes))
    skipped = skip_keys or set()
    for node in nodes:
        is_receiver = _is_receiver_node(node)
        if is_receiver and not include_receivers:
            continue
        transport = HidrawTransport(node.path)
        try:
            transport.open()
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EPERM):
                inventory.permission_denied = True
                inventory.error = f"permission denied opening {node.path}"
            else:
                inventory.error = str(exc)
            continue

        indexes = RECEIVER_INDEXES if is_receiver else (DIRECT_INDEX,)
        # Empty receiver slots answer immediately with an error, but a paired
        # sleeping keyboard or mouse can take ~0.7-1s to wake and answer the
        # first probe. Give receivers enough time so they are not missed.
        probe_timeout = 1.2 if is_receiver else (1.0 if patient else 0.8)
        seen_keys: set[str] = set()
        for index in indexes:
            endpoint = f"{node.path.name}:{index}"
            if endpoint in skipped:
                continue
            identity = _probe_identity(transport, index, timeout=probe_timeout)
            if identity is None:
                continue
            key = identity.endpoint_key
            if key in seen_keys:
                continue
            seen_keys.add(key)
            inventory.devices.append(
                DiscoveredDevice(
                    identity=identity,
                    kind=identity.device_kind,
                    node=node.path,
                    index=index,
                )
            )
        transport.close()
    return inventory


def discover_mouse() -> Inventory:
    """Find the first mouse and leave its transport open (CLI helper)."""
    inventory = discover_all()
    found = inventory.mouse
    mouse = open_discovered(found) if found is not None else None
    return Inventory(
        devices=[found] if found is not None else [],
        permission_denied=inventory.permission_denied,
        hidpp_nodes=inventory.hidpp_nodes,
        error=inventory.error,
    ) if mouse is None else _OpenedMouseInventory(mouse, inventory)


class _OpenedMouseInventory(Inventory):
    """Compatibility result carrying an opened MouseDevice as .mouse."""

    def __init__(self, mouse: MouseDevice, base: Inventory) -> None:
        super().__init__(
            devices=base.devices,
            permission_denied=base.permission_denied,
            hidpp_nodes=base.hidpp_nodes,
            error=base.error,
        )
        self._opened_mouse = mouse

    @property
    def mouse(self) -> MouseDevice:  # type: ignore[override]
        return self._opened_mouse
