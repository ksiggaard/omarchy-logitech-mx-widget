# SPDX-License-Identifier: GPL-3.0-or-later
"""Keyboard configuration, protocol and session tests (no hardware needed)."""

from __future__ import annotations

import copy
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))

from mousemaster import keyboard as kb
from mousemaster.config import (
    ConfigError,
    default_config,
    normalize_action,
    normalize_config,
    save_config,
    set_config_value,
)
from mousemaster.daemon import Daemon
from mousemaster.hidpp.features.backlight import (
    MODE_AUTO,
    MODE_PERMANENT_MANUAL,
    BacklightConfig,
    BacklightInfo,
)
from mousemaster.hidpp.features.fn_inversion import FnInversion
from mousemaster.hidpp.notifications import Notification, NotificationListener
from mousemaster.sessions import KeyboardSession


class KeyboardConfigTests(unittest.TestCase):
    def test_defaults_include_keyboard_overrides_as_null(self):
        cfg = default_config()
        self.assertEqual(cfg["keyboard"]["fnLock"], None)
        self.assertIsNone(cfg["keyboard"]["osMode"])
        self.assertEqual(
            cfg["keyboard"]["backlight"],
            {"enabled": None, "mode": None, "level": None, "batterySave": None},
        )
        self.assertEqual(cfg["keyboard"]["bindings"], {})
        self.assertEqual(normalize_config(copy.deepcopy(cfg)), cfg)

    def test_set_backlight_and_fn_lock_overrides(self):
        cfg = default_config()
        cfg = set_config_value(cfg, "keyboard.fnLock", True)
        cfg = set_config_value(cfg, "keyboard.osMode", "windows")
        cfg = set_config_value(cfg, "keyboard.backlight.enabled", True)
        cfg = set_config_value(cfg, "keyboard.backlight.mode", "manual")
        cfg = set_config_value(cfg, "keyboard.backlight.level", 4)
        cfg = set_config_value(cfg, "keyboard.backlight.batterySave", False)
        self.assertTrue(cfg["keyboard"]["fnLock"])
        self.assertEqual(cfg["keyboard"]["osMode"], "windows")
        self.assertEqual(cfg["keyboard"]["backlight"], {
            "enabled": True, "mode": "manual", "level": 4, "batterySave": False
        })
        # null restores "do not manage".
        cfg = set_config_value(cfg, "keyboard.bindings", {})
        cfg = set_config_value(cfg, "keyboard.fnLock", None)
        cfg = set_config_value(cfg, "keyboard.osMode", None)
        self.assertIsNone(cfg["keyboard"]["fnLock"])
        self.assertIsNone(cfg["keyboard"]["osMode"])

    def test_key_binding_is_canonicalised_and_removed_with_null(self):
        cfg = default_config()
        cfg = set_config_value(cfg, "keyboard.bindings.0x10a", {"id": "emoji"})
        self.assertEqual(cfg["keyboard"]["bindings"], {"0x010A": {"id": "emoji"}})
        cfg = set_config_value(cfg, "keyboard.bindings.0x010A", {"id": "custom", "command": "  true  "})
        self.assertEqual(
            cfg["keyboard"]["bindings"]["0x010A"],
            {"id": "custom", "command": "true"},
        )
        cfg = set_config_value(cfg, "keyboard.bindings.0x010A", None)
        self.assertEqual(cfg["keyboard"]["bindings"], {})

    def test_bad_keyboard_values_are_rejected(self):
        cfg = default_config()
        bad = [
            ("keyboard.fnLock", "yes"),
            ("keyboard.osMode", "linux"),
            ("keyboard.osMode", True),
            ("keyboard.backlight.enabled", 1),
            ("keyboard.backlight.mode", "strobe"),
            ("keyboard.backlight.level", -1),
            ("keyboard.backlight.level", 16),
            ("keyboard.bindings.0xZZZZ", {"id": "emoji"}),
            ("keyboard.bindings.0x0000", {"id": "emoji"}),
            ("keyboard.bindings.0x010A", {"id": "not.an.action"}),
            ("keyboard.bindings.0x010A", {"id": "custom", "command": "bad\ncommand"}),
            ("keyboard.unknown", True),
        ]
        for path, value in bad:
            with self.subTest(path=path, value=value):
                with self.assertRaises(ConfigError):
                    set_config_value(cfg, path, value)

    def test_unknown_keyboard_setting_in_file_is_rejected(self):
        with self.assertRaises(ConfigError):
            normalize_config({"keyboard": {"backlight": {"flicker": 1}}})
        with self.assertRaises(ConfigError):
            normalize_config({"keyboard": {"surprise": True}})

    def test_old_config_without_keyboard_loads_with_defaults(self):
        cfg = normalize_config({"version": 1, "vertical": {"invert": True}})
        self.assertTrue(cfg["vertical"]["invert"])
        self.assertEqual(cfg["keyboard"]["bindings"], {})
        self.assertIsNone(cfg["keyboard"]["fnLock"])


