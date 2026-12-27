# SPDX-License-Identifier: GPL-3.0-or-later
"""Configuration schema and persistence for Logitech MX Widget."""

from __future__ import annotations

import copy
import json
import os
import tempfile
from pathlib import Path
from typing import Any

CONFIG_VERSION = 2
MAX_CONFIG_BYTES = 64 * 1024
MAX_COMMAND_CHARS = 256

GESTURE_KEYS = ("tap", "hold", "up", "down", "left", "right")
BUTTON_MODES = ("native", "single", "gestures")
SENSITIVITIES = ("low", "medium", "high")
THUMBWHEEL_MODES = ("scroll", "actions")

#: How far (in sensor units) a held button must travel, and how many samples
#: it needs, before it counts as a drag. Medium is the value calibrated on an
#: MX Master 4: ordinary clicks displaced at most 98 units in one sample, real
#: drags displaced 723-1551 units in 29-72 samples.
# Sensor units before a press becomes a drag. A click can jolt the sensor by
# up to ~100 units in one sample (sometimes several samples while the button
# is pressed); a real drag covers 700-1500 units over many samples. Keeping
# medium well above a click jolt stops taps turning into accidental gestures.
SENSITIVITY_DRAG_UNITS = {"low": 480, "medium": 330, "high": 210}
DRAG_SAMPLES = 2
HOLD_MS_RANGE = (250, 1500)

#: Physical controls exposed by the MX Master 4 through HID++ 2.0 (0x1B04).
#: Left and right click are deliberately absent: Logitech does not expose them
#: as programmable, and diverting them would leave the mouse unusable if the
#: daemon stopped.
CONTROLS: list[dict[str, Any]] = [
    {"key": "gesture", "cid": 0x00C3, "task": 0x009C},
    {"key": "actions_ring", "cid": 0x01A0, "task": 0x0109},
    {"key": "back", "cid": 0x0053, "task": 0x003C},
    {"key": "forward", "cid": 0x0056, "task": 0x003E},
    {"key": "middle", "cid": 0x0052, "task": 0x003A},
    {"key": "mode_shift", "cid": 0x00C4, "task": 0x009D},
]
CONTROL_BY_KEY = {item["key"]: item for item in CONTROLS}
CONTROL_BY_CID = {item["cid"]: item for item in CONTROLS}

#: Actions the plugin can execute itself or through Omarchy/Hyprland. The
#: label is the English fallback shown by the CLI; the panel reads its own
#: translated strings keyed by id.
ACTION_CATALOG: list[dict[str, str]] = [
    {"id": "none", "category": "general", "label": "Nothing"},
    {"id": "custom", "category": "general", "label": "Custom command"},
    {"id": "menu_root", "category": "omarchy", "label": "Omarchy menu"},
    {"id": "menu_apps", "category": "omarchy", "label": "App launcher"},
    {"id": "workspace_prev", "category": "workspace", "label": "Previous workspace"},
    {"id": "workspace_next", "category": "workspace", "label": "Next workspace"},
    {"id": "workspace_last", "category": "workspace", "label": "Last workspace"},
    {"id": "window_prev", "category": "apps", "label": "Previous app"},
    {"id": "window_next", "category": "apps", "label": "Next app"},
    {"id": "window_move_prev", "category": "window", "label": "Move window to previous workspace"},
    {"id": "window_move_next", "category": "window", "label": "Move window to next workspace"},
    {"id": "layout_next", "category": "layout", "label": "Cycle screen layout"},
    {"id": "layout_prev", "category": "layout", "label": "Cycle screen layout back"},
    {"id": "layout_dwindle", "category": "layout", "label": "Tiling layout"},
    {"id": "layout_floating", "category": "layout", "label": "Floating layout"},
    {"id": "layout_scrolling", "category": "layout", "label": "Scrolling layout"},
    {"id": "fullscreen", "category": "window", "label": "Toggle fullscreen"},
    {"id": "float", "category": "window", "label": "Toggle floating window"},
    {"id": "minimize", "category": "window", "label": "Minimize app to dock"},
    {"id": "close_window", "category": "window", "label": "Close app"},
    {"id": "terminal", "category": "launch", "label": "Open terminal"},
    {"id": "browser", "category": "launch", "label": "Open browser"},
    {"id": "files", "category": "launch", "label": "Open file manager"},
    {"id": "screenshot", "category": "system", "label": "Take a screenshot"},
    {"id": "lock", "category": "system", "label": "Lock screen"},
    {"id": "volume_up", "category": "media", "label": "Volume up"},
    {"id": "volume_down", "category": "media", "label": "Volume down"},
    {"id": "volume_mute", "category": "media", "label": "Mute audio"},
    {"id": "mic_mute", "category": "media", "label": "Mute microphone"},
    {"id": "emoji", "category": "launch", "label": "Open emoji picker"},
    {"id": "dictation", "category": "launch", "label": "Toggle dictation"},
    {"id": "media_play_pause", "category": "media", "label": "Play / pause"},
    {"id": "media_next", "category": "media", "label": "Next track"},
    {"id": "media_prev", "category": "media", "label": "Previous track"},
    {"id": "scroll_mode_toggle", "category": "mouse", "label": "Toggle ratchet / free-spin"},
]
ACTION_IDS = frozenset(item["id"] for item in ACTION_CATALOG)


