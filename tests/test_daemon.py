# SPDX-License-Identifier: GPL-3.0-or-later
"""Mouse session tests with a fake HID++ mouse (no hardware needed)."""

from __future__ import annotations

import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))

from mousemaster.config import default_config, save_config
from mousemaster.daemon import Daemon
from mousemaster.daemon_support import DetentCounter
from mousemaster.gestures import GestureRecognizer
from mousemaster.sessions import MouseSession


class FakeWheel:
    def __init__(self):
        self.state = SimpleNamespace(diverted=False, high_resolution=False, inverted=False)

    def get_state(self):
        return SimpleNamespace(**vars(self.state))

    def set_state(self, *, diverted=None, high_resolution=None, inverted=None):
        if diverted is not None:
            self.state.diverted = diverted
        if high_resolution is not None:
            self.state.high_resolution = high_resolution
        if inverted is not None:
            self.state.inverted = inverted
        return self.get_state()


class FakeThumb:
    def __init__(self):
        self.state = SimpleNamespace(diverted=False, inverted=False)

    def get_state(self):
        return SimpleNamespace(**vars(self.state))

    def set_state(self, *, diverted=None, inverted=None):
        if diverted is not None:
            self.state.diverted = diverted
        if inverted is not None:
            self.state.inverted = inverted
        return self.get_state()

    def get_info(self):
        return SimpleNamespace(native_resolution=20, diverted_resolution=120, has_touch=True, has_proximity=True)


class FakeControls:
    def __init__(self):
        self.reporting = {}
        self.infos = {}
        for cid in [0x0052, 0x0053, 0x0056, 0x00C3, 0x00C4, 0x01A0]:
            self.reporting[cid] = SimpleNamespace(diverted=False, raw_xy=False, remapped_to=cid)
            self.infos[cid] = SimpleNamespace(
                control_id=cid,
                flags=0x30,
                extra_flags=0x01,
                is_divertable=True,
            )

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


class FakeMouseDevice:
    def __init__(self):
        self.name = "MX Master 4"
        self.connection = "receiver"
        self.hidpp = None
        self.wheel = FakeWheel()
        self.thumbwheel = FakeThumb()
        self.controls = FakeControls()
        self.smartshift = SimpleNamespace()
        self.battery = None
        self.haptic = None
        self.closed = False

    def toggle_wheel_mode(self):
        return "FREESPIN"

    def close(self):
        self.closed = True


class FakeRunner:
    def __init__(self):
        self.calls = []

    def run(self, action, *, device=None):
        self.calls.append(dict(action))
        return True


def make_mouse_session(daemon, device):
    session = MouseSession.__new__(MouseSession)
    session.daemon = daemon
    session.device = device
    session.key = "hidraw-fake:2"
    session.kind = "mouse"
    session.identity = SimpleNamespace(connection="receiver", display_name=device.name, form_factor="")
    session.battery = 70
    session.charging = False
    session.applied = False
    session.last_activity = {"control": "", "trigger": "", "action": "", "at": 0}
    session._single_actions = {}
    session._gesture_maps = {}
    session._thumb_mode = "scroll"
    session._thumb_actions = {}
    session._thumb_diverted_by_us = False
    session._detents = DetentCounter(1)
    session.recognizer = GestureRecognizer(bound=lambda cid: ())
    session._diverted_by_us = set()
    session._control_availability = {}
    session._active_gesture_cid = None
    session.gesture = {
        "active": False,
        "last": "",
        "at": 0,
        "control": "",
        "direction": "",
        "map": {},
        "guide": True,
    }
    return session


