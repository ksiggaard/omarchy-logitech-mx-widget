# SPDX-License-Identifier: GPL-3.0-or-later
"""Keyboard domain helpers: key catalogue, form factor, Backlight2 and Fn lock."""

from __future__ import annotations

from typing import Any

from mousemaster.hidpp.features.backlight import (
    MODE_AUTO,
    MODE_NONE,
    MODE_PERMANENT_MANUAL,
    MODE_TEMP_MANUAL,
    Backlight2,
    BacklightConfig,
    BacklightInfo,
)

#: Special/media keys we always show when the keyboard reports them.
#: CIDs follow Solaar's Logitech control table and OpenLogi's keyboard catalogue.
SPECIAL_KEYS: dict[int, str] = {
    0x00D4: "Search",
    0x00E0: "Mission Control / Task View",
    0x00E1: "Dashboard / Launchpad",
    0x00E2: "Backlight Down",
    0x00E3: "Backlight Up",
    0x00E4: "Previous Track",
    0x00E5: "Play / Pause",
    0x00E6: "Next Track",
    0x00E7: "Mute Audio",
    0x00E8: "Volume Down",
    0x00E9: "Volume Up",
    0x00EA: "Context Menu",
    0x0141: "Play / Pause",
    0x0103: "Dictation",
    0x0108: "Emoji",
    0x010A: "Screenshot",
    0x011C: "Microphone Mute",
    0x011D: "Do Not Disturb",
    0x000A: "Calculator",
    0x006F: "Lock",
    0x00BF: "Print Screen",
    0x00C7: "Brightness Down",
    0x00C8: "Brightness Up",
    0x0100: "App Switcher",
    0x0109: "Launchpad / App Switcher",
    0x0120: "Close Tab",
    0x011F: "Refresh",
    0x00F6: "F1",
    0x00EF: "F2",
    0x00F0: "F3",
    0x00F1: "F4",
    0x00F2: "F5",
    0x00F3: "F6",
    0x00F4: "F7",
    0x00F5: "F8",
}

#: Other divertable controls reported by keyboards. The panel hides these
#: behind "Show every remappable key" so the normal list stays readable.
STANDARD_KEYS: dict[int, str] = {
    0x010B: "Grave / Accent",
    0x010C: "Tab",
    0x010D: "Caps Lock",
    0x010E: "Left Shift",
    0x010F: "Left Control",
    0x0110: "Left Option / Start",
    0x0111: "Left Command / Alt",
    0x0112: "Right Command / Alt",
    0x0113: "Right Option / Start",
    0x0114: "Right Control",
    0x0115: "Right Shift",
    0x0116: "Insert",
    0x0117: "Delete",
    0x0118: "Home",
    0x0119: "End",
    0x011A: "Page Up",
    0x011B: "Page Down",
    0x011E: "Backslash",
    0x013C: "Right Option / Start",
    0x00DD: "Language Switch",
    0x00DE: "F Lock",
    0x00D1: "Easy-Switch 1",
    0x00D2: "Easy-Switch 2",
    0x00D3: "Easy-Switch 3",
    0x00CA: "Open Apps",
    0x00CB: "All Apps",
    0x00CC: "Switch App",
}

SPECIAL_ORDER = {cid: index for index, cid in enumerate(SPECIAL_KEYS)}


def canonical_cid(value: int | str) -> str:
    """Return a config/state key such as 0x010A."""
    if isinstance(value, bool):
        raise ValueError("invalid control id")
    if isinstance(value, int):
        number = value
    else:
        text = str(value).strip()
        number = int(text, 16) if text.lower().startswith("0x") else int(text, 10)
    if not 0 < number <= 0xFFFF:
        raise ValueError("control id out of range")
    return f"0x{number:04X}"


def parse_cid(value: int | str) -> int:
    return int(canonical_cid(value), 16)


def key_label(cid: int) -> str:
    return SPECIAL_KEYS.get(cid) or STANDARD_KEYS.get(cid) or f"Key 0x{cid:04X}"