class ConfigError(ValueError):
    """A configuration value or command does not fit the schema."""


def _action(action_id: str) -> dict[str, Any]:
    return {"id": action_id}


def default_config() -> dict[str, Any]:
    return {
        "version": CONFIG_VERSION,
        "swapGestureRing": False,
        "vertical": {"invert": False, "smooth": False},
        "thumbwheel": {
            "mode": "scroll",
            "invert": False,
            "left": _action("workspace_prev"),
            "right": _action("workspace_next"),
        },
        "gestures": {"sensitivity": "medium", "holdMs": 500, "haptics": True, "guide": True},
        "keyboard": {
            "fnLock": None,
            "osMode": None,
            "backlight": {
                "enabled": None,
                "mode": None,
                "level": None,
                "batterySave": None,
            },
            "bindings": {},
        },
        "buttons": {
            "gesture": {
                "mode": "gestures",
                "map": {
                    "tap": _action("menu_apps"),
                    "hold": _action("none"),
                    "up": _action("layout_next"),
                    "down": _action("minimize"),
                    "left": _action("workspace_prev"),
                    "right": _action("workspace_next"),
                },
            },
            "actions_ring": {"mode": "single", "action": _action("menu_root")},
            "back": {"mode": "native"},
            "forward": {"mode": "native"},
            "middle": {"mode": "native"},
            "mode_shift": {"mode": "single", "action": _action("scroll_mode_toggle")},
        },
    }


def config_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "logitech-mx-widget"


def config_path() -> Path:
    return config_dir() / "config.json"


def state_dir() -> Path:
    base = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state"
    return Path(base) / "logitech-mx-widget"


def state_path() -> Path:
    return state_dir() / "state.json"


def gesture_path() -> Path:
    return state_dir() / "gesture.json"


def log_path() -> Path:
    return state_dir() / "daemon.log"


def pid_path() -> Path:
    return state_dir() / "daemon.pid"


def _bool(value: Any, where: str) -> bool:
    if isinstance(value, bool):
        return value
    raise ConfigError(f"{where} must be true or false")


def _int(value: Any, where: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"{where} must be a whole number")
    if not low <= value <= high:
        raise ConfigError(f"{where} must be between {low} and {high}")
    return value


def _choice(value: Any, choices: tuple[str, ...], where: str) -> str:
    if isinstance(value, str) and value in choices:
        return value
    raise ConfigError(f"{where} must be one of: {', '.join(choices)}")


def _optional_bool(value: Any, where: str) -> bool | None:
    if value is None:
        return None
    return _bool(value, where)


def _optional_choice(value: Any, choices: tuple[str, ...], where: str) -> str | None:
    if value is None:
        return None
    return _choice(value, choices, where)


def _optional_int(value: Any, where: str, low: int, high: int) -> int | None:
    if value is None:
        return None
    return _int(value, where, low, high)


def normalize_action(value: Any, where: str = "action") -> dict[str, Any]:
    """Validate one action reference and return its canonical object form."""
    if isinstance(value, str):
        value = {"id": value}
    if not isinstance(value, dict):
        raise ConfigError(f"{where} must be an action object")
    action_id = value.get("id")
    if not isinstance(action_id, str) or action_id not in ACTION_IDS:
        raise ConfigError(f"{where}: unknown action {action_id!r}")
    if action_id == "custom":
        command = value.get("command")
        if not isinstance(command, str):
            raise ConfigError(f"{where}: a custom command needs text")
        command = command.strip()
        if not command:
            raise ConfigError(f"{where}: a custom command needs text")
        if len(command) > MAX_COMMAND_CHARS:
            raise ConfigError(f"{where}: command is longer than {MAX_COMMAND_CHARS} characters")
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in command):
            raise ConfigError(f"{where}: command must be one line of text")
        return {"id": "custom", "command": command}
    return {"id": action_id}


