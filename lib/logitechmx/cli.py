# SPDX-License-Identifier: GPL-3.0-or-later
"""Command line interface used by the panel and for diagnostics."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

from logitechmx import keyboard as keyboard_domain
from logitechmx.config import (
    ACTION_CATALOG,
    CONTROLS,
    GESTURE_KEYS,
    ConfigError,
    config_path,
    default_config,
    load_config,
    log_path,
    pid_path,
    save_config,
    set_config_value,
    state_path,
)
from logitechmx.device import (
    Inventory,
    KeyboardDevice,
    MouseDevice,
    discover_all,
    open_discovered,
)

APP_VERSION = "1.8.0"
PLUGIN_ROOT = Path(__file__).resolve().parents[2]
SKILL_SOURCE = PLUGIN_ROOT / "skills" / "logitech-mx-widget"
RULE_SOURCE = PLUGIN_ROOT / "assets" / "70-logitech-mx-widget.rules"
RULE_TARGET = Path("/etc/udev/rules.d/70-logitech-mx-widget.rules")
RULE_LEGACY = Path("/etc/udev/rules.d/70-mouse-master.rules")


def _installed_rule() -> Path | None:
    if RULE_TARGET.exists():
        return RULE_TARGET
    if RULE_LEGACY.exists():
        return RULE_LEGACY
    return None
MAX_STATE_BYTES = 256 * 1024


def _empty_state(daemon: bool = False) -> dict:
    return {
        "version": 2,
        "daemon": daemon,
        "pid": 0,
        "updatedAt": 0,
        "permission": "unknown",
        "error": "",
        "configError": "",
        "devices": [],
        "connected": False,
        "device": "",
        "connection": "",
        "battery": None,
        "charging": False,
        "applied": False,
        "gesture": {"active": False, "last": "", "at": 0},
        "activity": {"control": "", "trigger": "", "action": "", "at": 0},
    }


def _pid_alive(pid: int) -> bool:
    if not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def read_state() -> dict:
    """Read the daemon's state file, rejecting stale or malformed data."""
    target = state_path()
    try:
        raw = target.read_bytes()
    except OSError:
        return _empty_state()
    if len(raw) > MAX_STATE_BYTES:
        return _empty_state()
    try:
        state = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return _empty_state()
    if not isinstance(state, dict):
        return _empty_state()
    base = _empty_state()
    for key in base:
        if key in state:
            base[key] = state[key]
    for key, value in state.items():
        if key not in base:
            base[key] = value
    if not isinstance(base.get("devices"), list):
        base["devices"] = []
    if base.get("daemon") and not _pid_alive(base.get("pid")):
        base["daemon"] = False
        base["connected"] = False
        base["applied"] = False
        base["devices"] = []
        base["gesture"] = {"active": False, "last": "", "at": 0}
    return base


def build_snapshot() -> dict:
    try:
        config = load_config()
        config_error = ""
    except ConfigError as exc:
        config = default_config()
        config_error = str(exc)
    state = read_state()
    if not state.get("configError") and config_error:
        state["configError"] = config_error
    return {
        "version": APP_VERSION,
        "config": config,
        "configError": config_error,
        "state": state,
        "actions": ACTION_CATALOG,
        "controls": [{"key": item["key"], "cid": f"0x{item['cid']:04X}"} for item in CONTROLS],
        "gestureKeys": list(GESTURE_KEYS),
        "paths": {
            "config": str(config_path()),
            "state": str(state_path()),
            "log": str(log_path()),
        },
    }


def _discover_with_retry(attempts: int = 2) -> Inventory:
    """Probe without tripping over the daemon's own HID++ traffic."""
    inventory = discover_all()
    for _ in range(max(1, attempts) - 1):
        if inventory.devices:
            break
        time.sleep(0.35)
        inventory = discover_all()
    return inventory


def _print_json(payload: dict) -> None:
    sys.stdout.write(json.dumps(payload, separators=(",", ":"), ensure_ascii=False) + "\n")