def keyboard_form_factor(name: str) -> str:
    """Compact (MX Keys Mini, MX Mechanical Mini) vs full size."""
    lowered = str(name or "").casefold()
    return "compact" if ("mini" in lowered or "compact" in lowered) else "full"


def list_keyboard_keys(controls_feature, control_infos=None) -> list[dict[str, Any]]:
    """Divertable keys on this keyboard, special keys first."""
    if controls_feature is None:
        return []
    found: list[tuple[int, int, dict[str, Any]]] = []
    infos = controls_feature.list_controls() if control_infos is None else control_infos
    for info in infos:
        cid = info.control_id
        if not info.is_divertable or cid in (0x0000, 0x00C3, 0x00D7):
            continue
        if cid in SPECIAL_KEYS:
            found.append((0, SPECIAL_ORDER[cid], {
                "cid": canonical_cid(cid),
                "group": "special",
                "label": SPECIAL_KEYS[cid],
            }))
        else:
            found.append((1, cid, {
                "cid": canonical_cid(cid),
                "group": "standard",
                "label": STANDARD_KEYS.get(cid, f"Key 0x{cid:04X}"),
            }))
    found.sort(key=lambda item: (item[0], item[1]))
    return [item[2] for item in found]


# ------------------------------------------------------------------ backlight


def _backlight_live(cfg: BacklightConfig, info: BacklightInfo | None) -> dict[str, Any]:
    if cfg.mode == MODE_AUTO:
        mode = "auto"
    elif cfg.mode in (MODE_TEMP_MANUAL, MODE_PERMANENT_MANUAL):
        mode = "manual"
    else:
        mode = "auto" if cfg.auto_supported else "manual"
    max_level = max(0, info.levels - 1) if info is not None and info.levels > 0 else 0
    if cfg.mode == MODE_PERMANENT_MANUAL:
        level = cfg.level
    elif info is not None:
        level = info.current_level
    else:
        level = cfg.level
    level = max(0, min(level, max_level)) if max_level > 0 else 0
    return {
        "supported": True,
        "enabled": bool(cfg.enabled),
        "mode": mode,
        "rawMode": cfg.mode,
        "autoSupported": bool(cfg.auto_supported),
        "manualSupported": bool(cfg.manual_supported),
        "manualSelectable": bool(cfg.permanent_manual_supported),
        "batterySaveSupported": bool(cfg.battery_save_supported),
        "batterySave": bool(cfg.battery_save),
        "level": int(level),
        "storedLevel": int(cfg.level),
        "maxLevel": int(max_level),
        "status": info.status if info is not None else None,
        "levels": info.levels if info is not None else 0,
    }


def read_backlight_state(feature: Backlight2) -> dict[str, Any]:
    cfg = feature.get_config()
    info = feature.get_info()
    return _backlight_live(cfg, info)