def _normalize_mapping(raw: Any, where: str, key: str) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ConfigError(f"{where} must be an object")
    mode = _choice(raw.get("mode"), BUTTON_MODES, f"{where}.mode")
    if mode == "native":
        return {"mode": "native"}
    if mode == "single":
        action = normalize_action(raw.get("action", {"id": "none"}), f"{where}.action")
        return {"mode": "single", "action": action}

    raw_map = raw.get("map", {})
    if not isinstance(raw_map, dict):
        raise ConfigError(f"{where}.map must be an object")
    unknown = set(raw_map) - set(GESTURE_KEYS)
    if unknown:
        raise ConfigError(f"{where}.map: unknown gesture(s): {', '.join(sorted(unknown))}")
    mapping = {
        gesture: normalize_action(raw_map.get(gesture, {"id": "none"}), f"{where}.map.{gesture}")
        for gesture in GESTURE_KEYS
    }
    return {"mode": "gestures", "map": mapping}


def _canonical_cid(value: Any) -> str:
    if isinstance(value, bool):
        raise ConfigError("invalid key id")
    if isinstance(value, int):
        number = value
    elif isinstance(value, str):
        text = value.strip()
        try:
            number = int(text, 16) if text.lower().startswith("0x") else int(text, 10)
        except ValueError as exc:
            raise ConfigError(f"invalid key id {value!r}") from exc
    else:
        raise ConfigError("invalid key id")
    if not 0 < number <= 0xFFFF:
        raise ConfigError("key id out of range")
    return f"0x{number:04X}"


def normalize_config(raw: Any) -> dict[str, Any]:
    """Return a complete, canonical config built from *raw* over the defaults."""
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ConfigError("config must be a JSON object")
    defaults = default_config()
    result = copy.deepcopy(defaults)

    vertical = raw.get("vertical", {})
    if not isinstance(vertical, dict):
        raise ConfigError("vertical must be an object")
    result["swapGestureRing"] = _bool(
        raw.get("swapGestureRing", False), "swapGestureRing"
    )
    result["vertical"]["invert"] = _bool(vertical.get("invert", False), "vertical.invert")
    result["vertical"]["smooth"] = _bool(vertical.get("smooth", False), "vertical.smooth")

    thumb = raw.get("thumbwheel", {})
    if not isinstance(thumb, dict):
        raise ConfigError("thumbwheel must be an object")
    result["thumbwheel"]["mode"] = _choice(
        thumb.get("mode", "scroll"), THUMBWHEEL_MODES, "thumbwheel.mode"
    )
    result["thumbwheel"]["invert"] = _bool(thumb.get("invert", False), "thumbwheel.invert")
    result["thumbwheel"]["left"] = normalize_action(
        thumb.get("left", defaults["thumbwheel"]["left"]), "thumbwheel.left"
    )
    result["thumbwheel"]["right"] = normalize_action(
        thumb.get("right", defaults["thumbwheel"]["right"]), "thumbwheel.right"
    )

    gestures = raw.get("gestures", {})
    if not isinstance(gestures, dict):
        raise ConfigError("gestures must be an object")
    result["gestures"]["sensitivity"] = _choice(
        gestures.get("sensitivity", "medium"), SENSITIVITIES, "gestures.sensitivity"
    )
    result["gestures"]["holdMs"] = _int(
        gestures.get("holdMs", 500), "gestures.holdMs", *HOLD_MS_RANGE
    )
    result["gestures"]["haptics"] = _bool(gestures.get("haptics", True), "gestures.haptics")
    result["gestures"]["guide"] = _bool(gestures.get("guide", True), "gestures.guide")

    keyboard = raw.get("keyboard", {})
    if not isinstance(keyboard, dict):
        raise ConfigError("keyboard must be an object")
    unknown_keyboard = set(keyboard) - {"fnLock", "osMode", "backlight", "bindings"}
    if unknown_keyboard:
        raise ConfigError(f"keyboard: unknown setting(s): {', '.join(sorted(unknown_keyboard))}")
    result["keyboard"]["fnLock"] = _optional_bool(keyboard.get("fnLock"), "keyboard.fnLock")
    result["keyboard"]["osMode"] = _optional_choice(
        keyboard.get("osMode"), ("windows", "mac"), "keyboard.osMode"
    )
    backlight = keyboard.get("backlight", {})
    if not isinstance(backlight, dict):
        raise ConfigError("keyboard.backlight must be an object")
    unknown_backlight = set(backlight) - {"enabled", "mode", "level", "batterySave"}
    if unknown_backlight:
        raise ConfigError(
            f"keyboard.backlight: unknown setting(s): {', '.join(sorted(unknown_backlight))}"
        )
    result["keyboard"]["backlight"] = {
        "enabled": _optional_bool(backlight.get("enabled"), "keyboard.backlight.enabled"),
        "mode": _optional_choice(backlight.get("mode"), ("auto", "manual"), "keyboard.backlight.mode"),
        "level": _optional_int(backlight.get("level"), "keyboard.backlight.level", 0, 15),
        "batterySave": _optional_bool(
            backlight.get("batterySave"), "keyboard.backlight.batterySave"
        ),
    }
    raw_bindings = keyboard.get("bindings", {})
    if not isinstance(raw_bindings, dict):
        raise ConfigError("keyboard.bindings must be an object")
    if len(raw_bindings) > 128:
        raise ConfigError("keyboard.bindings has too many entries")
    bindings: dict[str, Any] = {}
    for raw_cid, raw_action in raw_bindings.items():
        cid = _canonical_cid(raw_cid)
        bindings[cid] = normalize_action(raw_action, f"keyboard.bindings.{cid}")
    result["keyboard"]["bindings"] = dict(sorted(bindings.items()))

    buttons = raw.get("buttons", {})
    if not isinstance(buttons, dict):
        raise ConfigError("buttons must be an object")
    unknown = set(buttons) - set(CONTROL_BY_KEY)
    if unknown:
        raise ConfigError(f"buttons: unknown control(s): {', '.join(sorted(unknown))}")
    for key in CONTROL_BY_KEY:
        if key in buttons:
            result["buttons"][key] = _normalize_mapping(
                buttons[key], f"buttons.{key}", key
            )
    return result