class FakeBacklightFeature:
    """In-memory 0x1982 endpoint shaped like an MX Mechanical Mini."""

    def __init__(
        self,
        *,
        enabled=True,
        options=0x0D,
        capabilities=0x3D,
        mode=MODE_AUTO,
        level=0,
        levels=8,
        current_level=0,
        status=3,
    ):
        self.enabled = enabled
        self.options = options
        self.capabilities = capabilities
        self.mode = mode
        self.level = level
        self.levels = levels
        self.current_level = current_level
        self.status = status
        self.hands_out = 3
        self.hands_in = 6
        self.powered = 60
        self.not_powered = 0
        self.writes = []

    def get_config(self):
        raw = bytearray(16)
        raw[0] = 1 if self.enabled else 0
        raw[1] = (self.options & ~0x18) | ((self.mode & 0x03) << 3)
        raw[2] = self.capabilities
        raw[3] = 0x7F
        raw[5] = self.level
        raw[6:8] = self.hands_out.to_bytes(2, "little")
        raw[8:10] = self.hands_in.to_bytes(2, "little")
        raw[10:12] = self.powered.to_bytes(2, "little")
        raw[12:14] = self.not_powered.to_bytes(2, "little")
        return BacklightConfig(
            raw=bytes(raw),
            enabled=self.enabled,
            options=raw[1],
            capabilities=self.capabilities,
            mode=self.mode,
            effect=0x7F,
            level=self.level,
            hands_out=self.hands_out,
            hands_in=self.hands_in,
            powered=self.powered,
            not_powered=self.not_powered,
        )

    def get_info(self):
        if self.levels <= 0:
            return None
        return BacklightInfo(
            levels=self.levels,
            current_level=self.current_level,
            status=self.status,
            effect=0x7F,
            oob_hands_out=3,
            oob_hands_in=6,
            oob_powered=60,
            oob_not_powered=0,
        )

    def set_config(self, current, *, enabled, mode, level, battery_save):
        self.writes.append(
            {"enabled": enabled, "mode": mode, "level": level, "battery_save": battery_save}
        )
        self.enabled = enabled
        self.mode = mode
        if mode == MODE_PERMANENT_MANUAL:
            self.level = level
            self.current_level = level
            self.status = 5
        else:
            self.current_level = 0
            self.status = 3 if self.status == 5 else self.status
        if battery_save:
            self.options |= 0x04
        else:
            self.options &= ~0x04