class MouseSessionTests(unittest.TestCase):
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
        self.device = FakeMouseDevice()
        self.session = make_mouse_session(self.daemon, self.device)

    def apply(self):
        self.session.apply_config(reset_recognizer=True)

    def test_default_mapping_diverts_gesture_panel_and_mode_shift_only(self):
        self.apply()
        r = self.device.controls.reporting
        self.assertEqual(r[0x00C3].diverted, True)
        self.assertEqual(r[0x00C3].raw_xy, True)
        self.assertEqual(r[0x01A0].diverted, True)
        self.assertEqual(r[0x01A0].raw_xy, False)
        self.assertEqual(r[0x00C4].diverted, True)
        for cid in (0x0052, 0x0053, 0x0056):
            self.assertFalse(r[cid].diverted, hex(cid))
        self.assertEqual(set(self.session._single_actions), {0x01A0, 0x00C4})
        self.assertEqual(set(self.session._gesture_maps), {0x00C3})

    def test_vertical_and_horizontal_scroll_are_applied(self):
        self.daemon.config["vertical"]["invert"] = True
        self.daemon.config["vertical"]["smooth"] = True
        self.daemon.config["thumbwheel"]["invert"] = True
        self.apply()
        self.assertTrue(self.device.wheel.state.inverted)
        self.assertTrue(self.device.wheel.state.high_resolution)
        self.assertFalse(self.device.thumbwheel.state.diverted)
        self.assertTrue(self.device.thumbwheel.state.inverted)
        self.assertEqual(self.session._thumb_mode, "scroll")

    def test_thumbwheel_action_mode_diverts_and_uses_detents(self):
        self.daemon.config["thumbwheel"]["mode"] = "actions"
        self.apply()
        self.assertTrue(self.device.thumbwheel.state.diverted)
        self.assertFalse(self.device.thumbwheel.state.inverted)
        from mousemaster.hidpp.notifications import ThumbWheelEvent, ThumbWheelStatus

        self.session._handle_thumbwheel(ThumbWheelEvent(delta=3, status=ThumbWheelStatus.ACTIVE))
        self.assertEqual(self.runner.calls, [])
        self.session._handle_thumbwheel(ThumbWheelEvent(delta=3, status=ThumbWheelStatus.ACTIVE))
        self.assertEqual([c["id"] for c in self.runner.calls], ["workspace_next"])
        self.session._handle_thumbwheel(ThumbWheelEvent(delta=-6, status=ThumbWheelStatus.ACTIVE))
        self.assertEqual([c["id"] for c in self.runner.calls], ["workspace_next", "workspace_prev"])
        self.session._handle_thumbwheel(ThumbWheelEvent(delta=0, status=ThumbWheelStatus.STOP))
        self.session._handle_thumbwheel(ThumbWheelEvent(delta=6, status=ThumbWheelStatus.ACTIVE))
        self.assertEqual(len(self.runner.calls), 3)

    def test_switching_thumbwheel_back_to_scroll_releases_it(self):
        self.daemon.config["thumbwheel"]["mode"] = "actions"
        self.apply()
        self.daemon.config["thumbwheel"]["mode"] = "scroll"
        self.daemon.config["thumbwheel"]["invert"] = True
        self.apply()
        self.assertFalse(self.device.thumbwheel.state.diverted)
        self.assertTrue(self.device.thumbwheel.state.inverted)

    def test_single_action_fires_on_press(self):
        self.apply()
        self.session._on_press(0x01A0)
        self.assertEqual(self.runner.calls, [{"id": "menu_root"}])
        self.session._on_press(0x00C4)
        self.assertEqual(self.runner.calls[-1], {"id": "scroll_mode_toggle"})

    def test_gesture_drag_fires_mapped_direction(self):
        self.apply()
        self.session._on_press(0x00C3)
        for _ in range(7):
            self.session.recognizer.movement(100, 0)
        self.session._on_release(0x00C3)
        self.assertEqual(self.runner.calls, [{"id": "workspace_next"}])

    def test_gesture_tap_fires_tap_action(self):
        self.apply()
        self.session._on_press(0x00C3)
        self.session._on_release(0x00C3)
        self.assertEqual(self.runner.calls, [{"id": "menu_apps"}])

    def test_hold_fires_on_tick_and_not_release(self):
        self.daemon.config["buttons"]["gesture"]["map"]["hold"] = {"id": "workspace_last"}
        self.apply()
        self.session._on_press(0x00C3)
        self.session._dispatch_gestures(self.session.recognizer.tick(now=10**9))
        self.session._on_release(0x00C3)
        self.assertEqual(self.runner.calls, [{"id": "workspace_last"}])

    def test_gesture_state_tracks_live_direction_and_mapping(self):
        self.daemon.config["buttons"]["mode_shift"] = {
            "mode": "gestures",
            "map": {
                "tap": {"id": "menu_root"},
                "hold": {"id": "none"},
                "up": {"id": "none"},
                "down": {"id": "none"},
                "left": {"id": "workspace_prev"},
                "right": {"id": "workspace_next"},
            },
        }
        self.apply()
        self.session._on_press(0x00C4)
        self.assertTrue(self.session.gesture["active"])
        self.assertEqual(self.session.gesture["control"], "mode_shift")
        self.assertEqual(self.session.gesture["direction"], "tap")
        self.assertEqual(self.session.gesture["map"]["tap"]["id"], "menu_root")
        self.assertEqual(self.session.gesture["map"]["left"]["id"], "workspace_prev")
        # A short movement stays on Tap and never lights up a side zone.
        self.session.recognizer.movement(100, 0)
        self.session._sync_gesture_direction()
        self.assertEqual(self.session.gesture["direction"], "tap")
        self.session.recognizer.movement(100, 0)
        self.session._sync_gesture_direction()
        self.assertEqual(self.session.gesture["direction"], "tap")
        # Once the side drag threshold is crossed, the highlighted side is
        # exactly the action fired on release; Tap must not also fire.
        for _ in range(4):
            self.session.recognizer.movement(100, 0)
        self.session._sync_gesture_direction()
        self.assertEqual(self.session.gesture["direction"], "right")
        self.session._on_release(0x00C4)
        self.assertFalse(self.session.gesture["active"])
        self.assertEqual(self.session.gesture["direction"], "")
        self.assertEqual(self.runner.calls, [{"id": "workspace_next"}])

    def test_live_gesture_file_tracks_indicator_and_release(self):
        self.daemon.sessions = {self.session.key: self.session}
        live = Path(self.tmp.name) / "gesture.json"
        with patch("mousemaster.daemon.gesture_path", return_value=live):
            self.daemon.publish_gesture_live()
            self.assertFalse(json.loads(live.read_text())["active"])
            self.apply()
            self.session._on_press(0x00C3)
            self.session.recognizer.movement(150, 0)
            self.session._sync_gesture_direction()
            self.daemon.publish_gesture_live()
            data = json.loads(live.read_text())
            self.assertTrue(data["active"])
            self.assertEqual(data["control"], "gesture")
            self.assertAlmostEqual(data["x"], 150 / 330, places=3)
            self.assertEqual(data["y"], 0.0)
            self.session._on_release(0x00C3)
            self.daemon.publish_gesture_live()
            self.assertFalse(json.loads(live.read_text())["active"])

    def test_gesture_guide_setting_is_published_in_state(self):
        self.apply()
        self.assertTrue(self.session.state_entry()["gesture"]["guide"])
        self.daemon.config["gestures"]["guide"] = False
        self.session.apply_config(reset_recognizer=False)
        self.assertFalse(self.session.state_entry()["gesture"]["guide"])

    def test_gesture_state_reports_hold_when_bound(self):
        self.daemon.config["buttons"]["gesture"]["map"]["hold"] = {"id": "workspace_last"}
        self.apply()
        self.session._on_press(0x00C3)
        self.assertEqual(self.session.gesture["direction"], "tap")
        self.session.tick(10**9)
        self.assertEqual(self.session.gesture["direction"], "hold")
        self.session._on_release(0x00C3)
        self.assertEqual(self.session.gesture["direction"], "")
        self.assertEqual(self.runner.calls, [{"id": "workspace_last"}])

    def test_tap_only_gesture_map_always_fires_tap(self):
        # This is the mode-shift-as-Omarchy-menu setup: only Tap is mapped.
        self.daemon.config["buttons"]["mode_shift"] = {
            "mode": "gestures",
            "map": {
                "tap": {"id": "menu_root"},
                "hold": {"id": "none"},
                "up": {"id": "none"},
                "down": {"id": "none"},
                "left": {"id": "none"},
                "right": {"id": "none"},
            },
        }
        self.apply()
        # Movement during the press must not become an unmapped drag.
        self.session._on_press(0x00C4)
        for _ in range(6):
            self.session.recognizer.movement(100, 0)
        self.session.recognizer.tick(now=10**9)
        self.session._on_release(0x00C4)
        self.assertEqual(self.runner.calls, [{"id": "menu_root"}])

    def test_gesture_button_without_hold_mapping_still_taps(self):
        self.apply()  # default gesture map: tap + drags, hold = none
        self.session._on_press(0x00C3)
        self.session.recognizer.tick(now=10**9)
        self.session._on_release(0x00C3)
        self.assertEqual(self.runner.calls, [{"id": "menu_apps"}])

    def test_remapping_back_button_to_single_action_diverts_it(self):
        self.daemon.config["buttons"]["back"] = {"mode": "single", "action": {"id": "workspace_last"}}
        self.apply()
        self.assertTrue(self.device.controls.reporting[0x0053].diverted)
        self.session._on_press(0x0053)
        self.assertEqual(self.runner.calls, [{"id": "workspace_last"}])

    def test_swapped_config_puts_gestures_on_the_ring_button(self):
        from mousemaster.config import set_config_value

        self.daemon.config = set_config_value(self.daemon.config, "swapGestureRing", True)
        self.apply()
        self.assertEqual(self.session._single_actions.get(0x00C3), {"id": "menu_root"})
        self.assertIn(0x01A0, self.session._gesture_maps)
        self.assertNotIn(0x00C3, self.session._gesture_maps)
        self.assertTrue(self.device.controls.reporting[0x01A0].raw_xy)
        self.assertFalse(self.device.controls.reporting[0x00C3].raw_xy)
        self.session._on_press(0x00C3)
        self.assertEqual(self.runner.calls, [{"id": "menu_root"}])
        self.session._on_press(0x01A0)
        for _ in range(5):
            self.session.recognizer.movement(300, 0)
        self.session._on_release(0x01A0)
        self.assertEqual(self.runner.calls[-1], {"id": "workspace_next"})

    def test_restore_releases_only_what_we_diverted(self):
        self.apply()
        self.session.restore()
        for cid in (0x00C3, 0x01A0, 0x00C4):
            self.assertFalse(self.device.controls.reporting[cid].diverted, hex(cid))
            self.assertFalse(self.device.controls.reporting[cid].raw_xy, hex(cid))
        self.assertEqual(self.session._diverted_by_us, set())

    def test_raw_xy_capability_falls_back_to_native(self):
        self.device.controls.infos[0x00C3].extra_flags = 0
        self.apply()
        self.assertFalse(self.device.controls.reporting[0x00C3].diverted)
        self.assertEqual(self.session._gesture_maps, {})
        self.assertNotIn(0x00C3, self.session._single_actions)

    def test_state_entry_reports_control_availability_per_model(self):
        # An Anywhere 3S-style mouse has neither gesture button nor Actions Ring.
        for cid in (0x00C3, 0x01A0):
            del self.device.controls.infos[cid]
            del self.device.controls.reporting[cid]
        self.daemon.config["buttons"]["actions_ring"] = {"mode": "single", "action": {"id": "menu_root"}}
        self.daemon.config["buttons"]["gesture"] = {"mode": "gestures", "map": {"tap": {"id": "none"}, "hold": {"id": "none"}, "up": {"id": "none"}, "down": {"id": "none"}, "left": {"id": "none"}, "right": {"id": "none"}}}
        self.apply()
        entry = self.session.state_entry()
        availability = {item["key"]: item for item in entry["controls"]}
        self.assertFalse(availability["gesture"]["available"])
        self.assertFalse(availability["actions_ring"]["available"])
        self.assertTrue(availability["back"]["available"])
        self.assertTrue(availability["back"]["rawXy"])
        self.assertTrue(availability["mode_shift"]["available"])
        self.assertNotIn(0x00C3, self.session._gesture_maps)
        self.assertNotIn(0x01A0, self.session._single_actions)

    def test_state_entry_does_not_query_controls_from_device(self):
        self.apply()
        self.device.controls.list_controls = lambda: (_ for _ in ()).throw(
            AssertionError("state_entry must use the cached control table")
        )
        entry = self.session.state_entry()
        self.assertEqual(entry["features"]["controls"], 6)

    def test_state_entry_describes_mouse(self):
        self.apply()
        entry = self.session.state_entry()
        self.assertEqual(entry["kind"], "mouse")
        self.assertEqual(entry["name"], "MX Master 4")
        self.assertEqual(entry["battery"], 70)
        self.assertTrue(entry["applied"])
        self.assertTrue(entry["features"]["wheel"])