def set_config_value(config: dict[str, Any], path: str, value: Any) -> dict[str, Any]:
    """Apply one UI/CLI change to a copy of *config* and validate the result."""
    if not isinstance(path, str) or not path or len(path) > 80:
        raise ConfigError("invalid setting path")
    updated = copy.deepcopy(config)
    parts = path.split(".")

    if path == "swapGestureRing":
        wanted = _bool(value, path)
        if wanted != bool(updated.get("swapGestureRing", False)):
            # This toggle exchanges the two physical controls' behaviour. The
            # flag records which way round they are, so setting it twice does
            # not swap them a second time.
            updated["swapGestureRing"] = wanted
            updated["buttons"]["gesture"], updated["buttons"]["actions_ring"] = (
                updated["buttons"]["actions_ring"],
                updated["buttons"]["gesture"],
            )
    elif path == "keyboard.fnLock":
        updated["keyboard"]["fnLock"] = _optional_bool(value, path)
    elif path == "keyboard.osMode":
        updated["keyboard"]["osMode"] = _optional_choice(value, ("windows", "mac"), path)
    elif path in (
        "keyboard.backlight.enabled",
        "keyboard.backlight.mode",
        "keyboard.backlight.level",
        "keyboard.backlight.batterySave",
    ):
        field = parts[2]
        if field == "enabled" or field == "batterySave":
            updated["keyboard"]["backlight"][field] = _optional_bool(value, path)
        elif field == "mode":
            updated["keyboard"]["backlight"][field] = _optional_choice(value, ("auto", "manual"), path)
        else:
            updated["keyboard"]["backlight"][field] = _optional_int(value, path, 0, 15)
    elif len(parts) == 3 and parts[0] == "keyboard" and parts[1] == "bindings":
        cid = _canonical_cid(parts[2])
        if value is None:
            updated["keyboard"]["bindings"].pop(cid, None)
        else:
            if len(updated["keyboard"]["bindings"]) >= 128 and cid not in updated["keyboard"]["bindings"]:
                raise ConfigError("keyboard.bindings has too many entries")
            updated["keyboard"]["bindings"][cid] = normalize_action(value, path)
    elif path == "keyboard.bindings":
        if not isinstance(value, dict):
            raise ConfigError("keyboard.bindings must be an object")
        updated["keyboard"]["bindings"] = value
    elif path == "vertical.invert":
        updated["vertical"]["invert"] = _bool(value, path)
    elif path == "vertical.smooth":
        updated["vertical"]["smooth"] = _bool(value, path)
    elif path == "thumbwheel.mode":
        updated["thumbwheel"]["mode"] = _choice(value, THUMBWHEEL_MODES, path)
    elif path == "thumbwheel.invert":
        updated["thumbwheel"]["invert"] = _bool(value, path)
    elif path in ("thumbwheel.left", "thumbwheel.right"):
        updated["thumbwheel"][parts[1]] = normalize_action(value, path)
    elif path == "gestures.sensitivity":
        updated["gestures"]["sensitivity"] = _choice(value, SENSITIVITIES, path)
    elif path == "gestures.holdMs":
        updated["gestures"]["holdMs"] = _int(value, path, *HOLD_MS_RANGE)
    elif path == "gestures.haptics":
        updated["gestures"]["haptics"] = _bool(value, path)
    elif path == "gestures.guide":
        updated["gestures"]["guide"] = _bool(value, path)
    elif len(parts) >= 2 and parts[0] == "buttons" and parts[1] in CONTROL_BY_KEY:
        key = parts[1]
        current = updated["buttons"][key]
        if len(parts) == 2:
            updated["buttons"][key] = _normalize_mapping(value, path, key)
        elif len(parts) == 3 and parts[2] == "mode":
            mode = _choice(value, BUTTON_MODES, path)
            if mode == "native":
                updated["buttons"][key] = {"mode": "native"}
            elif mode == "single":
                action = current.get("action") or current.get("map", {}).get("tap") or {"id": "none"}
                updated["buttons"][key] = {"mode": "single", "action": action}
            else:
                raw_map = current.get("map")
                if raw_map is None:
                    raw_map = {gesture: {"id": "none"} for gesture in GESTURE_KEYS}
                    raw_map["tap"] = current.get("action", {"id": "none"})
                updated["buttons"][key] = {
                    "mode": "gestures",
                    "map": {g: normalize_action(raw_map.get(g, {"id": "none"}), f"{path}.{g}") for g in GESTURE_KEYS},
                }
        elif len(parts) == 3 and parts[2] == "action":
            if current.get("mode") != "single":
                raise ConfigError(f"{path}: the control is not in single-action mode")
            current["action"] = normalize_action(value, path)
        elif len(parts) == 4 and parts[2] == "map" and parts[3] in GESTURE_KEYS:
            if current.get("mode") != "gestures":
                raise ConfigError(f"{path}: the control is not in gestures mode")
            current["map"][parts[3]] = normalize_action(value, path)
        else:
            raise ConfigError(f"unknown setting: {path}")
    else:
        raise ConfigError(f"unknown setting: {path}")

    return normalize_config(updated)