class BacklightLogicTests(unittest.TestCase):
    def setUp(self):
        self.feature = FakeBacklightFeature()

    def test_no_overrides_reads_live_state_without_writing(self):
        changed, live = kb.apply_backlight(self.feature, {
            "enabled": None, "mode": None, "level": None, "batterySave": None
        })
        self.assertFalse(changed)
        self.assertEqual(self.feature.writes, [])
        self.assertEqual(live["mode"], "auto")
        self.assertTrue(live["enabled"])
        self.assertEqual(live["maxLevel"], 7)
        self.assertTrue(live["manualSelectable"])
        self.assertTrue(live["batterySaveSupported"])
        self.assertTrue(live["batterySave"])

    def test_turn_backlight_off(self):
        changed, live = kb.apply_backlight(self.feature, {
            "enabled": False, "mode": None, "level": None, "batterySave": None
        })
        self.assertTrue(changed)
        self.assertEqual(self.feature.writes, [
            {"enabled": False, "mode": MODE_AUTO, "level": 0, "battery_save": True}
        ])
        self.assertFalse(live["enabled"])

    def test_switching_to_manual_picks_a_visible_middle_level(self):
        changed, live = kb.apply_backlight(self.feature, {
            "enabled": None, "mode": "manual", "level": None, "batterySave": None
        })
        self.assertTrue(changed)
        self.assertEqual(self.feature.writes, [
            {"enabled": True, "mode": MODE_PERMANENT_MANUAL, "level": 3, "battery_save": True}
        ])
        self.assertEqual(live["mode"], "manual")
        self.assertEqual(live["level"], 3)
        self.assertEqual(live["storedLevel"], 3)

    def test_setting_level_while_auto_implies_manual_mode(self):
        changed, live = kb.apply_backlight(self.feature, {
            "enabled": None, "mode": None, "level": 4, "batterySave": None
        })
        self.assertTrue(changed)
        self.assertEqual(self.feature.writes[0]["mode"], MODE_PERMANENT_MANUAL)
        self.assertEqual(self.feature.writes[0]["level"], 4)
        self.assertEqual(live["level"], 4)

    def test_switching_back_to_auto_ignores_a_stale_level_override(self):
        kb.apply_backlight(self.feature, {
            "enabled": None, "mode": None, "level": 4, "batterySave": None
        })
        changed, live = kb.apply_backlight(self.feature, {
            "enabled": None, "mode": "auto", "level": 4, "batterySave": None
        })
        self.assertTrue(changed)
        self.assertEqual(self.feature.writes[-1]["mode"], MODE_AUTO)
        self.assertEqual(live["mode"], "auto")
        # The stored manual level is preserved for the next manual switch.
        self.assertEqual(self.feature.level, 4)

    def test_manual_level_zero_is_written_when_a_stored_level_exists(self):
        self.feature.level = 4
        changed, live = kb.apply_backlight(self.feature, {
            "enabled": None, "mode": "manual", "level": 0, "batterySave": None
        })
        self.assertTrue(changed)
        self.assertEqual(self.feature.writes[0]["level"], 0)
        self.assertEqual(live["level"], 0)

    def test_battery_save_override(self):
        changed, live = kb.apply_backlight(self.feature, {
            "enabled": None, "mode": None, "level": None, "batterySave": False
        })
        self.assertTrue(changed)
        self.assertFalse(self.feature.options & 0x04)
        self.assertFalse(live["batterySave"])

    def test_auto_only_keyboard_does_not_pretend_manual_is_possible(self):
        feature = FakeBacklightFeature(capabilities=0x08, options=0x08, levels=0)
        changed, live = kb.apply_backlight(feature, {
            "enabled": None, "mode": "manual", "level": None, "batterySave": None
        })
        self.assertFalse(changed)
        self.assertEqual(live["mode"], "auto")
        self.assertFalse(live["manualSelectable"])
        self.assertEqual(live["maxLevel"], 0)
        self.assertEqual(feature.writes, [])

    def test_volatile_v1_style_info_failure_still_reads_config(self):
        feature = FakeBacklightFeature(levels=0, capabilities=0x08, options=0x08)
        state = kb.read_backlight_state(feature)
        self.assertTrue(state["enabled"])
        self.assertEqual(state["mode"], "auto")
        self.assertEqual(state["levels"], 0)


class FakeFnHidpp:
    """Minimal HID++ endpoint implementing 0x1815 and 0x40xx Fn inversion."""

    def __init__(self, features=(0x40A3,), *, ignore_ff_writes=False, inversion=0, default=1):
        self.features = set(features)
        self.ignore_ff_writes = ignore_ff_writes
        self.inversion = inversion
        self.default = default
        self.calls = []

    def supports(self, fid):
        return fid in self.features

    def call(self, fid, fn, params=b""):
        self.calls.append((fid, fn, bytes(params)))
        if fid == 0x1815 and fn == 0:
            return bytes([0x13, 0x08, 0x03, 0x00] + [0] * 12)
        if fid == 0x40A3:
            if fn == 0:
                return bytes([params[0], self.inversion, self.default, 0x01] + [0] * 12)
            if fn == 1:
                host, value = params[0], params[1]
                if not (self.ignore_ff_writes and host == 0xFF):
                    self.inversion = value
                return bytes([host, self.inversion, self.default, 0x01] + [0] * 12)
        if fid == 0x40A2:
            if fn == 0:
                return bytes([self.inversion, self.default] + [0] * 14)
            if fn == 1:
                self.inversion = params[0]
                return bytes([self.inversion, self.default] + [0] * 14)
        if fid == 0x40A0:
            if fn == 0:
                return bytes([self.inversion | 0xA0] + [0] * 15)
            if fn == 1:
                self.inversion = params[0]
                return bytes(16)
        raise AssertionError(f"unexpected call {fid:#x} fn {fn}")


class FnInversionTests(unittest.TestCase):
    def test_multi_host_maps_fn_lock_to_inversion_off(self):
        hidpp = FakeFnHidpp(inversion=0, default=1)
        feature = FnInversion(hidpp)
        state = feature.read()
        self.assertEqual(state.feature, "0x40A3")
        self.assertTrue(state.fn_lock)       # inversion off = F-keys first
        self.assertFalse(state.default_fn_lock)

        state = feature.set(False)           # media first = inversion on
        self.assertFalse(state.fn_lock)
        self.assertEqual(hidpp.inversion, 1)
        # Writes address the current host reported by HostsInfo, not 0xFF.
        self.assertIn((0x40A3, 1, bytes([0x00, 0x01, 0x00])), hidpp.calls)

    def test_mx_keys_s_ff_write_bug_falls_back_to_readback(self):
        hidpp = FakeFnHidpp(inversion=0, ignore_ff_writes=False)
        feature = FnInversion(hidpp)
        feature.set(False)
        self.assertEqual(hidpp.inversion, 1)
        # 0x40A2 works when 0x40A3 is absent.
        hidpp = FakeFnHidpp(features=(0x40A2,), inversion=1, default=1)
        feature = FnInversion(hidpp)
        self.assertFalse(feature.read().fn_lock)
        self.assertTrue(feature.set(True).fn_lock)
        self.assertEqual(hidpp.inversion, 0)

    def test_legacy_0x40a0_uses_low_nibble(self):
        hidpp = FakeFnHidpp(features=(0x40A0,), inversion=1)
        feature = FnInversion(hidpp)
        self.assertFalse(feature.read().fn_lock)
        self.assertTrue(feature.set(True).fn_lock)
        self.assertEqual(hidpp.inversion, 0)