class ClassicSmartShiftTests(unittest.TestCase):
    class FakeHidpp:
        def __init__(self):
            self.mode = 2
            self.threshold = 10
            self.default = 10
            self.calls = []

        def call(self, feature_id, function, params=b"", *, report_type=None):
            self.calls.append((feature_id, function, bytes(params)))
            assert feature_id == 0x2110
            if function == 0:
                return bytes([self.mode, self.threshold, self.default] + [0] * 13)
            if function == 1:
                self.mode, self.threshold = params[0], params[1]
                return bytes(16)
            raise AssertionError(function)

    def test_reads_and_toggles_mx_master_3_smartshift(self):
        from mousemaster.hidpp.features.scroll import ClassicSmartShift, WheelMode

        fake = self.FakeHidpp()
        feature = ClassicSmartShift(fake)
        state = feature.get_state()
        self.assertEqual(state.mode, WheelMode.RATCHET)
        self.assertEqual(state.auto_disengage, 10)
        self.assertEqual(state.default_auto_disengage, 10)

        state = feature.set_state(mode=WheelMode.FREESPIN)
        self.assertEqual(state.mode, WheelMode.FREESPIN)
        self.assertIn((0x2110, 1, bytes([1, 10])), fake.calls)
        state = feature.set_state(mode=WheelMode.RATCHET, auto_disengage=20)
        self.assertEqual(state.mode, WheelMode.RATCHET)
        self.assertEqual(state.auto_disengage, 20)
        self.assertIn((0x2110, 1, bytes([2, 20])), fake.calls)