def load_config(path: Path | None = None) -> dict[str, Any]:
    """Read config from disk. Missing file means defaults; invalid raises."""
    target = path or config_path()
    try:
        raw_bytes = target.read_bytes()
    except FileNotFoundError:
        return default_config()
    except OSError as exc:
        raise ConfigError(f"could not read {target}: {exc}") from exc
    if len(raw_bytes) > MAX_CONFIG_BYTES:
        raise ConfigError("config file is too large")
    try:
        raw = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ConfigError(f"config is not valid JSON: {exc}") from exc
    return normalize_config(raw)


def save_config(config: dict[str, Any], path: Path | None = None) -> dict[str, Any]:
    """Validate and atomically replace the config file with mode 0600."""
    target = path or config_path()
    canonical = normalize_config(config)
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    data = json.dumps(canonical, indent=2, sort_keys=False).encode("utf-8") + b"\n"
    fd, tmp_name = tempfile.mkstemp(prefix=".config.", suffix=".json", dir=str(target.parent))
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, target)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return canonical


def gesture_thresholds(config: dict[str, Any], recognizer_cls):
    """Build GestureThresholds from the [gestures] section."""
    section = config["gestures"]
    return recognizer_cls(
        drag_units=SENSITIVITY_DRAG_UNITS[section["sensitivity"]],
        drag_samples=DRAG_SAMPLES,
        hold_ms=section["holdMs"],
        double_tap_ms=400,
    )


def action_label(action: dict[str, Any]) -> str:
    action_id = action.get("id", "none")
    if action_id == "custom":
        return f"custom: {action.get('command', '')}"
    for item in ACTION_CATALOG:
        if item["id"] == action_id:
            return item["label"]
    return action_id
