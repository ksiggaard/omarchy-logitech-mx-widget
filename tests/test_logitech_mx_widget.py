# SPDX-License-Identifier: GPL-3.0-or-later
"""Unit tests for Logitech MX Widget's config, action routing and gesture logic."""

from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))

from logitechmx.actions import ActionRunner
from logitechmx.config import (
    ACTION_IDS,
    CONTROL_BY_KEY,
    ConfigError,
    default_config,
    normalize_action,
    normalize_config,
    set_config_value,
)
from logitechmx.gestures import (
    Feedback,
    Gesture,
    GestureRecognizer,
    GestureThresholds,
)
from logitechmx.actions import ActionRunner


class ConfigTests(unittest.TestCase):
    def test_defaults_cover_every_mx_master_4_programmable_control(self):
        cfg = default_config()
        self.assertEqual(set(cfg["buttons"]), set(CONTROL_BY_KEY))
        self.assertEqual(
            set(CONTROL_BY_KEY),
            {"gesture", "actions_ring", "back", "forward", "middle", "mode_shift"},
        )
        self.assertEqual(cfg["buttons"]["mode_shift"]["action"]["id"], "scroll_mode_toggle")
        self.assertEqual(cfg["buttons"]["actions_ring"]["action"]["id"], "menu_root")
        self.assertEqual(cfg["buttons"]["gesture"]["mode"], "gestures")

    def test_roundtrip_of_a_valid_config_is_stable(self):
        cfg = default_config()
        self.assertEqual(normalize_config(copy.deepcopy(cfg)), cfg)

    def test_set_vertical_and_thumbwheel(self):
        cfg = default_config()
        cfg = set_config_value(cfg, "vertical.invert", True)
        cfg = set_config_value(cfg, "vertical.smooth", True)
        cfg = set_config_value(cfg, "thumbwheel.mode", "actions")
        cfg = set_config_value(cfg, "thumbwheel.left", {"id": "window_prev"})
        self.assertTrue(cfg["vertical"]["invert"])
        self.assertTrue(cfg["vertical"]["smooth"])
        self.assertEqual(cfg["thumbwheel"]["left"], {"id": "window_prev"})
        self.assertEqual(cfg["thumbwheel"]["right"], {"id": "workspace_next"})

    def test_set_gesture_map_action(self):
        cfg = set_config_value(default_config(), "buttons.gesture.map.up", {"id": "layout_floating"})
        self.assertEqual(cfg["buttons"]["gesture"]["map"]["up"], {"id": "layout_floating"})
        # Other gestures are untouched.
        self.assertEqual(cfg["buttons"]["gesture"]["map"].get("left")["id"], "workspace_prev")

    def test_gesture_guide_defaults_on_and_can_be_turned_off(self):
        cfg = default_config()
        self.assertTrue(cfg["gestures"]["guide"])
        cfg = set_config_value(cfg, "gestures.guide", False)
        self.assertFalse(cfg["gestures"]["guide"])
        self.assertEqual(normalize_config(copy.deepcopy(cfg)), cfg)

    def test_change_button_mode_uses_current_mapping_as_a_starting_point(self):
        cfg = set_config_value(default_config(), "buttons.gesture.mode", "single")
        self.assertEqual(cfg["buttons"]["gesture"]["mode"], "single")
        self.assertEqual(cfg["buttons"]["gesture"]["action"]["id"], "menu_apps")
        cfg = set_config_value(cfg, "buttons.gesture.action", {"id": "menu_root"})
        self.assertEqual(cfg["buttons"]["gesture"]["action"], {"id": "menu_root"})
        cfg = set_config_value(cfg, "buttons.gesture.mode", "gestures")
        self.assertEqual(cfg["buttons"]["gesture"]["map"]["tap"], {"id": "menu_root"})

    def test_custom_command_is_trimmed_and_validated(self):
        cfg = set_config_value(default_config(), "buttons.back.mode", "single")
        cfg = set_config_value(cfg, "buttons.back.action", {"id": "custom", "command": "  omarchy-launch-browser  "})
        self.assertEqual(
            cfg["buttons"]["back"]["action"],
            {"id": "custom", "command": "omarchy-launch-browser"},
        )

    def test_bad_values_are_rejected(self):
        cfg = default_config()
        bad = [
            ("vertical.invert", "yes"),
            ("gestures.sensitivity", "turbo"),
            ("gestures.guide", "yes"),
            ("gestures.holdMs", 100),
            ("gestures.holdMs", 99999),
            ("thumbwheel.mode", "spin"),
            ("buttons.gesture.mode", "magic"),
            ("buttons.gesture.map.up", {"id": "not.an.action"}),
            ("buttons.gesture.map.unknown", {"id": "none"}),
            ("buttons.nonexistent.action", {"id": "none"}),
            ("buttons.back.action", {"id": "custom", "command": "a\nrm -rf /"}),
            ("buttons.back.action", {"id": "custom", "command": ""}),
            ("buttons.back.action", {"id": "custom", "command": "x" * 257}),
            ("bogus.path", True),
        ]
        for path, value in bad:
            with self.subTest(path=path, value=value):
                with self.assertRaises(ConfigError):
                    set_config_value(cfg, path, value)

    def test_unknown_button_in_file_is_rejected(self):
        with self.assertRaises(ConfigError):
            normalize_config({"buttons": {"left_click": {"mode": "native"}}})

    def test_actions_in_wrong_mode_are_rejected(self):
        with self.assertRaises(ConfigError):
            set_config_value(default_config(), "buttons.back.action", {"id": "menu_root"})
        with self.assertRaises(ConfigError):
            set_config_value(default_config(), "buttons.gesture.action", {"id": "menu_root"})

    def test_action_string_form_normalizes(self):
        self.assertEqual(normalize_action("workspace_next"), {"id": "workspace_next"})
        self.assertEqual(normalize_action({"id": "none", "extra": 1}), {"id": "none"})

    def test_swap_gesture_ring_exchanges_mappings_once(self):
        original = default_config()
        self.assertFalse(original["swapGestureRing"])
        swapped = set_config_value(original, "swapGestureRing", True)
        self.assertTrue(swapped["swapGestureRing"])
        self.assertEqual(swapped["buttons"]["gesture"], original["buttons"]["actions_ring"])
        self.assertEqual(swapped["buttons"]["actions_ring"], original["buttons"]["gesture"])
        self.assertEqual(swapped["buttons"]["back"], original["buttons"]["back"])
        # Setting the same value again must not swap a second time.
        self.assertEqual(set_config_value(swapped, "swapGestureRing", True), swapped)
        restored = set_config_value(swapped, "swapGestureRing", False)
        self.assertFalse(restored["swapGestureRing"])
        self.assertEqual(restored["buttons"]["gesture"], original["buttons"]["gesture"])
        self.assertEqual(restored["buttons"]["actions_ring"], original["buttons"]["actions_ring"])

    def test_swapped_flag_roundtrips_through_normalization(self):
        swapped = set_config_value(default_config(), "swapGestureRing", True)
        self.assertEqual(normalize_config(copy.deepcopy(swapped)), swapped)

    def test_swap_flag_must_be_boolean(self):
        with self.assertRaises(ConfigError):
            set_config_value(default_config(), "swapGestureRing", "yes")