class FakeKeyboardControls:
    def __init__(self, cids=(0x010A, 0x0108, 0x010C, 0x00E2)):
        self.reporting = {}
        self.infos = {}
        for cid in cids:
            self.reporting[cid] = SimpleNamespace(diverted=False, raw_xy=False, remapped_to=cid)
            self.infos[cid] = SimpleNamespace(control_id=cid, is_divertable=True)

    def list_controls(self):
        return list(self.infos.values())

    def get_reporting(self, cid):
        r = self.reporting[cid]
        return SimpleNamespace(diverted=r.diverted, raw_xy=r.raw_xy, remapped_to=r.remapped_to)

    def set_reporting(self, cid, *, diverted=None, persist=None, raw_xy=None, remap_to=None):
        r = self.reporting[cid]
        if diverted is not None:
            r.diverted = diverted
        if raw_xy is not None:
            r.raw_xy = raw_xy
        return self.get_reporting(cid)


class FakeFnWrapper:
    def __init__(self, hidpp):
        self.hidpp = hidpp
        self.calls = []
        self.state = {"supported": True, "feature": "0x40A3", "fnLock": True, "defaultFnLock": False}

    def read(self):
        return SimpleNamespace(
            supported=True, feature="0x40A3", fn_lock=self.state["fnLock"], default_fn_lock=False
        )

    def set(self, fn_lock):
        self.calls.append(fn_lock)
        self.state["fnLock"] = bool(fn_lock)
        return self.read()


class FakeKeyboardDevice:
    def __init__(self):
        self.name = "MX Mechanical Mini"
        self.connection = "receiver"
        self.controls = FakeKeyboardControls()
        self.backlight = FakeBacklightFeature()
        self.fn_inversion = FakeFnWrapper(None)
        self.lock_keys = None
        self.multiplatform = None
        self.closed = False

    def read_battery(self):
        return 25, False

    def read_locks(self):
        return None

    def read_platform(self):
        return None

    def apply_os_mode(self, override):
        return False, None

    def list_keys(self):
        return kb.list_keyboard_keys(self.controls)

    def apply_backlight(self, overrides):
        return kb.apply_backlight(self.backlight, overrides)

    def read_backlight_state(self):
        return kb.read_backlight_state(self.backlight)

    def apply_fn_lock(self, override):
        changed, state = kb.apply_fn_lock(self.fn_inversion, override)
        return changed, state

    def read_fn_state(self):
        state = self.fn_inversion.read()
        return kb.fn_state_dict(state) if state.supported else None


class FakeRunner:
    def __init__(self):
        self.calls = []

    def run(self, action, *, device=None):
        self.calls.append(dict(action))
        return True


def make_keyboard_session(daemon, device):
    session = KeyboardSession.__new__(KeyboardSession)
    session.daemon = daemon
    session.device = device
    session.key = "hidraw-fake:1"
    session.kind = "keyboard"
    session.identity = SimpleNamespace(connection="receiver", display_name=device.name, form_factor="compact")
    session.battery = 25
    session.charging = False
    session.applied = False
    session.last_activity = {"control": "", "trigger": "", "action": "", "at": 0}
    session.keys = device.list_keys()
    session.key_actions = {}
    session.diverted_keys = set()
    session._backlight_state = None
    session._fn_state = None
    session._lock_state = None
    session._platform_state = None
    fake_hidpp = SimpleNamespace(
        device_index=1,
        feature_table=lambda: [SimpleNamespace(index=5, feature_id=0x1B04)],
    )
    session.listener = NotificationListener(fake_hidpp)
    return session


class FakeBacklightFeatureWithBadConfig(FakeBacklightFeature):
    pass


class KeyboardSessionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        directory = Path(self.tmp.name)
        self.runner = FakeRunner()
        save_config(default_config(), directory / "config.json")
        self.daemon = Daemon(
            runner=self.runner,
            state_file=directory / "state.json",
            config_file=directory / "config.json",
            discovery=lambda skip_keys=None, **kwargs: None,
        )
        self.daemon._read_config(force=True)
        self.device = FakeKeyboardDevice()
        self.session = make_keyboard_session(self.daemon, self.device)

    def apply(self):
        self.session.apply_config()

    def press(self, cids):
        data = bytearray(16)
        for i, cid in enumerate(cids):
            data[i * 2 : i * 2 + 2] = cid.to_bytes(2, "big")
        return Notification(
            device_index=1, feature_index=5, function=0, data=bytes(data), feature_id=0x1B04
        )

    def test_null_overrides_leave_hardware_alone_and_read_live_state(self):
        self.apply()
        self.assertEqual(self.device.fn_inversion.calls, [])
        self.assertEqual(self.device.backlight.writes, [])
        self.assertTrue(self.session._fn_state["fnLock"])
        self.assertEqual(self.session._backlight_state["mode"], "auto")
        self.assertTrue(self.session.applied)

    def test_overrides_are_applied_on_apply(self):
        self.daemon.config = set_config_value(self.daemon.config, "keyboard.fnLock", False)
        self.daemon.config = set_config_value(self.daemon.config, "keyboard.backlight.enabled", False)
        self.daemon.config = set_config_value(self.daemon.config, "keyboard.backlight.batterySave", False)
        self.apply()
        self.assertEqual(self.device.fn_inversion.calls, [False])
        self.assertFalse(self.session._fn_state["fnLock"])
        self.assertFalse(self.device.backlight.enabled)
        self.assertFalse(self.device.backlight.options & 0x04)
        self.assertTrue(self.session._backlight_state["enabled"] is False)

    def test_only_bound_keys_are_diverted(self):
        self.daemon.config = set_config_value(
            self.daemon.config, "keyboard.bindings.0x010A", {"id": "emoji"}
        )
        self.daemon.config = set_config_value(
            self.daemon.config, "keyboard.bindings.0x00E2", {"id": "none"}
        )
        self.apply()
        r = self.device.controls.reporting
        self.assertTrue(r[0x010A].diverted)
        self.assertTrue(r[0x00E2].diverted)
        self.assertFalse(r[0x0108].diverted)
        self.assertFalse(r[0x010C].diverted)
        self.assertEqual(self.session.key_actions[0x010A], {"id": "emoji"})
        # Every non-diverted key stays untouched (no raw_xy flag anywhere).
        self.assertFalse(any(r[cid].raw_xy for cid in r))

    def test_binding_for_a_key_absent_on_this_model_is_ignored(self):
        # 0x000A (Calculator) exists on full-size models but not this compact pad.
        self.daemon.config = set_config_value(
            self.daemon.config, "keyboard.bindings.0x000A", {"id": "none"}
        )
        self.apply()
        self.assertEqual(self.session.diverted_keys, set())
        self.assertEqual(self.session.key_actions, {})

    def test_removing_binding_releases_the_key(self):
        self.daemon.config = set_config_value(
            self.daemon.config, "keyboard.bindings.0x010A", {"id": "emoji"}
        )
        self.apply()
        self.assertTrue(self.device.controls.reporting[0x010A].diverted)
        self.daemon.config = set_config_value(self.daemon.config, "keyboard.bindings.0x010A", None)
        self.apply()
        self.assertFalse(self.device.controls.reporting[0x010A].diverted)
        self.assertEqual(self.session.diverted_keys, set())

    def test_diverted_key_press_runs_action_once_per_press(self):
        self.daemon.config = set_config_value(
            self.daemon.config, "keyboard.bindings.0x010A", {"id": "emoji"}
        )
        self.apply()
        self.session.on_notification(self.press([0x010A]))
        self.session.on_notification(self.press([0x010A]))  # still held: no new press
        self.assertEqual(self.runner.calls, [{"id": "emoji"}])
        self.assertEqual(self.session.last_activity["action"], "emoji")
        self.session.on_notification(self.press([]))         # release
        self.session.on_notification(self.press([0x010A]))   # press again
        self.assertEqual(self.runner.calls, [{"id": "emoji"}, {"id": "emoji"}])

    def test_swallowed_key_runs_nothing(self):
        self.daemon.config = set_config_value(
            self.daemon.config, "keyboard.bindings.0x010A", {"id": "none"}
        )
        self.apply()
        self.session.on_notification(self.press([0x010A]))
        self.assertEqual([c["id"] for c in self.runner.calls], ["none"])

    def test_custom_command_binding_passes_command(self):
        self.daemon.config = set_config_value(
            self.daemon.config,
            "keyboard.bindings.0x010A",
            {"id": "custom", "command": "echo hi"},
        )
        self.apply()
        self.session.on_notification(self.press([0x010A]))
        self.assertEqual(self.runner.calls, [{"id": "custom", "command": "echo hi"}])

    def test_restore_releases_diverted_keys(self):
        self.daemon.config = set_config_value(
            self.daemon.config, "keyboard.bindings.0x010A", {"id": "emoji"}
        )
        self.apply()
        self.session.restore()
        self.assertFalse(self.device.controls.reporting[0x010A].diverted)
        self.assertEqual(self.session.diverted_keys, set())

    def test_lock_state_and_platform_are_reported(self):
        from mousemaster.hidpp.features.multi_platform import PlatformOption, PlatformState

        self.device.lock_keys = object()
        self.device.multiplatform = object()
        self.device.read_locks = lambda: {"supported": True, "numLock": False, "capsLock": True, "scrollLock": False}
        platform_state = PlatformState(
            supported=True, can_set=True, host=0, platform_index=1, mode="mac", source=3,
            auto_platform_index=None,
            options=(PlatformOption("windows", 0, 0x0100), PlatformOption("mac", 1, 0x2000)),
        )
        applied = []

        def apply_os_mode(override):
            applied.append(override)
            if override:
                return True, kb.platform_state_dict(PlatformState(
                    supported=True, can_set=True, host=0, platform_index=0, mode=override, source=3,
                    auto_platform_index=None,
                    options=platform_state.options,
                ))
            return False, kb.platform_state_dict(platform_state)

        self.device.apply_os_mode = apply_os_mode
        self.device.read_platform = lambda: kb.platform_state_dict(platform_state)
        self.daemon.config = set_config_value(self.daemon.config, "keyboard.osMode", "windows")
        self.apply()
        self.assertEqual(applied, ["windows"])
        entry = self.session.state_entry()
        self.assertTrue(entry["locks"]["capsLock"])
        self.assertFalse(entry["locks"]["scrollLock"])
        self.assertEqual(entry["platform"]["mode"], "windows")
        self.assertTrue(entry["features"]["locks"])
        self.assertTrue(entry["features"]["canSetPlatform"])

    def test_notifications_refresh_locks_platform_backlight_and_fn_lock(self):
        from mousemaster.hidpp.features.multi_platform import PlatformOption, PlatformState
        from mousemaster.hidpp.features.fn_inversion import FnLockState

        self.device.lock_keys = object()
        self.device.multiplatform = object()
        self.apply()

        # Caps + Scroll lock broadcast.
        self.session.on_notification(Notification(
            device_index=1, feature_index=5, function=0,
            data=bytes([0x06] + [0] * 15), feature_id=0x4220,
        ))
        self.assertTrue(self.session._lock_state["capsLock"])
        self.assertTrue(self.session._lock_state["scrollLock"])
        self.assertFalse(self.session._lock_state["numLock"])

        # Platform change broadcast; refresh re-reads descriptors.
        mac_state = PlatformState(
            supported=True, can_set=True, host=0, platform_index=1, mode="mac", source=2,
            auto_platform_index=None,
            options=(PlatformOption("windows", 0, 0x0100), PlatformOption("mac", 1, 0x2000)),
        )
        self.device.read_platform = lambda: kb.platform_state_dict(mac_state)
        self.session.on_notification(Notification(
            device_index=1, feature_index=9, function=0,
            data=bytes([0, 1, 2] + [0] * 13), feature_id=0x4531,
        ))
        self.assertEqual(self.session._platform_state["mode"], "mac")
        self.assertEqual(self.session._platform_state["source"], 2)

        # Backlight key press broadcast: re-read the live state.
        self.device.backlight.enabled = False
        self.device.backlight.options = 0x0D
        self.session.on_notification(Notification(
            device_index=1, feature_index=11, function=0,
            data=bytes(16), feature_id=0x1982,
        ))
        self.assertFalse(self.session._backlight_state["enabled"])

        # Fn+Esc toggled inversion: re-read Fn lock.
        self.device.fn_inversion.state.update({"fnLock": False})
        self.device.read_fn_state = lambda: {"supported": True, "feature": "0x40A3", "fnLock": False, "defaultFnLock": False}
        self.session.on_notification(Notification(
            device_index=1, feature_index=12, function=1,
            data=bytes([0, 1, 0, 1] + [0] * 12), feature_id=0x40A3,
        ))
        self.assertFalse(self.session._fn_state["fnLock"])

    def test_battery_charging_flag_is_reported(self):
        self.device.read_battery = lambda: (30, True)
        self.session.refresh_battery()
        entry = self.session.state_entry()
        self.assertEqual(entry["battery"], 30)
        self.assertTrue(entry["charging"])

    def test_state_entry_reports_capabilities_and_keys(self):
        self.apply()
        entry = self.session.state_entry()
        self.assertEqual(entry["kind"], "keyboard")
        self.assertEqual(entry["formFactor"], "compact")
        self.assertTrue(entry["features"]["backlight"])
        self.assertTrue(entry["features"]["fnLock"])
        self.assertEqual(entry["features"]["specialKeys"], 3)  # 0x010A, 0x0108, 0x00E2
        self.assertEqual(entry["features"]["keys"], 4)
        self.assertEqual(entry["backlight"]["maxLevel"], 7)
        self.assertTrue(entry["fnLock"]["fnLock"])
        cids = [item["cid"] for item in entry["keys"]]
        self.assertIn("0x010A", cids)
        self.assertIn("0x010C", cids)