def apply_backlight(feature: Backlight2, overrides: dict[str, Any]) -> tuple[bool, dict[str, Any]]:
    """Apply non-null overrides and return (changed, live state)."""
    cfg = feature.get_config()
    info = feature.get_info()
    live = _backlight_live(cfg, info)

    enabled_ov = overrides.get("enabled")
    mode_ov = overrides.get("mode")
    level_ov = overrides.get("level")
    save_ov = overrides.get("batterySave")
    if enabled_ov is None and mode_ov is None and level_ov is None and save_ov is None:
        return False, live

    max_level = live["maxLevel"]
    desired_enabled = cfg.enabled
    if enabled_ov is not None:
        desired_enabled = bool(enabled_ov)
    elif mode_ov is not None:
        desired_enabled = True

    desired_mode = cfg.mode
    if mode_ov == "auto" and cfg.auto_supported:
        desired_mode = MODE_AUTO
    elif mode_ov == "manual" and cfg.permanent_manual_supported:
        desired_mode = MODE_PERMANENT_MANUAL
    elif mode_ov == "manual" and cfg.temp_manual_supported:
        desired_mode = MODE_PERMANENT_MANUAL if cfg.permanent_manual_supported else cfg.mode

    if (
        mode_ov is None
        and level_ov is not None
        and desired_mode != MODE_PERMANENT_MANUAL
        and cfg.permanent_manual_supported
    ):
        # Adjusting the level alone implies a held manual level. An explicit
        # mode override (for example Automatic) wins over a stale level override.
        desired_mode = MODE_PERMANENT_MANUAL
    if desired_mode == MODE_PERMANENT_MANUAL and not cfg.permanent_manual_supported:
        desired_mode = MODE_AUTO if cfg.auto_supported else cfg.mode
    if desired_enabled and desired_mode == MODE_NONE:
        desired_mode = (
            MODE_AUTO if cfg.auto_supported
            else MODE_PERMANENT_MANUAL if cfg.permanent_manual_supported
            else MODE_NONE
        )

    stored_level = cfg.level
    if level_ov is not None:
        desired_level = max(0, min(int(level_ov), max_level)) if max_level > 0 else 0
    else:
        desired_level = stored_level
    if desired_mode == MODE_PERMANENT_MANUAL and max_level > 0 and desired_level == 0 and stored_level == 0:
        # Coming from automatic mode the stored manual level is often 0;
        # pick a visible middle level instead of leaving the keys dark.
        if mode_ov == "manual" or level_ov is not None:
            desired_level = max(1, max_level // 2)
    if max_level > 0:
        desired_level = max(0, min(desired_level, max_level))

    desired_save = cfg.battery_save if save_ov is None else bool(save_ov)

    mode_changed = desired_mode != cfg.mode and desired_mode in (MODE_AUTO, MODE_PERMANENT_MANUAL)
    level_changed = desired_mode == MODE_PERMANENT_MANUAL and desired_level != stored_level
    if (
        desired_enabled == cfg.enabled
        and not mode_changed
        and not level_changed
        and desired_save == cfg.battery_save
    ):
        return False, live

    write_level = desired_level if desired_mode == MODE_PERMANENT_MANUAL else cfg.level
    feature.set_config(
        cfg,
        enabled=desired_enabled,
        mode=desired_mode,
        level=write_level,
        battery_save=desired_save,
    )
    cfg = feature.get_config()
    info = feature.get_info()
    return True, _backlight_live(cfg, info)


# -------------------------------------------------------------------- Fn lock


def fn_state_dict(state) -> dict[str, Any]:
    return {
        "supported": bool(state.supported),
        "feature": state.feature,
        "fnLock": bool(state.fn_lock),
        "defaultFnLock": state.default_fn_lock,
    }


def apply_fn_lock(fn_feature, override: bool | None) -> tuple[bool, dict[str, Any] | None]:
    state = fn_feature.read()
    if not state.supported:
        return False, None
    if override is not None and bool(override) != state.fn_lock:
        state = fn_feature.set(bool(override))
        return True, fn_state_dict(state)
    return False, fn_state_dict(state)


# --------------------------------------------------------------- lock / mode


def lock_state_from_mask(mask: int) -> dict[str, Any]:
    value = int(mask) & 0xFF
    return {
        "supported": True,
        "numLock": bool(value & 0x01),
        "capsLock": bool(value & 0x02),
        "scrollLock": bool(value & 0x04),
    }


def lock_state_dict(state) -> dict[str, Any]:
    return {
        "supported": True,
        "numLock": bool(state.num_lock),
        "capsLock": bool(state.caps_lock),
        "scrollLock": bool(state.scroll_lock),
    }


def platform_state_dict(state) -> dict[str, Any]:
    return {
        "supported": True,
        "canSet": bool(state.can_set),
        "host": int(state.host),
        "platformIndex": state.platform_index,
        "mode": state.mode,
        "source": int(state.source),
        "autoPlatform": state.auto_platform_index,
        "options": [
            {"mode": option.mode, "index": int(option.platform_index)}
            for option in state.options
        ],
    }