class ActionTests(unittest.TestCase):
    def setUp(self):
        self.runner = ActionRunner()

    def test_obvious_omarchy_actions_are_mapped(self):
        expected = {
            "menu_root": ("omarchy-menu", ["toggle", "root"]),
            "menu_apps": ("omarchy-menu", ["toggle", "apps"]),
            "window_prev": ("hyprctl", ["dispatch", "hl.dsp.window.cycle_next({ next = false })"]),
            "window_next": ("hyprctl", ["dispatch", "hl.dsp.window.cycle_next()"]),
            "layout_next": ("omarchy-hyprland-workspace-layout-toggle", []),
            "layout_floating": ("omarchy-hyprland-workspace-layout-toggle", ["floating"]),
        }
        for action_id, (program, tail) in expected.items():
            with self.subTest(action=action_id):
                argv = self.runner.command_for(action_id)
                self.assertIsNotNone(argv)
                self.assertTrue(argv[0].endswith(program), argv)
                self.assertEqual(argv[1:], tail)

    def test_workspace_actions_stay_inside_the_monitors_block(self):
        # DP-3 has block 2 (21-30). Moving next from 21, prev from 22, and
        # clamping at either end all use Omarchy's per-monitor focus helper.
        cases = [
            ((21, 2), "workspace_next", "o.workspaces.focus(2)"),
            ((22, 2), "workspace_prev", "o.workspaces.focus(1)"),
            ((21, 2), "workspace_prev", "o.workspaces.focus(1)"),
            ((30, 2), "workspace_next", "o.workspaces.focus(10)"),
            # A guest from another block recovers to this monitor's slot 1.
            ((20, 2), "workspace_next", "o.workspaces.focus(1)"),
            ((20, 2), "workspace_prev", "o.workspaces.focus(1)"),
            ((21, 2), "window_move_next", "o.workspaces.move_window(2)"),
            ((22, 2), "window_move_prev", "o.workspaces.move_window(1)"),
        ]
        for (workspace_id, block), action_id, expression in cases:
            with self.subTest(action=action_id, workspace=workspace_id, block=block):
                self.runner._workspace_context = lambda wid=workspace_id, blk=block: (wid, blk)
                argv = self.runner.command_for(action_id)
                self.assertTrue(argv[0].endswith("hyprctl"), argv)
                self.assertEqual(argv[1:], ["dispatch", expression])

    def test_every_catalog_action_other_than_custom_and_toggle_has_a_route(self):
        for action_id in sorted(ACTION_IDS - {"none", "custom", "scroll_mode_toggle"}):
            with self.subTest(action=action_id):
                self.assertIsNotNone(self.runner.command_for(action_id), action_id)

    def test_nothing_does_not_spawn(self):
        called = []
        self.runner.launch = lambda argv: called.append(argv) or True
        self.assertTrue(self.runner.run({"id": "none"}))
        self.assertEqual(called, [])

    def test_custom_command_runs_through_sh(self):
        called = []
        self.runner.launch = lambda argv: called.append(argv) or True
        self.assertTrue(self.runner.run({"id": "custom", "command": "printf hi"}))
        self.assertEqual(called, [["/bin/sh", "-c", "printf hi"]])