class FakeLockHidpp:
    def __init__(self, mask):
        self.mask = mask
        self.calls = []

    def call(self, feature_id, function, params=b"", *, report_type=None):
        self.calls.append((feature_id, function))
        return bytes([self.mask] + [0] * 15)


class LockKeyStateTests(unittest.TestCase):
    def test_lock_bits_follow_hid_led_order(self):
        from mousemaster.hidpp.features.lock_keys import LockKeyState

        def read(mask):
            fake = FakeLockHidpp(mask)
            feature = LockKeyState(fake)
            state = feature.read()
            self.assertEqual(fake.calls, [(0x4220, 0)])
            return state

        self.assertFalse(any(vars(read(0)).values()))
        caps = read(0x02)
        self.assertTrue(caps.caps_lock)
        self.assertFalse(caps.num_lock)
        self.assertFalse(caps.scroll_lock)
        scroll = read(0x04)
        self.assertTrue(scroll.scroll_lock)
        both = read(0x05)
        self.assertTrue(both.num_lock)
        self.assertTrue(both.scroll_lock)

    def test_mask_helper_for_notifications(self):
        state = kb.lock_state_from_mask(0x06)
        self.assertEqual(state, {"supported": True, "numLock": False, "capsLock": True, "scrollLock": True})


class FakeMultiHidpp:
    def __init__(self, *, current=1, can_set=True, descriptors=None):
        self.current = current
        self.can_set = can_set
        self.descriptors = descriptors or [
            (0, 0, 0x0100),  # Windows
            (1, 1, 0x2000),  # macOS
            (2, 2, 0x4000),  # iOS: not a panel mode
        ]
        self.calls = []

    def call(self, feature_id, function, params=b"", *, report_type=None):
        self.calls.append((feature_id, function, bytes(params)))
        assert feature_id == 0x4531
        if function == 0:
            caps = 0x0300 if self.can_set else 0x0100
            return bytes([caps >> 8, caps & 0xFF, 3, len(self.descriptors), 3, 0, self.current, 0] + [0] * 8)
        if function == 1:
            index = params[0]
            platform, desc, mask = self.descriptors[index]
            return bytes([platform, desc, mask >> 8, mask & 0xFF] + [0] * 12)
        if function == 2:
            host = params[0]
            return bytes([0 if host == 0xFF else host, 0x01, self.current, 0x03, 0xFF, 0xFF] + [0] * 10)
        if function == 3:
            host, platform = params[0], params[1]
            assert host == 0
            self.current = platform
            return bytes(16)
        raise AssertionError(f"unexpected function {function}")


