# SPDX-License-Identifier: GPL-3.0-or-later
"""Per-device HID++ sessions: one mouse loop, or one keyboard loop."""

from __future__ import annotations

import logging
import time

from mousemaster import keyboard as keyboard_domain
from mousemaster.config import CONTROL_BY_CID, CONTROL_BY_KEY, gesture_thresholds
from mousemaster.daemon_support import DetentCounter
from mousemaster.device import (
    DiscoveredDevice,
    KeyboardDevice,
    MouseDevice,
    open_discovered,
)
from mousemaster.gestures import (
    Feedback,
    Gesture,
    GestureRecognizer,
    GestureThresholds,
    Recognized,
)
from mousemaster.hidpp.constants import FeatureID
from mousemaster.hidpp.device import HidppError, NoResponse
from mousemaster.hidpp.features.controls import ControlExtraFlag, ControlFlag
from mousemaster.hidpp.features.fn_inversion import LEGACY as FN_LEGACY
from mousemaster.hidpp.features.fn_inversion import MULTI_HOST as FN_MULTI_HOST
from mousemaster.hidpp.features.fn_inversion import WITH_DEFAULT as FN_WITH_DEFAULT
from mousemaster.hidpp.features.haptic import Waveform
from mousemaster.hidpp.notifications import (
    Notification,
    NotificationListener,
    ThumbWheelEvent,
    ThumbWheelStatus,
)

logger = logging.getLogger(__name__)

MAX_REPORTS_PER_CYCLE = 256
HEALTH_INTERVAL_S = 8.0
BATTERY_INTERVAL_S = 10.0

Recoverable = (HidppError, NoResponse, OSError, ValueError)


class BaseSession:
    kind = "device"

    def __init__(self, daemon, discovered: DiscoveredDevice, software_id: int) -> None:
        self.daemon = daemon
        self.discovered = discovered
        self.key = discovered.key
        self.identity = discovered.identity
        self.software_id = software_id
        self.device = open_discovered(discovered, software_id=software_id)
        self.listener = NotificationListener(self.device.hidpp)
        self.battery: int | None = None
        self.charging = False
        self.applied = False
        now = time.monotonic()
        self.next_health = now + HEALTH_INTERVAL_S
        self.next_battery = now + BATTERY_INTERVAL_S
        self.last_activity = {"control": "", "trigger": "", "action": "", "at": 0}
        self._unresponsive = False
        self._needs_reapply = False
        self.refresh_battery()

    @property
    def fileno(self) -> int:
        return self.device.fileno

    def refresh_battery(self):
        result = self.device.read_battery()
        if result is not None:
            percentage, charging = result
            self.battery = percentage
            self.charging = charging
        return result

    def next_deadline(self) -> float | None:
        return None

    def tick(self, now: float) -> None:
        pass

    def on_notification(self, notification: Notification) -> None:
        pass

    def handle_events(self) -> None:
        for _ in range(MAX_REPORTS_PER_CYCLE):
            notification = self.listener.poll(timeout=0)
            if notification is None:
                return
            self.on_notification(notification)
        logger.debug("%s: report cap reached for one cycle", self.key)

    def health_check(self) -> None:
        now = time.monotonic()
        if now >= self.next_battery:
            self.next_battery = now + BATTERY_INTERVAL_S
            result = self.refresh_battery()
            if result is None:
                self._unresponsive = True
            elif getattr(self, "_unresponsive", False):
                self._unresponsive = False
                self._needs_reapply = True

    def apply_config(self, *, reset_recognizer: bool = False) -> None:
        pass

    def restore(self) -> None:
        pass

    def close(self) -> None:
        try:
            self.restore()
        except Exception as exc:  # noqa: BLE001 - closing must still release the fd
            logger.warning("%s: restore failed: %s", self.key, exc)
        try:
            self.device.close()
        except OSError:
            pass

    def state_entry(self) -> dict:
        return {
            "id": self.key,
            "kind": self.kind,
            "name": self.device.name,
            "connection": self.identity.connection,
            "battery": self.battery,
            "charging": self.charging,
            "applied": self.applied,
            "activity": dict(self.last_activity),
        }