def _fail(message: str, code: int = 1) -> int:
    sys.stderr.write(message.rstrip() + "\n")
    return code


def cmd_snapshot(_args) -> int:
    _print_json(build_snapshot())
    return 0


def cmd_status(_args) -> int:
    _print_json(read_state())
    return 0


def cmd_set(args) -> int:
    try:
        value = json.loads(args.value)
    except json.JSONDecodeError as exc:
        return _fail(f"value is not valid JSON: {exc}", 2)
    try:
        config = load_config()
        updated = set_config_value(config, args.path, value)
        save_config(updated)
    except ConfigError as exc:
        return _fail(str(exc))
    except OSError as exc:
        return _fail(f"could not save config: {exc}")
    _print_json(build_snapshot())
    return 0


def cmd_reset(_args) -> int:
    try:
        save_config(default_config())
    except (ConfigError, OSError) as exc:
        return _fail(f"could not reset config: {exc}")
    _print_json(build_snapshot())
    return 0


def cmd_install_skill(_args) -> int:
    source = SKILL_SOURCE
    if not (source / "SKILL.md").is_file():
        return _fail(f"packaged skill not found: {source}")
    target = Path.home() / ".agents" / "skills" / "logitech-mx-widget"
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.is_symlink():
            if target.resolve() == source.resolve():
                print(f"agent skill already installed: {target} -> {source}")
                return 0
            target.unlink()
        elif target.exists():
            return _fail(f"{target} already exists and is not a symlink; remove it first")
        os.symlink(source, target)
    except OSError as exc:
        return _fail(f"could not install agent skill at {target}: {exc}")
    print(f"installed agent skill: {target} -> {source}")
    return 0


def cmd_rescan(args) -> int:
    state = read_state()
    pid = state.get("pid") if state.get("daemon") else 0
    if not _pid_alive(pid):
        try:
            pid = int(pid_path().read_text().strip())
        except (OSError, ValueError):
            pid = 0
    if not _pid_alive(pid):
        return _fail("Logitech MX Widget daemon is not running")
    before = int(state.get("lastScanAt", 0) or 0)
    try:
        os.kill(pid, signal.SIGUSR1)
    except OSError as exc:
        return _fail(f"could not ask the daemon to scan: {exc}")
    if not args.wait:
        _print_json({"requested": True})
        return 0
    deadline = time.monotonic() + 8.0
    while time.monotonic() < deadline:
        current = read_state()
        if int(current.get("lastScanAt", 0) or 0) > before:
            _print_json({
                "requested": True,
                "done": True,
                "devices": len(current.get("devices", []) or []),
            })
            return 0
        time.sleep(0.1)
    _print_json({"requested": True, "done": False})
    return 0


def cmd_daemon(args) -> int:
    from logitechmx.daemon import Daemon, configure_logging

    configure_logging(args.verbose)
    return Daemon().run()