class MultiPlatformTests(unittest.TestCase):
    def test_reads_descriptors_and_current_mac_mode(self):
        from mousemaster.hidpp.features.multi_platform import MultiPlatform

        fake = FakeMultiHidpp(current=1)
        state = MultiPlatform(fake).read()
        self.assertTrue(state.supported)
        self.assertTrue(state.can_set)
        self.assertEqual(state.host, 0)
        self.assertEqual(state.platform_index, 1)
        self.assertEqual(state.mode, "mac")
        self.assertEqual([(o.mode, o.platform_index) for o in state.options], [("windows", 0), ("mac", 1)])

    def test_switches_host_mode_and_reads_back(self):
        from mousemaster.hidpp.features.multi_platform import MultiPlatform

        fake = FakeMultiHidpp(current=1)
        feature = MultiPlatform(fake)
        state = feature.set_mode("windows")
        self.assertEqual(state.mode, "windows")
        self.assertEqual(fake.current, 0)
        self.assertIn((0x4531, 3, bytes([0, 0, 0])), fake.calls)
        state = feature.set_mode("mac")
        self.assertEqual(state.mode, "mac")
        self.assertEqual(fake.current, 1)

    def test_read_only_keyboard_rejects_mode_switch(self):
        from mousemaster.hidpp.features.multi_platform import MultiPlatform

        fake = FakeMultiHidpp(can_set=False)
        feature = MultiPlatform(fake)
        self.assertFalse(feature.read().can_set)
        with self.assertRaises(ValueError):
            feature.set_mode("windows")

    def test_unknown_mode_is_rejected(self):
        from mousemaster.hidpp.features.multi_platform import MultiPlatform

        with self.assertRaises(ValueError):
            MultiPlatform(FakeMultiHidpp()).set_mode("linux")