class MouseSession(BaseSession):
    kind = "mouse"

    def __init__(self, daemon, discovered: DiscoveredDevice, software_id: int) -> None:
        super().__init__(daemon, discovered, software_id)
        self.device: MouseDevice = self.device  # type: ignore[assignment]
        self._single_actions: dict[int, dict] = {}
        self._gesture_maps: dict[int, dict[str, dict]] = {}
        self._thumb_mode = "scroll"
        self._thumb_actions: dict[str, dict] = {}
        self._thumb_diverted_by_us = False
        self._detents = DetentCounter(1)
        self.recognizer = GestureRecognizer()
        self._diverted_by_us: set[int] = set()
        self._control_availability: dict[str, dict] = {}
        self._control_count = 0
        self._control_infos = None
        self._controls_initialized = False
        self._active_gesture_cid: int | None = None
        self.gesture_offset: tuple[float, float] = (0.0, 0.0)
        self.gesture: dict = {
            "active": False,
            "last": "",
            "at": 0,
            "control": "",
            "direction": "",
            "map": {},
            "guide": True,
        }

    def next_deadline(self) -> float | None:
        return self.recognizer.next_deadline()

    def tick(self, now: float) -> None:
        self._dispatch_gestures(self.recognizer.tick(now))
        self._sync_gesture_direction()

    # --------------------------------------------------------------- applying

    def apply_config(self, *, reset_recognizer: bool = False) -> None:
        config = self.daemon.config
        device = self.device

        wheel_changes: list[str] = []
        if device.wheel is not None:
            want_invert = config["vertical"]["invert"]
            want_smooth = config["vertical"]["smooth"]
            current = device.wheel.get_state()
            if current.inverted != want_invert or current.high_resolution != want_smooth:
                device.wheel.set_state(
                    diverted=current.diverted,
                    high_resolution=want_smooth,
                    inverted=want_invert,
                )
                wheel_changes.append(f"vertical invert={want_invert} smooth={want_smooth}")

        if device.thumbwheel is not None:
            want_diverted = config["thumbwheel"]["mode"] == "actions"
            want_inverted = False if want_diverted else config["thumbwheel"]["invert"]
            current = device.thumbwheel.get_state()
            if current.diverted != want_diverted or current.inverted != want_inverted:
                device.thumbwheel.set_state(diverted=want_diverted, inverted=want_inverted)
                wheel_changes.append(
                    f"thumbwheel mode={config['thumbwheel']['mode']} invert={want_inverted}"
                )
                if want_diverted:
                    self._thumb_diverted_by_us = True
                elif self._thumb_diverted_by_us:
                    self._thumb_diverted_by_us = False

        single: dict[int, dict] = {}
        gestures: dict[int, dict[str, dict]] = {}
        controls_feature = device.controls
        if controls_feature is not None:
            cached_infos = getattr(self, "_control_infos", None)
            if cached_infos is None:
                cached_infos = getattr(device, "control_infos", None)
            if cached_infos is None:
                cached_infos = controls_feature.list_controls()
            self._control_infos = cached_infos
            infos = {info.control_id: info for info in cached_infos}
            self._control_count = len(infos)
            verify_native = not getattr(self, "_controls_initialized", False)
            availability: dict[str, dict] = {}
            for key, spec in CONTROL_BY_KEY.items():
                cid = spec["cid"]
                info = infos.get(cid)
                availability[key] = {
                    "key": key,
                    "available": info is not None,
                    "divertable": bool(info is not None and info.is_divertable),
                    "rawXy": bool(
                        info is not None and (info.extra_flags & ControlExtraFlag.RAW_XY)
                    ),
                }
            self._control_availability = availability
            for key, spec in CONTROL_BY_KEY.items():
                cid = spec["cid"]
                mapping = config["buttons"][key]
                info = infos.get(cid)
                if info is None:
                    if mapping["mode"] != "native":
                        logger.debug("control %s (0x%04X) is not present on this mouse; skipped", key, cid)
                    continue

                want_diverted = False
                want_raw = False
                kind = ""
                if mapping["mode"] == "single":
                    want_diverted, kind = True, "single"
                elif mapping["mode"] == "gestures":
                    has_raw = bool(info.extra_flags & ControlExtraFlag.RAW_XY)
                    if info.is_divertable and has_raw:
                        want_diverted, want_raw, kind = True, True, "gestures"
                    else:
                        logger.warning("%s does not support RAW_XY gestures; leaving it native", key)

                if want_diverted and not (info.flags & ControlFlag.DIVERTABLE):
                    logger.warning("%s cannot be diverted; leaving it native", key)
                    want_diverted, want_raw, kind = False, False, ""

                # Only controls we divert, previously diverted, or have never
                # inspected need a HID++ round trip. Skipping untouched native
                # controls keeps periodic health checks short enough not to
                # delay button reports.
                if not (want_diverted or cid in self._diverted_by_us or verify_native):
                    continue

                try:
                    current = controls_feature.get_reporting(cid)
                    if current.diverted != want_diverted or current.raw_xy != want_raw:
                        controls_feature.set_reporting(cid, diverted=want_diverted, raw_xy=want_raw)
                        logger.info(
                            "%s (0x%04X) %s",
                            key,
                            cid,
                            "-> " + kind if want_diverted else "-> native",
                        )
                except Recoverable as exc:
                    logger.warning("could not configure control %s: %s", key, exc)
                    continue

                if want_diverted:
                    self._diverted_by_us.add(cid)
                    if kind == "single":
                        single[cid] = mapping["action"]
                    elif kind == "gestures":
                        gestures[cid] = mapping["map"]
                elif cid in self._diverted_by_us:
                    self._diverted_by_us.discard(cid)
        else:
            self._control_count = 0

        self._controls_initialized = True
        self._single_actions = single
        self._gesture_maps = gestures
        self._thumb_mode = config["thumbwheel"]["mode"]
        self._thumb_actions = {
            "left": config["thumbwheel"]["left"],
            "right": config["thumbwheel"]["right"],
        }
        if self._thumb_mode == "actions":
            self._detents = DetentCounter(self._units_per_detent())
        else:
            self._detents = DetentCounter(1)

        self.gesture["guide"] = bool(config["gestures"].get("guide", True))
        thresholds = gesture_thresholds(config, GestureThresholds)
        if reset_recognizer or self.recognizer.thresholds != thresholds:
            self.recognizer = GestureRecognizer(
                thresholds,
                bound=self._bound_gestures,
                feedback=self._haptic_feedback,
            )
            if reset_recognizer:
                self._active_gesture_cid = None
                self.gesture.update(
                    {"active": False, "direction": "", "control": "", "map": {}}
                )
        if wheel_changes:
            logger.info("applied: %s", ", ".join(wheel_changes))
        self.applied = True

    def _bound_gestures(self, cid: int) -> set[Gesture]:
        """Gestures configured with an action on this control.

        "none" entries are not committed as holds/drags, so a control with
        only Tap mapped behaves like a normal button even if it is held or the
        mouse moves while pressing it.
        """
        mapping = self._gesture_maps.get(cid, {})
        bound: set[Gesture] = set()
        for gesture in Gesture:
            if gesture is Gesture.DOUBLE_TAP:
                continue
            action = mapping.get(gesture.config_key, {"id": "none"})
            if action.get("id", "none") != "none":
                bound.add(gesture)
        return bound

    def _units_per_detent(self) -> int:
        thumb = self.device.thumbwheel
        if thumb is None:
            return 1
        try:
            info = thumb.get_info()
        except Recoverable as exc:
            logger.warning("could not read thumb wheel resolution: %s", exc)
            return 1
        if info.native_resolution <= 0:
            return 1
        return max(1, round(info.diverted_resolution / info.native_resolution))

    # --------------------------------------------------------------- gestures

    def _haptic_feedback(self, kind: Feedback, gesture: Gesture) -> None:
        if not self.daemon.config["gestures"]["haptics"]:
            return
        haptic = self.device.haptic
        if haptic is None:
            return
        waveform = int(Waveform.TICK if kind is Feedback.CROSSED else Waveform.CLICK)
        try:
            haptic.play(waveform)
        except Recoverable as exc:
            logger.debug("haptic feedback failed: %s", exc)

    def _gesture_map_snapshot(self, cid: int) -> dict:
        """The mapping shown by the gesture HUD, with only plain action refs."""
        mapping = self._gesture_maps.get(cid, {})
        out: dict[str, dict] = {}
        for key in ("tap", "hold", "up", "down", "left", "right"):
            action = mapping.get(key)
            if isinstance(action, dict):
                action_id = str(action.get("id", "none") or "none")
                ref = {"id": action_id}
                if action_id == "custom":
                    ref["command"] = str(action.get("command", ""))[:256]
                out[key] = ref
            else:
                out[key] = {"id": "none"}
        return out

    def _sync_gesture_direction(self) -> None:
        cid = self._active_gesture_cid
        if cid is None or not self.gesture.get("active"):
            return
        preview = self.recognizer.preview(cid)
        if preview is None:
            direction = "tap"
        elif preview is Gesture.HOLD:
            direction = "hold"
        else:
            direction = preview.config_key
        if self.gesture.get("direction") != direction:
            self.gesture["direction"] = direction
        try:
            self.gesture_offset = self.recognizer.position(cid)
        except Exception:  # noqa: BLE001 - guide detail must not break input
            self.gesture_offset = (0.0, 0.0)

    def _on_press(self, cid: int) -> None:
        if cid in self._gesture_maps:
            self.recognizer.press(cid)
            self._active_gesture_cid = cid
            self.gesture_offset = (0.0, 0.0)
            control = CONTROL_BY_CID.get(cid)
            self.gesture.update(
                {
                    "active": True,
                    "control": control["key"] if control else f"0x{cid:04X}",
                    "direction": "tap",
                    "map": self._gesture_map_snapshot(cid),
                }
            )
            return
        action = self._single_actions.get(cid)
        if action is not None:
            self._run_action(cid, action, "press")

    def _on_release(self, cid: int) -> None:
        if cid not in self._gesture_maps:
            return
        self._dispatch_gestures(self.recognizer.release(cid))
        if not self.recognizer.active:
            self._active_gesture_cid = None
            self.gesture_offset = (0.0, 0.0)
        self.gesture["active"] = self.recognizer.active
        if not self.recognizer.active:
            self.gesture["direction"] = ""
        else:
            self._sync_gesture_direction()

    def _dispatch_gestures(self, recognized: list[Recognized]) -> None:
        for item in recognized:
            mapping = self._gesture_maps.get(item.cid)
            if mapping is None:
                continue
            trigger = item.gesture.config_key
            action = mapping.get(trigger, {"id": "none"})
            self._run_action(item.cid, action, trigger, gesture=item.gesture)

    def _run_action(self, cid: int, action: dict, trigger: str, *, gesture: Gesture | None = None) -> None:
        control = CONTROL_BY_CID.get(cid)
        control_key = control["key"] if control else f"0x{cid:04X}"
        action_id = action.get("id", "none")
        if gesture is not None:
            self.gesture.update(
                {
                    "last": gesture.value,
                    "at": int(time.time() * 1000),
                    "active": self.recognizer.active,
                }
            )
        logger.info("mouse %s %s -> %s", control_key, trigger, action_id)
        if self.daemon.runner.run(action, device=self.device):
            self.last_activity = {
                "control": control_key,
                "trigger": trigger,
                "action": action_id,
                "at": int(time.time() * 1000),
            }

    # ----------------------------------------------------------------- events

    def _handle_thumbwheel(self, event: ThumbWheelEvent) -> None:
        if self._thumb_mode != "actions":
            return
        if event.status is ThumbWheelStatus.STOP:
            self._detents.reset()
            return
        detents = self._detents.feed(event.delta)
        if detents == 0:
            return
        side = "right" if detents > 0 else "left"
        action = self._thumb_actions.get(side, {"id": "none"})
        for _ in range(min(abs(detents), 8)):
            self.daemon.runner.run(action, device=self.device)
        self.last_activity = {
            "control": "thumbwheel",
            "trigger": side,
            "action": action.get("id", "none"),
            "at": int(time.time() * 1000),
        }

    def on_notification(self, notification: Notification) -> None:
        wheel_event = self.listener.as_thumbwheel_event(notification)
        if wheel_event is not None:
            self._handle_thumbwheel(wheel_event)
            return
        movement = self.listener.as_raw_movement(notification)
        if movement is not None:
            self.recognizer.movement(movement.dx, movement.dy)
            self._sync_gesture_direction()
            return
        button_event = self.listener.as_button_event(notification)
        if button_event is None:
            logger.debug("notification: %s", notification)
            return
        for cid in button_event.just_pressed:
            self._on_press(cid)
        for cid in button_event.just_released:
            self._on_release(cid)

    def health_check(self) -> None:
        super().health_check()
        if getattr(self, "_needs_reapply", False):
            self._needs_reapply = False
            self.apply_config(reset_recognizer=False)

    def restore(self) -> None:
        controls = self.device.controls
        if controls is not None:
            for cid in list(self._diverted_by_us):
                try:
                    controls.set_reporting(cid, diverted=False, raw_xy=False)
                except Recoverable as exc:
                    logger.warning("could not release control 0x%04X: %s", cid, exc)
            self._diverted_by_us.clear()
        if self.device.thumbwheel is not None and self._thumb_diverted_by_us:
            try:
                self.device.thumbwheel.set_state(diverted=False)
            except Recoverable as exc:
                logger.warning("could not release thumb wheel: %s", exc)
            self._thumb_diverted_by_us = False

    def state_entry(self) -> dict:
        entry = super().state_entry()
        device = self.device
        # Never query the device from state_entry: publish_state runs on every
        # event-loop turn, and HID++ reads here delayed button reports.
        control_count = getattr(self, "_control_count", 0)
        controls = []
        for key in CONTROL_BY_KEY:
            info = self._control_availability.get(
                key, {"available": False, "divertable": False, "rawXy": False}
            )
            controls.append(
                {
                    "key": key,
                    "available": bool(info.get("available")),
                    "divertable": bool(info.get("divertable")),
                    "rawXy": bool(info.get("rawXy")),
                }
            )
        entry.update(
            {
                "features": {
                    "wheel": device.wheel is not None,
                    "smartshift": device.smartshift is not None,
                    "thumbwheel": device.thumbwheel is not None,
                    "haptics": device.haptic is not None,
                    "controls": control_count,
                },
                "controls": controls,
                "gesture": dict(self.gesture),
            }
        )
        return entry