class GestureTests(unittest.TestCase):
    def make(self, **thresholds):
        params = {"drag_units": 200, "drag_samples": 3, "hold_ms": 500, "double_tap_ms": 400}
        params.update(thresholds)
        return GestureRecognizer(
            GestureThresholds(**params),
            bound=lambda cid: set(Gesture) - {Gesture.DOUBLE_TAP},
        )

    def run_press(self, r, *, duration_ms, dx=0, dy=0, samples=0):
        r.press(1, now=0.0)
        out = []
        for i in range(samples):
            t = duration_ms / 1000 * (i + 1) / (samples + 1)
            out.extend(r.tick(now=t))
            out.extend(r.movement(dx // samples, dy // samples, now=t))
        end = duration_ms / 1000
        out.extend(r.tick(now=end))
        out.extend(r.release(1, now=end))
        return [item.gesture for item in out]

    def test_short_tap_fires_without_double_tap_wait(self):
        r = self.make()
        r.press(1, now=0.0)
        self.assertEqual([x.gesture for x in r.release(1, now=0.12)], [Gesture.TAP])

    def test_hold_fires_while_button_is_still_down_and_not_again(self):
        r = self.make()
        r.press(1, now=0.0)
        self.assertEqual([x.gesture for x in r.tick(now=0.6)], [Gesture.HOLD])
        self.assertEqual(r.tick(now=1.5), [])
        self.assertEqual(r.release(1, now=2.0), [])

    def test_four_drag_directions(self):
        cases = [
            (300, 0, Gesture.DRAG_RIGHT),
            (-300, 0, Gesture.DRAG_LEFT),
            (0, -300, Gesture.DRAG_UP),
            (0, 300, Gesture.DRAG_DOWN),
        ]
        for dx, dy, want in cases:
            with self.subTest(dx=dx, dy=dy):
                self.assertEqual(self.run_press(self.make(), duration_ms=600, dx=dx, dy=dy, samples=10), [want])

    def test_accidental_click_displacement_is_not_a_drag(self):
        # One 98-unit jolt is the worst accidental displacement measured on an MX4.
        r = self.make()
        self.assertEqual(self.run_press(r, duration_ms=150, dx=98, dy=0, samples=1), [Gesture.TAP])

    def test_drag_requires_continuity_as_well_as_distance(self):
        r = self.make()
        self.assertEqual(self.run_press(r, duration_ms=450, dx=500, dy=0, samples=2), [Gesture.TAP])

    def test_high_sensitivity_turns_a_short_drag_into_a_gesture(self):
        self.assertEqual(
            self.run_press(self.make(drag_units=350), duration_ms=500, dx=360, dy=0, samples=6),
            [Gesture.DRAG_RIGHT],
        )

    def test_click_jolt_does_not_turn_a_tap_into_a_drag(self):
        recognizer = GestureRecognizer(
            GestureThresholds(drag_units=600, drag_samples=4, hold_ms=500),
            bound=lambda cid: {Gesture.TAP, Gesture.DRAG_LEFT, Gesture.DRAG_RIGHT},
        )
        # A click nudging the sensor left by ~100 units per sample.
        self.assertEqual(
            self.run_press(recognizer, duration_ms=120, dx=-250, dy=0, samples=3),
            [Gesture.TAP],
        )

    def test_diagonal_uses_dominant_axis(self):
        r = self.make()
        self.assertEqual(self.run_press(r, duration_ms=600, dx=250, dy=-400, samples=10), [Gesture.DRAG_UP])

    def test_tap_only_map_ignores_movement_and_long_hold(self):
        recognizer = GestureRecognizer(
            GestureThresholds(drag_units=200, drag_samples=3, hold_ms=500),
            bound=lambda cid: {Gesture.TAP},
        )
        self.assertEqual(
            self.run_press(recognizer, duration_ms=900, dx=600, dy=0, samples=12),
            [Gesture.TAP],
        )

    def test_unmapped_drag_and_hold_fall_back_to_tap(self):
        recognizer = GestureRecognizer(
            GestureThresholds(drag_units=200, drag_samples=3, hold_ms=500),
            bound=lambda cid: {Gesture.TAP},
        )
        self.assertEqual(
            self.run_press(recognizer, duration_ms=900, dx=800, dy=0, samples=20),
            [Gesture.TAP],
        )

    def test_bound_drag_still_fires_when_any_direction_is_mapped(self):
        recognizer = GestureRecognizer(
            GestureThresholds(drag_units=200, drag_samples=3, hold_ms=500),
            bound=lambda cid: {Gesture.TAP, Gesture.DRAG_LEFT, Gesture.DRAG_RIGHT},
        )
        self.assertEqual(
            self.run_press(recognizer, duration_ms=600, dx=300, dy=0, samples=10),
            [Gesture.DRAG_RIGHT],
        )

    def test_preview_only_reports_direction_that_will_fire(self):
        r = GestureRecognizer(
            GestureThresholds(drag_units=600, drag_samples=2, hold_ms=500),
            bound=lambda cid: {Gesture.TAP, Gesture.DRAG_LEFT, Gesture.DRAG_RIGHT},
        )
        r.press(1, now=0)
        self.assertIsNone(r.preview(1))
        r.movement(120, 0, now=0.01)
        self.assertIsNone(r.preview(1))
        self.assertEqual([item.gesture for item in r.release(1, now=0.02)], [Gesture.TAP])
        r.press(2, now=0.03)
        r.movement(320, 0, now=0.04)
        r.movement(320, 0, now=0.05)
        self.assertIs(r.preview(2), Gesture.DRAG_RIGHT)
        emitted = r.release(2, now=0.06)
        self.assertEqual([item.gesture for item in emitted], [Gesture.DRAG_RIGHT])

    def test_feedback_reports_crossing_and_confirmation(self):
        events = []
        r = GestureRecognizer(GestureThresholds(), feedback=lambda k, g: events.append((k, g)))
        r.press(1, now=0.0)
        for i in range(5):
            r.movement(100, 0, now=0.02 * (i + 1))
        self.assertIn((Feedback.CROSSED, Gesture.DRAG_RIGHT), events)
        r.release(1, now=0.2)
        self.assertEqual(events[-1], (Feedback.CONFIRMED, Gesture.DRAG_RIGHT))

    def test_indicator_follows_normalized_drag_offset(self):
        r = GestureRecognizer(
            GestureThresholds(drag_units=300, drag_samples=2, hold_ms=500),
            bound=lambda cid: {Gesture.TAP, Gesture.DRAG_LEFT, Gesture.DRAG_RIGHT},
        )
        r.press(1, now=0.0)
        self.assertEqual(r.position(1), (0.0, 0.0))
        r.movement(150, -75, now=0.01)
        x, y = r.position(1)
        self.assertAlmostEqual(x, 0.5)
        self.assertAlmostEqual(y, -0.25)
        r.release(1, now=0.02)
        self.assertEqual(r.position(1), (0.0, 0.0))

    def test_drag_selection_is_live_until_release(self):
        r = GestureRecognizer(
            GestureThresholds(drag_units=300, drag_samples=2, hold_ms=500),
            bound=lambda cid: {Gesture.TAP, Gesture.DRAG_LEFT, Gesture.DRAG_RIGHT},
        )
        # Cross into right, reverse across into left, then release: left fires.
        r.press(1, now=0.0)
        r.movement(160, 0, now=0.01)
        r.movement(160, 0, now=0.02)
        self.assertIs(r.preview(1), Gesture.DRAG_RIGHT)
        r.movement(-700, 0, now=0.03)
        self.assertIs(r.preview(1), Gesture.DRAG_LEFT)
        self.assertEqual([item.gesture for item in r.release(1, now=0.04)], [Gesture.DRAG_LEFT])

        # Returning to the centre before release runs Tap instead.
        r.press(2, now=0.1)
        r.movement(160, 0, now=0.11)
        r.movement(160, 0, now=0.12)
        self.assertIs(r.preview(2), Gesture.DRAG_RIGHT)
        r.movement(-320, 0, now=0.13)
        self.assertIsNone(r.preview(2))
        self.assertEqual([item.gesture for item in r.release(2, now=0.14)], [Gesture.TAP])

    def test_active_flag_tracks_presses(self):
        r = self.make()
        self.assertFalse(r.active)
        r.press(1, now=0.0)
        self.assertTrue(r.active)
        r.release(1, now=0.1)
        self.assertFalse(r.active)


if __name__ == "__main__":
    unittest.main()