class KeyboardCatalogueTests(unittest.TestCase):
    def test_key_catalogue_puts_special_keys_first_and_hides_nothing(self):
        controls = FakeKeyboardControls(cids=(0x010C, 0x010A, 0x00E2, 0x0108, 0x0118))
        keys = kb.list_keyboard_keys(controls)
        self.assertEqual([k["cid"] for k in keys], ["0x00E2", "0x0108", "0x010A", "0x010C", "0x0118"])
        self.assertEqual([k["group"] for k in keys], ["special", "special", "special", "standard", "standard"])
        self.assertEqual(kb.key_label(0x010A), "Screenshot")
        self.assertEqual(kb.key_label(0x9999), "Key 0x9999")

    def test_form_factor_distinguishes_full_size_and_compact(self):
        self.assertEqual(kb.keyboard_form_factor("MX Keys"), "full")
        self.assertEqual(kb.keyboard_form_factor("MX Keys S"), "full")
        self.assertEqual(kb.keyboard_form_factor("MX Keys Mini"), "compact")
        self.assertEqual(kb.keyboard_form_factor("MX Mechanical Mini"), "compact")
        self.assertEqual(kb.keyboard_form_factor("MX Mechanical"), "full")
        self.assertEqual(kb.keyboard_form_factor("MX MCHNCL M"), "full")

    def test_canonical_cid(self):
        self.assertEqual(kb.canonical_cid("0x10a"), "0x010A")
        self.assertEqual(kb.canonical_cid(0x00E2), "0x00E2")
        with self.assertRaises(ValueError):
            kb.canonical_cid(0)
        with self.assertRaises(ValueError):
            kb.canonical_cid("nope")


class FakeBacklightEndpoint:
    """Captures Backlight2 calls so the wire payload can be asserted."""

    def __init__(self, version=3):
        self.version = version
        self.calls = []

    def call(self, feature_id, function, params=b"", *, report_type=None):
        self.calls.append((feature_id, function, bytes(params)))
        return bytes(16)

    def feature_table(self):
        return [SimpleNamespace(index=1, feature_id=0x1982, version=self.version)]


class BacklightProtocolTests(unittest.TestCase):
    def _config(self, options=0x0D):
        raw = bytes(16)
        return BacklightConfig(
            raw=raw, enabled=True, options=options, capabilities=0x3D, mode=MODE_AUTO,
            effect=4, level=6, hands_out=3, hands_in=6, powered=60, not_powered=9,
        )

    def test_set_config_uses_function_1_and_static_effect_on_v3(self):
        from mousemaster.hidpp.features.backlight import Backlight2

        endpoint = FakeBacklightEndpoint(version=3)
        feature = Backlight2(endpoint)
        feature.set_config(self._config(), enabled=True, mode=MODE_PERMANENT_MANUAL, level=5, battery_save=True)
        feature_id, function, payload = endpoint.calls[-1]
        self.assertEqual(feature_id, 0x1982)
        self.assertEqual(function, 1)
        self.assertEqual(payload[0], 1)          # enabled
        self.assertEqual(payload[2], 0)          # static effect (not "unchanged")
        self.assertEqual(payload[3], 5)          # manual level
        self.assertEqual(payload[4:6], (3).to_bytes(2, "little"))
        self.assertEqual(payload[6:8], (6).to_bytes(2, "little"))
        self.assertEqual(payload[8:10], (60).to_bytes(2, "little"))
        self.assertEqual(payload[10:12], (9).to_bytes(2, "little"))
        # mode 3 in bits 3-4, PWR_SAVE kept, WOW kept
        self.assertEqual(payload[1], 0x1D)

    def test_clearing_battery_save_and_mode_auto(self):
        from mousemaster.hidpp.features.backlight import Backlight2

        endpoint = FakeBacklightEndpoint(version=3)
        feature = Backlight2(endpoint)
        feature.set_config(self._config(), enabled=True, mode=MODE_AUTO, level=6, battery_save=False)
        payload = endpoint.calls[-1][2]
        self.assertEqual(payload[1], 0x09)       # wow kept, auto mode, pwr-save cleared
        self.assertEqual(payload[2], 0)
        self.assertEqual(payload[3], 6)          # stored level preserved

    def test_older_backlight_keeps_its_current_effect(self):
        from mousemaster.hidpp.features.backlight import Backlight2

        endpoint = FakeBacklightEndpoint(version=1)
        feature = Backlight2(endpoint)
        feature.set_config(self._config(), enabled=True, mode=MODE_AUTO, level=6, battery_save=True)
        payload = endpoint.calls[-1][2]
        self.assertEqual(payload[2], 0xFF)       # no-change sentinel for v1


if __name__ == "__main__":
    unittest.main()