class DiscoveryTests(unittest.TestCase):
    def test_bluetooth_keyboard_is_probed_at_direct_index(self):
        from mousemaster import device as device_module
        from mousemaster.hidpp.features.info import DeviceType

        class FakeNode:
            path = Path("/dev/hidraw9")
            vendor_id = 0x046D
            product_id = 0xB35B
            name = "MX Keys Mini"
            phys = ""
            report_ids = frozenset({0x11})
            supports_long = True
            supports_very_long = False

        class FakeTransport:
            def __init__(self, path):
                self.path = Path(path)
                self.opened = False
                self.closed = False

            def open(self):
                self.opened = True

            def close(self):
                self.closed = True

        calls = []

        def fake_probe(transport, index, **kwargs):
            calls.append(index)
            if index == 0xFF:
                return device_module.DeviceIdentity(
                    name="MX Keys Mini", friendly_name="MX Keys Mini", kind=DeviceType.KEYBOARD,
                    node=Path("/dev/hidraw9"), device_index=0xFF,
                )
            return None

        with patch.object(device_module, "discover_nodes", return_value=[FakeNode()]), \
                patch.object(device_module, "HidrawTransport", FakeTransport), \
                patch.object(device_module, "_probe_identity", side_effect=fake_probe):
            inventory = device_module.discover_all()

        self.assertEqual(calls, [0xFF])
        self.assertEqual(len(inventory.devices), 1)
        found = inventory.devices[0]
        self.assertEqual(found.kind, "keyboard")
        self.assertEqual(found.identity.connection, "direct")
        self.assertEqual(found.identity.form_factor, "compact")
        self.assertEqual(found.key, "hidraw9:255")

    def test_bluetooth_master3_vendor_report_descriptor_is_recognised(self):
        from mousemaster.hidpp.transport import _hidpp_report_ids

        descriptor = bytes.fromhex(
            "05010906a1018501050719e029e71500250175019508810295067508150026a4000507"
            "19002aa4008100c005010902a10185020901a100951075011500250105091901291081"
            "0205011601f826ff07750c95020930093181061581257f75089501093881069501050c"
            "0a38028106c0c00643ff0a0202a101851175089513150026ff000902810009029100c0"
        )
        self.assertEqual(_hidpp_report_ids(descriptor), {0x11})

    def test_owned_receiver_slots_are_skipped_on_rescan(self):
        from mousemaster import device as device_module
        from mousemaster.hidpp.features.info import DeviceType

        class FakeNode:
            path = Path("/dev/hidraw5")
            vendor_id = 0x046D
            product_id = 0xC548
            name = "Logitech USB Receiver"
            phys = ""
            report_ids = frozenset({0x11})
            supports_long = True
            supports_very_long = False

        class FakeTransport:
            def __init__(self, path):
                self.path = Path(path)

            def open(self):
                pass

            def close(self):
                pass

        calls = []

        def fake_probe(transport, index, **kwargs):
            calls.append(index)
            if index in (1, 3):
                return device_module.DeviceIdentity(
                    name=f"Device {index}", friendly_name="", kind=DeviceType.KEYBOARD if index == 1 else DeviceType.MOUSE,
                    node=Path("/dev/hidraw5"), device_index=index,
                )
            return None

        with patch.object(device_module, "discover_nodes", return_value=[FakeNode()]), \
                patch.object(device_module, "HidrawTransport", FakeTransport), \
                patch.object(device_module, "_probe_identity", side_effect=fake_probe):
            inventory = device_module.discover_all(skip_keys={"hidraw5:2"})

        self.assertNotIn(2, calls)
        self.assertEqual({item.index for item in inventory.devices}, {1, 3})


if __name__ == "__main__":
    unittest.main()


class ScanTests(unittest.TestCase):
    def test_background_scan_is_polled_and_applied(self):
        inv = SimpleNamespace(hidpp_nodes=2, permission_denied=False, error="", devices=[])
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            daemon = Daemon(
                runner=FakeRunner(),
                state_file=directory / "state.json",
                config_file=directory / "config.json",
                discovery=lambda skip_keys=None, **kwargs: inv,
            )
            daemon._start_scan()
            deadline = time.monotonic() + 1.0
            while not daemon._poll_scan() and time.monotonic() < deadline:
                time.sleep(0.005)
            self.assertEqual(daemon._inventory_nodes, 2)
            self.assertFalse(daemon._scan_in_flight)
