# SPDX-License-Identifier: GPL-3.0-or-later
"""The Logitech MX Widget daemon: discovers Logitech devices and runs their sessions."""

from __future__ import annotations

import copy
import fcntl
import json
import logging
import os
import select
import signal
import tempfile
import threading
import time
from pathlib import Path

from logitechmx.actions import ActionRunner
from logitechmx.config import (
    ConfigError,
    default_config,
    gesture_path,
    load_config,
    log_path,
    pid_path,
    state_path,
)
from logitechmx.device import (
    SESSION_SOFTWARE_IDS,
    Inventory,
    discover_all,
)
from logitechmx.sessions import KeyboardSession, MouseSession, Recoverable

logger = logging.getLogger(__name__)

SCAN_INTERVAL_S = 4.0
IDLE_RESCAN_S = 1.0
RECEIVER_RESCAN_S = 30.0
STATE_VERSION = 2


def _write_json(path: Path, payload: dict, *, fsync: bool = True, compact: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if compact:
        data = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8") + b"\n"
    else:
        data = json.dumps(payload, indent=2, sort_keys=True).encode("utf-8") + b"\n"
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            if fsync:
                handle.flush()
                os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


class Daemon:
    """Owns the HID++ sessions for every connected mouse and keyboard."""

    def __init__(
        self,
        *,
        runner: ActionRunner | None = None,
        state_file: Path | None = None,
        config_file: Path | None = None,
        discovery=discover_all,
    ) -> None:
        self.runner = runner or ActionRunner()
        self.state_file = state_file or state_path()
        self.config_file = config_file
        self._discover = discovery
        self.config = default_config()
        self.config_error = ""
        self._config_mtime: int | None = None
        self._running = True
        self._reload_requested = False
        self._lock_fd: int | None = None
        self.sessions: dict[str, object] = {}
        self._used_ids: set[int] = set()
        self._inventory_permission = "unknown"
        self._inventory_error = ""
        self._inventory_nodes = 0
        self._scan_lock = threading.Lock()
        self._scan_outcome: tuple[Inventory | None, str] | None = None
        self._scan_thread: threading.Thread | None = None
        self._scan_in_flight = False
        self._full_scan_in_flight = False
        self._last_input = time.monotonic()
        self._gesture_live_payload: dict | None = None
        self._rescan_requested = False
        self._patient_scan_requested = False
        self._last_scan_at = 0
        self.state: dict = {
            "version": STATE_VERSION,
            "daemon": True,
            "pid": os.getpid(),
            "updatedAt": 0,
            "lastScanAt": 0,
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

    # ------------------------------------------------------------------- state

    def _build_state(self) -> dict:
        devices = [session.state_entry() for session in self.sessions.values()]
        devices.sort(key=lambda d: (0 if d["kind"] == "mouse" else 1, str(d.get("name", "")).casefold()))
        mouse = next((d for d in devices if d["kind"] == "mouse"), None)
        first = mouse or (devices[0] if devices else None)
        active_gesture = next(
            (
                d.get("gesture")
                for d in devices
                if d["kind"] == "mouse" and d.get("gesture", {}).get("active")
            ),
            None,
        )
        if self.sessions:
            permission = "ok"
            error = ""
        else:
            permission = self._inventory_permission
            error = self._inventory_error
        return {
            "version": STATE_VERSION,
            "daemon": True,
            "pid": os.getpid(),
            "updatedAt": 0,
            "lastScanAt": self._last_scan_at,
            "permission": permission,
            "error": error,
            "configError": self.config_error,
            "devices": devices,
            "connected": bool(devices),
            "device": first["name"] if first else "",
            "connection": first["connection"] if first else "",
            "battery": first["battery"] if first else None,
            "charging": bool(first["charging"]) if first else False,
            "applied": bool(devices) and all(bool(d.get("applied")) for d in devices),
            "gesture": dict(
                active_gesture
                or (mouse.get("gesture", {}) if mouse else {})
                or {"active": False, "last": "", "at": 0}
            ),
            "activity": dict(first.get("activity", {})) if first else {"control": "", "trigger": "", "action": "", "at": 0},
        }

    def publish_state(self) -> None:
        candidate = self._build_state()
        old = {k: v for k, v in self.state.items() if k != "updatedAt"}
        new = {k: v for k, v in candidate.items() if k != "updatedAt"}
        if old == new:
            return
        candidate["updatedAt"] = int(time.time() * 1000)
        self.state = candidate
        try:
            _write_json(self.state_file, candidate)
        except OSError as exc:
            logger.warning("could not write state file: %s", exc)

    def _write_state_force(self) -> None:
        self.state["updatedAt"] = int(time.time() * 1000)
        try:
            _write_json(self.state_file, self.state)
        except OSError as exc:
            logger.warning("could not write state file: %s", exc)

    def publish_gesture_live(self) -> None:
        """Write the small live guide snapshot without fsync.

        The overlay polls this file for the indicator position, so movement
        stays smooth without rewriting the full state file for every report.
        """
        payload: dict = {"active": False, "x": 0.0, "y": 0.0}
        for session in self.sessions.values():
            if session.kind != "mouse":
                continue
            gesture = getattr(session, "gesture", {}) or {}
            if not gesture.get("active"):
                continue
            if not gesture.get("guide", True):
                break
            x, y = getattr(session, "gesture_offset", (0.0, 0.0))
            payload = {
                "active": True,
                "at": int(time.time() * 1000),
                "control": str(gesture.get("control", "")),
                "direction": str(gesture.get("direction", "tap") or "tap"),
                "guide": True,
                "last": str(gesture.get("last", "")),
                "map": gesture.get("map", {}),
                "x": round(max(-4.0, min(4.0, float(x))), 3),
                "y": round(max(-4.0, min(4.0, float(y))), 3),
            }
            break
        if payload == self._gesture_live_payload:
            return
        self._gesture_live_payload = payload
        try:
            _write_json(gesture_path(), payload, fsync=False, compact=True)
        except OSError as exc:
            logger.warning("could not write gesture guide state: %s", exc)

    # ------------------------------------------------------------------ config

    def _config_mtime_now(self) -> int | None:
        target = self.config_file
        if target is None:
            from logitechmx.config import config_path

            target = config_path()
        try:
            return target.stat().st_mtime_ns
        except OSError:
            return None

    def _read_config(self, *, force: bool = False) -> bool:
        mtime = self._config_mtime_now()
        if not force and mtime is not None and mtime == self._config_mtime:
            return False
        if not force and mtime is None and self._config_mtime is None:
            return False
        try:
            config = load_config(self.config_file)
            error = ""
        except ConfigError as exc:
            config = default_config()
            error = str(exc)
            logger.error("config error, using defaults: %s", error)
        changed = config != self.config or error != self.config_error
        self.config = config
        self.config_error = error
        self._config_mtime = mtime
        if changed:
            logger.info("configuration loaded")
        return changed

    # --------------------------------------------------------------- lifecycle

    def _acquire_lock(self) -> bool:
        lock_file = pid_path()
        lock_file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd = os.open(lock_file, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(fd)
            return False
        os.ftruncate(fd, 0)
        os.write(fd, f"{os.getpid()}\n".encode("ascii"))
        self._lock_fd = fd
        return True

    def _release_lock(self) -> None:
        if self._lock_fd is not None:
            try:
                os.close(self._lock_fd)
            except OSError:
                pass
            self._lock_fd = None

    def request_stop(self, *_args) -> None:
        self._running = False

    def request_reload(self, *_args) -> None:
        self._reload_requested = True

    def request_rescan(self, *_args) -> None:
        self._rescan_requested = True

    # --------------------------------------------------------------- inventory

    def _allocate_software_id(self) -> int | None:
        for software_id in SESSION_SOFTWARE_IDS:
            if software_id not in self._used_ids:
                self._used_ids.add(software_id)
                return software_id
        return None

    def _release_software_id(self, software_id: int) -> None:
        self._used_ids.discard(software_id)

    def _scan(self) -> None:
        """Synchronous discovery, used by tests and direct callers."""
        inventory = self._discover_inventory(include_receivers=True)
        if inventory is not None:
            self._apply_inventory(inventory)

    def _discover_inventory(
        self, *, include_receivers: bool = True, patient: bool = False
    ) -> Inventory | None:
        # Endpoints already owned by a live session are not probed again, so
        # a rescan only looks for newly connected devices.
        try:
            return self._discover(
                skip_keys=set(self.sessions.keys()),
                include_receivers=include_receivers,
                patient=patient,
            )
        except Exception as exc:  # noqa: BLE001 - a scan must never kill the daemon
            logger.warning("device scan failed: %s", exc)
            return None

    def _start_scan(self, *, include_receivers: bool = True, patient: bool = False) -> None:
        """Discover devices off the HID++ event loop.

        Probing an empty receiver slot waits for the HID++ timeout, so doing
        this on the main loop made periodic rescans block button reports for
        seconds. The worker only discovers; sessions are opened on the main
        thread in _apply_inventory.
        """
        if self._scan_thread is not None and self._scan_thread.is_alive():
            return
        skipped = set(self.sessions.keys())
        with self._scan_lock:
            self._scan_outcome = None

        def worker() -> None:
            try:
                inventory = self._discover(
                    skip_keys=skipped,
                    include_receivers=include_receivers,
                    patient=patient,
                )
            except Exception as exc:  # noqa: BLE001 - a scan must never kill the daemon
                logger.warning("device scan failed: %s", exc)
                inventory = None
            error = "" if inventory is not None else "discovery failed"
            with self._scan_lock:
                self._scan_outcome = (inventory, error)

        self._scan_thread = threading.Thread(
            target=worker, name="logitech-mx-widget-scan", daemon=True
        )
        self._scan_thread.start()

    def _poll_scan(self) -> bool:
        with self._scan_lock:
            outcome = self._scan_outcome
            if outcome is None:
                return False
            self._scan_outcome = None
        inventory, error = outcome
        if error:
            logger.warning("device scan failed: %s", error)
        elif inventory is not None:
            self._apply_inventory(inventory)
        self._last_scan_at = int(time.time() * 1000)
        self._scan_thread = None
        return True

    def _apply_inventory(self, inventory: Inventory) -> None:
        self._inventory_nodes = inventory.hidpp_nodes
        if inventory.permission_denied:
            self._inventory_permission = "denied"
            self._inventory_error = inventory.error or "permission denied opening the Logitech HID interface"
        elif inventory.hidpp_nodes == 0:
            self._inventory_permission = "missing"
            self._inventory_error = inventory.error or "no Logitech HID++ device found"
        else:
            self._inventory_permission = "ok"
            self._inventory_error = ""

        for discovered in inventory.devices:
            if discovered.key in self.sessions:
                continue
            software_id = self._allocate_software_id()
            if software_id is None:
                logger.warning("no free HID++ software id; not opening %s", discovered.key)
                break
            session = None
            try:
                cls = KeyboardSession if discovered.kind == "keyboard" else MouseSession
                session = cls(self, discovered, software_id)
                session.apply_config(reset_recognizer=True)
            except Recoverable as exc:
                logger.warning(
                    "could not set up %s (%s): %s", discovered.identity.display_name, discovered.key, exc
                )
                if session is not None:
                    session.close()
                self._release_software_id(software_id)
                continue
            self.sessions[discovered.key] = session
            logger.info(
                "connected to %s (%s, %s) on %s",
                discovered.identity.display_name,
                discovered.kind,
                discovered.identity.connection,
                discovered.node,
            )

        if self.sessions:
            self._inventory_permission = "ok"
            self._inventory_error = ""

    def _apply_config_change(self, previous_config: dict) -> None:
        if self.config_error:
            logger.error("config error, using defaults: %s", self.config_error)
            keyboard_changed = True
            mouse_changed = True
            only_guide = False
        else:
            config = self.config
            keyboard_changed = previous_config.get("keyboard") != config.get("keyboard")
            mouse_keys = ("swapGestureRing", "vertical", "thumbwheel", "gestures", "buttons")
            mouse_changed = any(previous_config.get(k) != config.get(k) for k in mouse_keys)
            old_gestures = previous_config.get("gestures", {}) or {}
            new_gestures = config.get("gestures", {}) or {}
            only_guide = (
                mouse_changed
                and not keyboard_changed
                and old_gestures.get("guide") != new_gestures.get("guide")
                and {k: v for k, v in old_gestures.items() if k != "guide"}
                == {k: v for k, v in new_gestures.items() if k != "guide"}
                and all(
                    previous_config.get(k) == config.get(k)
                    for k in ("swapGestureRing", "vertical", "thumbwheel", "buttons")
                )
            )

        if only_guide:
            # Showing/hiding the guide is UI-only: update the published state
            # immediately instead of reconfiguring hardware.
            guide = bool(self.config["gestures"].get("guide", True))
            for session in self.sessions.values():
                if session.kind == "mouse":
                    session.gesture["guide"] = guide
            self.publish_gesture_live()
            self.publish_state()
            return

        for key, session in list(self.sessions.items()):
            if session.kind == "keyboard" and not keyboard_changed:
                continue
            if session.kind == "mouse" and not mouse_changed:
                continue
            try:
                session.apply_config(reset_recognizer=(session.kind == "mouse"))
            except Recoverable as exc:
                logger.warning("could not apply the new configuration yet (%s): %s", key, exc)
        self.publish_state()

    def _remove_session(self, key: str, reason: str) -> None:
        session = self.sessions.pop(key, None)
        if session is None:
            return
        logger.warning("%s connection lost (%s): %s", session.kind, session.identity.display_name, reason)
        try:
            session.close()
        except Exception as exc:  # noqa: BLE001 - best effort cleanup
            logger.warning("error closing %s: %s", key, exc)
        self._release_software_id(session.software_id)
        self.publish_state()

    # ------------------------------------------------------------------- loop

    def run(self) -> int:
        if not self._acquire_lock():
            logger.info("another Logitech MX Widget daemon is already running")
            return 3

        signal.signal(signal.SIGINT, self.request_stop)
        signal.signal(signal.SIGTERM, self.request_stop)
        signal.signal(signal.SIGHUP, self.request_reload)
        signal.signal(signal.SIGUSR1, self.request_rescan)
        signal.signal(signal.SIGCHLD, signal.SIG_IGN)

        self._read_config(force=True)
        self.state = self._build_state()
        self._write_state_force()
        self.publish_gesture_live()
        logger.info("daemon started")

        next_scan = 0.0
        next_receiver_scan = 0.0
        try:
            while self._running:
                previous_config = self.config
                changed = False
                if self._reload_requested:
                    self._reload_requested = False
                    changed = self._read_config(force=True) or changed
                if self._read_config():
                    changed = True

                if self._rescan_requested:
                    self._rescan_requested = False
                    self._patient_scan_requested = True
                    next_scan = 0.0
                    next_receiver_scan = 0.0

                if self._poll_scan():
                    self._scan_in_flight = False
                    completed = time.monotonic()
                    if self._full_scan_in_flight:
                        next_receiver_scan = completed + RECEIVER_RESCAN_S
                        self._full_scan_in_flight = False
                    if self._patient_scan_requested:
                        next_scan = 0.0
                    else:
                        next_scan = completed + (SCAN_INTERVAL_S if self.sessions else IDLE_RESCAN_S)
                    self.publish_state()
                now = time.monotonic()
                want_patient = self._patient_scan_requested or not self.sessions
                if (
                    not self._scan_in_flight
                    and now >= next_scan
                    and (want_patient or now - self._last_input >= 0.6)
                ):
                    full_scan = want_patient or now >= next_receiver_scan
                    self._start_scan(include_receivers=full_scan, patient=want_patient)
                    self._patient_scan_requested = False
                    self._scan_in_flight = True
                    self._full_scan_in_flight = full_scan

                if changed:
                    self._apply_config_change(previous_config)

                if not self.sessions:
                    self.publish_gesture_live()
                    self.publish_state()
                    time.sleep(0.2 if self._scan_in_flight else 0.35)
                    continue

                wait = 0.2
                for session in self.sessions.values():
                    deadline = session.next_deadline()
                    if deadline is not None:
                        wait = min(wait, max(0.0, deadline))
                if self._scan_in_flight:
                    wait = min(wait, 0.2)
                watched = {session.fileno: session for session in self.sessions.values()}
                try:
                    ready, _, _ = select.select(list(watched), [], [], wait)
                except InterruptedError:
                    continue
                except (OSError, ValueError) as exc:
                    # Drop whichever descriptor went bad; the next scan reopens it.
                    for key, session in list(self.sessions.items()):
                        try:
                            select.select([session.fileno], [], [], 0)
                        except (OSError, ValueError):
                            self._remove_session(key, str(exc))
                    continue

                if not self._running:
                    break

                now = time.monotonic()
                for key, session in list(self.sessions.items()):
                    try:
                        session.tick(now)
                    except Recoverable as exc:
                        self._remove_session(key, str(exc))

                if ready:
                    self._last_input = time.monotonic()
                for fd in ready:
                    session = watched.get(fd)
                    if session is None or self.sessions.get(session.key) is not session:
                        continue
                    try:
                        session.handle_events()
                    except Recoverable as exc:
                        self._remove_session(session.key, str(exc))

                # Publish gesture press/release/direction/indicator before any
                # optional health work so the overlay reacts on this same turn.
                self.publish_gesture_live()
                self.publish_state()

                now = time.monotonic()
                gesture_busy = any(
                    getattr(session, "recognizer", None) is not None
                    and session.recognizer.active
                    for session in self.sessions.values()
                )
                # Keep periodic device verification out of active input: do
                # one session per idle turn, and stop before starting if a
                # button report has already arrived.
                if (
                    not gesture_busy
                    and not self._scan_in_flight
                    and now - self._last_input >= 0.35
                ):
                    for key, session in list(self.sessions.items()):
                        if self.sessions.get(key) is not session or now < session.next_health:
                            continue
                        try:
                            if any(select.select([fd], [], [], 0)[0] for fd in watched):
                                break
                        except (OSError, ValueError):
                            pass
                        session.next_health = time.monotonic() + 8.0
                        try:
                            session.health_check()
                        except Recoverable:
                            time.sleep(0.2)
                            try:
                                session.health_check()
                            except Recoverable as exc:
                                self._remove_session(key, str(exc))
                        self.publish_state()
                        break
        finally:
            if self._scan_thread is not None and self._scan_thread.is_alive():
                self._scan_thread.join(timeout=1.5)
            for session in list(self.sessions.values()):
                try:
                    session.close()
                except Exception as exc:  # noqa: BLE001
                    logger.warning("error closing session: %s", exc)
            self.sessions.clear()
            self.state = self._build_state()
            self.state["daemon"] = False
            self.state["connected"] = False
            self.state["applied"] = False
            self._write_state_force()
            self._release_lock()
            logger.info("daemon stopped")
        return 0


def configure_logging(verbose: bool = False) -> None:
    """Log to a small rotating file under the user's state directory."""
    target = log_path()
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        if target.exists() and target.stat().st_size > 256 * 1024:
            backup = target.with_name(target.name + ".1")
            os.replace(target, backup)
    except OSError:
        pass
    logging.basicConfig(
        filename=str(target),
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        force=True,
    )


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(prog="logitech-mx-widget daemon")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)
    configure_logging(args.verbose)
    return Daemon().run()