class KeyboardSession(BaseSession):
    kind = "keyboard"

    def __init__(self, daemon, discovered: DiscoveredDevice, software_id: int) -> None:
        super().__init__(daemon, discovered, software_id)
        self.device: KeyboardDevice = self.device  # type: ignore[assignment]
        self.keys = self.device.list_keys()
        self.key_actions: dict[int, dict] = {}
        self.diverted_keys: set[int] = set()
        self._backlight_state: dict | None = None
        self._fn_state: dict | None = None
        self._lock_state: dict | None = None
        self._platform_state: dict | None = None

    def apply_config(self, *, reset_recognizer: bool = False) -> None:
        config = self.daemon.config["keyboard"]
        device = self.device

        # Fn lock (null = leave whatever the keyboard holds).
        try:
            changed, state = device.apply_fn_lock(config["fnLock"])
            self._fn_state = state
            if changed:
                logger.info("Fn lock -> %s", "F1-F12 first" if state and state.get("fnLock") else "media first")
        except Recoverable as exc:
            logger.warning("could not apply Fn lock: %s", exc)

        # Host OS mode (null = follow the keyboard, for example its own
        # platform shortcut).
        if device.multiplatform is not None:
            changed_os, platform_state = device.apply_os_mode(config["osMode"])
            self._platform_state = platform_state
            if changed_os:
                logger.info("keyboard mode -> %s", platform_state.get("mode") if platform_state else "?")
        else:
            self._platform_state = None

        # Lock keys: live Caps/Num/Scroll state for the indicator chips.
        if device.lock_keys is not None:
            try:
                self._lock_state = device.read_locks()
            except Recoverable as exc:
                logger.warning("could not read lock key state: %s", exc)
        else:
            self._lock_state = None

        # Backlight (null fields = leave unchanged).
        if device.backlight is not None:
            changed, state = device.apply_backlight(config["backlight"])
            self._backlight_state = state
            if changed:
                logger.info("applied keyboard backlight settings")
        else:
            self._backlight_state = None

        # Key bindings: divert only the keys we have a mapping for.
        controls = device.controls
        if controls is not None:
            bindings: dict[int, dict] = {}
            for cid_text, action in config["bindings"].items():
                try:
                    cid = int(cid_text, 16)
                except (TypeError, ValueError):
                    continue
                bindings[cid] = action
            cached_infos = getattr(device, "control_infos", None)
            if cached_infos is None:
                cached_infos = controls.list_controls()
            infos = {info.control_id: info for info in cached_infos}
            actions: dict[int, dict] = {}
            for cid, action in bindings.items():
                info = infos.get(cid)
                if info is None or not info.is_divertable:
                    # The key is absent on this model (for example a full-size
                    # key while a compact keyboard is connected).
                    continue
                current = controls.get_reporting(cid)
                if not current.diverted:
                    controls.set_reporting(cid, diverted=True, raw_xy=False)
                    logger.info("key 0x%04X -> %s", cid, action.get("id", "none"))
                self.diverted_keys.add(cid)
                actions[cid] = action
            for cid in list(self.diverted_keys):
                if cid in actions:
                    continue
                try:
                    controls.set_reporting(cid, diverted=False, raw_xy=False)
                    logger.info("key 0x%04X -> native", cid)
                except Recoverable as exc:
                    logger.warning("could not release key 0x%04X: %s", cid, exc)
                self.diverted_keys.discard(cid)
            self.key_actions = actions
        else:
            self.key_actions = {}
        self.applied = True

    def on_notification(self, notification: Notification) -> None:
        fid = notification.feature_id
        if fid == int(FeatureID.LOCK_KEY_STATE):
            if notification.data:
                self._lock_state = keyboard_domain.lock_state_from_mask(notification.data[0])
            return
        if fid == int(FeatureID.MULTIPLATFORM):
            self._platform_state = self.device.read_platform()
            return
        if fid == int(FeatureID.BACKLIGHT2):
            if self.device.backlight is not None:
                try:
                    self._backlight_state = self.device.read_backlight_state()
                except Recoverable as exc:
                    logger.debug("backlight refresh failed: %s", exc)
            return
        if fid in (FN_MULTI_HOST, FN_WITH_DEFAULT, FN_LEGACY):
            self._fn_state = self.device.read_fn_state()
            return
        event = self.listener.as_button_event(notification)
        if event is None:
            logger.debug("keyboard notification: %s", notification)
            return
        for cid in event.just_pressed:
            action = self.key_actions.get(cid)
            if action is None:
                continue
            logger.info("key 0x%04X press -> %s", cid, action.get("id", "none"))
            if self.daemon.runner.run(action):
                self.last_activity = {
                    "control": f"key:0x{cid:04X}",
                    "trigger": "press",
                    "action": action.get("id", "none"),
                    "at": int(time.time() * 1000),
                }

    def health_check(self) -> None:
        super().health_check()
        device = self.device
        if device.lock_keys is not None:
            try:
                self._lock_state = device.read_locks()
                if getattr(self, "_unresponsive", False):
                    self._unresponsive = False
                    self._needs_reapply = True
            except Recoverable as exc:
                logger.debug("could not read lock state: %s", exc)
                self._unresponsive = True
        if getattr(self, "_needs_reapply", False):
            self._needs_reapply = False
            self.apply_config()

    def restore(self) -> None:
        controls = self.device.controls
        if controls is None:
            return
        for cid in list(self.diverted_keys):
            try:
                controls.set_reporting(cid, diverted=False, raw_xy=False)
            except Recoverable as exc:
                logger.warning("could not release key 0x%04X: %s", cid, exc)
        self.diverted_keys.clear()

    def state_entry(self) -> dict:
        entry = super().state_entry()
        special = sum(1 for item in self.keys if item.get("group") == "special")
        entry.update(
            {
                "formFactor": self.identity.form_factor,
                "features": {
                    "backlight": self.device.backlight is not None,
                    "fnLock": self._fn_state.get("feature", "") if self._fn_state else "",
                    "keys": len(self.keys),
                    "specialKeys": special,
                    "locks": self._lock_state is not None,
                    "platform": self._platform_state is not None,
                    "canSetPlatform": bool(
                        self._platform_state and self._platform_state.get("canSet")
                    ),
                },
                "backlight": self._backlight_state,
                "fnLock": self._fn_state,
                "locks": self._lock_state,
                "platform": self._platform_state,
                "keys": self.keys,
            }
        )
        return entry