def cmd_install_udev(_args) -> int:
    if os.geteuid() != 0:
        return _fail("This command must run as root (the panel asks through pkexec).")
    try:
        content = RULE_SOURCE.read_text(encoding="utf-8")
    except OSError as exc:
        return _fail(f"Could not read the packaged udev rule: {exc}")
    if not content.startswith("# Logitech MX Widget:") or len(content) > 4096:
        return _fail("The packaged udev rule looks wrong; refusing to install it.")
    try:
        RULE_TARGET.write_text(content, encoding="utf-8")
        os.chmod(RULE_TARGET, 0o644)
        try:
            RULE_LEGACY.unlink(missing_ok=True)
        except OSError:
            pass
    except OSError as exc:
        return _fail(f"Could not write {RULE_TARGET}: {exc}")

    udevadm = shutil.which("udevadm", path="/usr/bin:/bin") or "/usr/bin/udevadm"
    for argv in (
        [udevadm, "control", "--reload-rules"],
        [udevadm, "trigger", "--subsystem-match=hidraw", "--action=change"],
        [udevadm, "settle", "--timeout=5"],
    ):
        try:
            subprocess.run(argv, check=False, timeout=10, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        except (OSError, subprocess.TimeoutExpired) as exc:
            sys.stderr.write(f"udev step failed: {exc}\n")
    print("Logitech MX Widget access rule installed for USB receivers and Bluetooth. If a device is still not found, unplug and replug its receiver or reconnect Bluetooth.")
    return 0


def _probe_keyboard(device: KeyboardDevice) -> dict:
    payload: dict = {
        "formFactor": device.identity.form_factor,
        "backlight": None,
        "fnLock": None,
        "keys": device.list_keys(),
    }
    try:
        payload["backlight"] = device.read_backlight_state()
    except Exception as exc:  # noqa: BLE001 - diagnostics should keep going
        payload["backlightError"] = str(exc)
    payload["fnLock"] = device.read_fn_state()
    controls = []
    if device.controls is not None:
        try:
            for info in device.controls.list_controls():
                if not info.is_divertable:
                    continue
                reporting = device.controls.get_reporting(info.control_id)
                controls.append(
                    {
                        "cid": f"0x{info.control_id:04X}",
                        "label": keyboard_domain.key_label(info.control_id),
                        "diverted": reporting.diverted,
                    }
                )
        except Exception as exc:  # noqa: BLE001
            payload["controlsError"] = str(exc)
    payload["controls"] = controls
    return payload


def _probe_mouse(device: MouseDevice) -> dict:
    controls = []
    if device.controls is not None:
        for info in device.controls.list_controls():
            reporting = device.controls.get_reporting(info.control_id)
            controls.append(
                {
                    "cid": f"0x{info.control_id:04X}",
                    "divertable": info.is_divertable,
                    "rawXy": bool(info.extra_flags & 0x01),
                    "diverted": reporting.diverted,
                    "rawXyActive": reporting.raw_xy,
                    "remappedTo": f"0x{reporting.remapped_to:04X}",
                }
            )
    return {
        "features": [f"0x{item.feature_id:04X}" for item in device.hidpp.feature_table()],
        "vertical": device.wheel.get_state().__dict__ if device.wheel is not None else None,
        "smartshift": device.smartshift.get_state().__dict__ if device.smartshift is not None else None,
        "thumbwheel": device.thumbwheel.get_state().__dict__ if device.thumbwheel is not None else None,
        "haptics": device.haptic is not None,
        "controls": controls,
    }


def cmd_probe(_args) -> int:
    inventory = _discover_with_retry()
    result = {
        "permissionDenied": inventory.permission_denied,
        "hidppNodes": inventory.hidpp_nodes,
        "error": inventory.error,
        "devices": [],
    }
    for discovered in inventory.devices:
        try:
            device = open_discovered(discovered)
        except OSError as exc:
            result["devices"].append(
                {
                    "id": discovered.key,
                    "kind": discovered.kind,
                    "name": discovered.identity.display_name,
                    "error": str(exc),
                }
            )
            continue
        try:
            entry = {
                "id": discovered.key,
                "kind": discovered.kind,
                "name": device.name,
                "connection": device.connection,
                "node": str(discovered.node),
                "deviceIndex": discovered.index,
            }
            battery = device.read_battery()
            if battery is not None:
                entry["battery"] = {"percentage": battery[0], "charging": battery[1]}
            if isinstance(device, KeyboardDevice):
                entry.update(_probe_keyboard(device))
            else:
                entry.update(_probe_mouse(device))
            result["devices"].append(entry)
        finally:
            device.close()
    _print_json(result)
    return 0 if result["devices"] else 1


def cmd_watch(args) -> int:
    inventory = _discover_with_retry()
    candidates = inventory.devices
    if args.keyboard:
        candidates = [item for item in candidates if item.kind == "keyboard"]
    else:
        candidates = [item for item in candidates if item.kind == "mouse"]
    if not candidates:
        return _fail("No matching Logitech device found")
    device = open_discovered(candidates[0])
    if args.keyboard:
        print(f"# watching {device.name} ({candidates[0].key})", flush=True)
    started = time.monotonic()
    try:
        from logitechmx.hidpp.notifications import NotificationListener

        listener = NotificationListener(device.hidpp)
        while args.seconds <= 0 or time.monotonic() - started < args.seconds:
            notification = listener.poll(timeout=0.25)
            if notification is None:
                continue
            event = listener.as_button_event(notification)
            if event is not None and (event.just_pressed or event.just_released):
                print(
                    json.dumps(
                        {
                            "pressed": [f"0x{cid:04X}" for cid in sorted(event.just_pressed)],
                            "released": [f"0x{cid:04X}" for cid in sorted(event.just_released)],
                        }
                    ),
                    flush=True,
                )
                continue
            if not args.keyboard:
                movement = listener.as_raw_movement(notification)
                if movement is not None:
                    print(json.dumps({"dx": movement.dx, "dy": movement.dy}), flush=True)
                    continue
                wheel = listener.as_thumbwheel_event(notification)
                if wheel is not None:
                    print(json.dumps({"thumbDelta": wheel.delta, "status": wheel.status.name}), flush=True)
    finally:
        device.close()
    return 0


def cmd_doctor(_args) -> int:
    ok = True
    prints = []

    def line(good: bool, text: str) -> None:
        nonlocal ok
        if not good:
            ok = False
        prints.append(("ok   " if good else "FAIL ") + text)

    rule_path = _installed_rule()
    line(rule_path is not None, f"udev rule: {rule_path or RULE_TARGET}" if rule_path else "udev rule is not installed (panel: Grant access)")
    try:
        load_config()
        line(True, f"config: {config_path()}")
    except ConfigError as exc:
        line(False, f"config: {exc}")
    state = read_state()
    line(bool(state.get("daemon")), "daemon is running" if state.get("daemon") else "daemon is not running")
    inventory = _discover_with_retry()
    if inventory.devices:
        for item in inventory.devices:
            line(True, f"{item.kind}: {item.identity.display_name} ({item.identity.connection}, {item.key})")
    else:
        why = "permission denied" if inventory.permission_denied else "asleep or not connected"
        line(False, f"devices: none found ({why})")
    for name in ("hyprctl", "omarchy-menu", "omarchy-shell"):
        line(shutil.which(name, path="/usr/bin:/usr/share/omarchy/bin") is not None, f"command: {name}")
    print("\n".join(prints))
    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="logitech-mx-widget", description="Logitech MX Widget for Omarchy")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("snapshot", help="print config, daemon state and catalog as JSON").set_defaults(func=cmd_snapshot)
    sub.add_parser("status", help="print daemon state as JSON").set_defaults(func=cmd_status)
    p = sub.add_parser("set", help="set one config value (value is JSON)")
    p.add_argument("path")
    p.add_argument("value")
    p.set_defaults(func=cmd_set)
    sub.add_parser("reset", help="restore the default configuration").set_defaults(func=cmd_reset)
    p = sub.add_parser("daemon", help="run the background HID++ daemon")
    p.add_argument("-v", "--verbose", action="store_true")
    p.set_defaults(func=cmd_daemon)
    sub.add_parser("install-udev", help="install the hidraw access rule (root)").set_defaults(func=cmd_install_udev)
    sub.add_parser("probe", help="describe connected mice and keyboards").set_defaults(func=cmd_probe)
    sub.add_parser("install-skill", help="link the AI agent skill into ~/.agents/skills").set_defaults(func=cmd_install_skill)
    p = sub.add_parser("rescan", help="ask the daemon to check for devices now")
    p.add_argument("--wait", action="store_true", help="wait until the scan finishes")
    p.set_defaults(func=cmd_rescan)
    p = sub.add_parser("watch", help="print button, key and movement notifications")
    p.add_argument("seconds", nargs="?", type=float, default=10.0)
    p.add_argument("--keyboard", action="store_true", help="watch a keyboard instead of a mouse")
    p.set_defaults(func=cmd_watch)
    sub.add_parser("doctor", help="check permissions, config, daemon and devices").set_defaults(func=cmd_doctor)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)
