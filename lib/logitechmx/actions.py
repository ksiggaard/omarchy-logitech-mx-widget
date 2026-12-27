# SPDX-License-Identifier: GPL-3.0-or-later
"""Runs Logitech MX Widget actions through Omarchy and Hyprland."""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
from pathlib import Path

logger = logging.getLogger(__name__)


def _omarchy_bin() -> Path:
    return Path(os.environ.get("OMARCHY_PATH") or "/usr/share/omarchy") / "bin"


def _resolve(name: str, *, omarchy: bool = True, fallbacks: tuple[str, ...] = ()) -> str | None:
    """Prefer a root-owned system path over anything earlier on PATH."""
    candidates: list[str] = []
    if omarchy:
        candidates.append(str(_omarchy_bin() / name))
    candidates.extend(fallbacks)
    for candidate in candidates:
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return shutil.which(name, path="/usr/local/bin:/usr/bin:/bin") if name else None


class ActionRunner:
    """Starts one detached process per action, never blocking the HID++ loop."""

    def __init__(self) -> None:
        self._hyprctl = _resolve("hyprctl", omarchy=False, fallbacks=("/usr/bin/hyprctl",))
        self._shell = _resolve("omarchy-shell", fallbacks=("/usr/bin/omarchy-shell",))
        self._omarchy = {name: _resolve(name) for name in (
            "omarchy-menu",
            "omarchy-hyprland-workspace-layout-toggle",
            "omarchy-hyprland-window-minimize",
            "omarchy-launch-terminal",
            "omarchy-launch-browser",
            "omarchy-launch-files",
            "omarchy-capture-screenshot",
            "omarchy-system-lock",
            "omarchy-audio-output-volume",
            "omarchy-audio-input-mute",
            "omarchy-menu-emoji",
            "omarchy-dictation",
        )}

    def _env(self) -> dict[str, str]:
        env = os.environ.copy()
        extra = str(_omarchy_bin())
        env["PATH"] = f"{extra}:/usr/local/bin:/usr/bin:/bin"
        return env

    def _om(self, name: str) -> list[str]:
        binary = self._omarchy.get(name) or _resolve(name) or name
        return [binary]

    def _hypr(self, expression: str) -> list[str] | None:
        if not self._hyprctl:
            logger.warning("hyprctl not found; cannot run %s", expression)
            return None
        return [self._hyprctl, "dispatch", expression]

    @staticmethod
    def _workspace_target_slot(workspace_id: int, block: int, step: int) -> int:
        """Adjacent slot inside a monitor's own 1-10 workspace block.

        A workspace outside the monitor's block (a guest that landed there,
        for example after moving between monitors) recovers to slot 1 so the
        selector cannot get stuck past the end of its row. At the ends of the
        block it holds, matching Omarchy's workspace bar.
        """
        base = block * 10
        if not (base < workspace_id <= base + 10):
            return 1
        slot = workspace_id - base
        return max(1, min(10, slot + step))

    def _workspace_context(self) -> tuple[int, int] | None:
        """Return (active workspace id, monitor block) for the focused output."""
        if not self._hyprctl:
            return None
        try:
            result = subprocess.run(
                [self._hyprctl, "activeworkspace", "-j"],
                capture_output=True,
                text=True,
                timeout=0.4,
            )
            if result.returncode != 0:
                return None
            data = json.loads(result.stdout)
            workspace_id = int(data.get("id", 0))
            monitor = str(data.get("monitor", ""))
        except (OSError, ValueError, subprocess.SubprocessError):
            return None
        state_home = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local/state")
        block: int | None = None
        try:
            lines = (Path(state_home) / "omarchy/monitors/workspaces").read_text().splitlines()
            for line in lines:
                fields = line.split("\t")
                if len(fields) >= 3 and fields[1] == monitor:
                    block = int(fields[0])
                    break
        except (OSError, ValueError):
            pass
        if block is None and workspace_id > 0:
            block = (workspace_id - 1) // 10
        if block is None:
            return None
        return workspace_id, block

    def _workspace_argv(self, action_id: str) -> list[str] | None:
        step = -1 if action_id in ("workspace_prev", "window_move_prev") else 1
        context = self._workspace_context()
        if context is None:
            # Last-resort fallback when Hyprland's state cannot be queried.
            if action_id.startswith("workspace_"):
                return self._hypr(f'hl.dsp.focus({{ workspace = "r{step:+d}" }})')
            return self._hypr(f'hl.dsp.window.move({{ workspace = "r{step:+d}", follow = true }})')
        workspace_id, block = context
        slot = self._workspace_target_slot(workspace_id, block, step)
        if action_id.startswith("workspace_"):
            return self._hypr(f"o.workspaces.focus({slot})")
        return self._hypr(f"o.workspaces.move_window({slot})")

    def command_for(self, action_id: str) -> list[str] | None:
        """Map a catalog id to the argv it runs. Custom commands are separate."""
        if action_id == "menu_root":
            return self._om("omarchy-menu") + ["toggle", "root"]
        if action_id == "menu_apps":
            return self._om("omarchy-menu") + ["toggle", "apps"]
        if action_id in ("workspace_prev", "workspace_next", "window_move_prev", "window_move_next"):
            return self._workspace_argv(action_id)
        if action_id == "workspace_last":
            return self._hypr('hl.dsp.focus({ workspace = "previous_per_monitor" })')
        if action_id == "window_prev":
            return self._hypr("hl.dsp.window.cycle_next({ next = false })")
        if action_id == "window_next":
            return self._hypr("hl.dsp.window.cycle_next()")
        if action_id == "layout_next":
            return self._om("omarchy-hyprland-workspace-layout-toggle")
        if action_id == "layout_prev":
            return self._om("omarchy-hyprland-workspace-layout-toggle") + ["back"]
        if action_id in ("layout_dwindle", "layout_floating", "layout_scrolling"):
            return self._om("omarchy-hyprland-workspace-layout-toggle") + [action_id.removeprefix("layout_")]
        if action_id == "fullscreen":
            return self._hypr('hl.dsp.window.fullscreen({ mode = "fullscreen" })')
        if action_id == "float":
            return self._hypr('hl.dsp.window.float({ action = "toggle" })')
        if action_id == "minimize":
            return self._om("omarchy-hyprland-window-minimize")
        if action_id == "close_window":
            return self._hypr("hl.dsp.window.close()")
        if action_id == "terminal":
            return self._om("omarchy-launch-terminal")
        if action_id == "browser":
            return self._om("omarchy-launch-browser")
        if action_id == "files":
            return self._om("omarchy-launch-files")
        if action_id == "screenshot":
            return self._om("omarchy-capture-screenshot")
        if action_id == "lock":
            return self._om("omarchy-system-lock")
        if action_id == "volume_up":
            return self._om("omarchy-audio-output-volume") + ["raise"]
        if action_id == "volume_down":
            return self._om("omarchy-audio-output-volume") + ["lower"]
        if action_id == "volume_mute":
            return self._om("omarchy-audio-output-volume") + ["mute-toggle"]
        if action_id == "mic_mute":
            return self._om("omarchy-audio-input-mute")
        if action_id == "emoji":
            return self._om("omarchy-menu-emoji")
        if action_id == "dictation":
            return self._om("omarchy-dictation") + ["toggle"]
        if action_id == "media_play_pause":
            return [self._shell or "omarchy-shell", "media", "playPause"]
        if action_id == "media_next":
            return [self._shell or "omarchy-shell", "media", "next"]
        if action_id == "media_prev":
            return [self._shell or "omarchy-shell", "media", "previous"]
        return None

    def launch(self, argv: list[str]) -> bool:
        try:
            subprocess.Popen(
                argv,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env=self._env(),
                close_fds=True,
                start_new_session=True,
            )
            return True
        except (OSError, ValueError) as exc:
            logger.warning("could not start %r: %s", argv[0], exc)
            return False

    def run(self, action: dict, *, device=None) -> bool:
        """Run an action. Returns False only when no process could be started."""
        action_id = action.get("id", "none")
        if action_id in ("none", ""):
            return True
        if action_id == "custom":
            command = action.get("command", "")
            if not command:
                return False
            return self.launch(["/bin/sh", "-c", command])
        if action_id == "scroll_mode_toggle":
            if device is None:
                logger.warning("scroll mode toggle needs a connected mouse")
                return False
            try:
                device.toggle_wheel_mode()
                return True
            except Exception as exc:  # noqa: BLE001 - a failed action must not kill the daemon
                logger.warning("could not toggle scroll mode: %s", exc)
                return False
        argv = self.command_for(action_id)
        if argv is None:
            logger.warning("unknown or unavailable action: %s", action_id)
            return False
        return self.launch(argv)
