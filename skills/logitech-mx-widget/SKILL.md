---
name: logitech-mx-widget
description: >
  Configure and troubleshoot Logitech MX Widget on Omarchy without opening its
  panel. Use when the user asks to inspect, change, or debug Logitech MX mice
  or keyboards: MX Master 4, MX Master 3, MX Anywhere 3S, MX Keys / MX Keys
  Mini / MX Keys S, MX Mechanical / MX Mechanical Mini, Bolt receiver or
  Bluetooth detection, battery, scrolling, SmartShift, thumb wheel, Actions
  Ring, gesture button, mode shift, button mappings, gesture mappings, key
  bindings, Fn lock, keyboard OS mode, backlight, workspace shortcuts. Triggers:
  Logitech MX Widget, MX Master, MX Anywhere, MX Keys, MX Mechanical, Actions
  Ring, route thumb wheel, mouse button mapping, keyboard backlight, Fn lock,
  Logitech keyboard mapping.
---

# Logitech MX Widget

The plugin lives at `~/.config/omarchy/plugins/ksiggaard.logitech-mx-widget`.
Its helper is `bin/logitech-mx-widget` relative to the plugin, keeps the daemon
running through `Service.qml`, and reads/writes the same validated config as the
panel. **Configure devices through the CLI, never by editing JSON files
directly**; the daemon watches the config and applies changes automatically.

```bash
W="$HOME/.config/omarchy/plugins/ksiggaard.logitech-mx-widget/bin/logitech-mx-widget"
```

Read the current state before changing anything:

```bash
"$W" status                 # daemon state: devices, batteries, applied, permissions
"$W" snapshot               # {config, state, actions, controls, gestureKeys, paths, version}
"$W" doctor                 # udev rule, config, daemon, device and command checks
"$W" rescan --wait          # immediate full receiver/Bluetooth rescan
"$W" probe                  # ask hardware directly (short-lived, for diagnostics)
```

`snapshot` is the source of truth for valid action ids, control names, device
ids, keyboard key CIDs, current config values and whether each device is
`applied`. Read it back after every change and check `.state.devices[]`.

## Set a value

`set` takes a dot path and a JSON value; strings need JSON quotes. It validates
the whole config, saves it, and prints the updated snapshot. Invalid paths or
action ids are rejected without saving.

```bash
"$W" set vertical.invert true
"$W" set vertical.smooth true
"$W" set thumbwheel.mode '"actions"'        # needs JSON quotes: "actions" | "scroll"
"$W" set thumbwheel.left '{"id":"workspace_prev"}'
"$W" set thumbwheel.right '{"id":"workspace_next"}'
"$W" set gestures.sensitivity '"high"'      # low | medium | high
"$W" set gestures.holdMs 250                # 250..1500, step 50
"$W" set gestures.haptics true
"$W" set gestures.guide true
"$W" set swapGestureRing false
```

### Mouse buttons and gestures

Controls: `gesture`, `actions_ring`, `back`, `forward`, `middle`, `mode_shift`.
Only controls present on the connected model take effect; a mapping for an
absent control is skipped on that mouse. Use `state.devices[].controls` from
`snapshot` to see what the current mice actually report.

```bash
# One action on press
"$W" set buttons.actions_ring.mode '"single"'
"$W" set buttons.actions_ring.action '{"id":"menu_root"}'

# Gesture map: tap, hold, up, down, left, right
"$W" set buttons.gesture.mode '"gestures"'
"$W" set buttons.gesture.map.tap '{"id":"menu_apps"}'
"$W" set buttons.gesture.map.hold '{"id":"none"}'
"$W" set buttons.gesture.map.up '{"id":"layout_next"}'
"$W" set buttons.gesture.map.down '{"id":"minimize"}'
"$W" set buttons.gesture.map.left '{"id":"workspace_prev"}'
"$W" set buttons.gesture.map.right '{"id":"workspace_next"}'

# Native restores the button's printed/hardware behaviour
"$W" set buttons.mode_shift.mode '"native"'

# Keep "none" to swallow the button, or use a single action
"$W" set buttons.mode_shift.mode '"single"'
"$W" set buttons.mode_shift.action '{"id":"scroll_mode_toggle"}'
```

Gesture mapping semantics: the highlighted direction is exactly what fires on
release. Moving back to the centre runs `tap`. Haptic feedback and the visual
guide (`gestures.guide`) are optional. Workspace previous/next actions use
Omarchy's per-monitor blocks and stay inside the focused monitor's 1-10 slots.

### Keyboard

Keyboard settings are shared across connected keyboards; read `state.devices[]`
and `.keys[]` first. Use CIDs from `snapshot.state.devices[].keys[]`
(canonical `0x....`), never guessed ids. `null` leaves the hardware state alone.

```bash
"$W" set keyboard.fnLock true               # true = F1-F12 first; false = media first; null = leave
"$W" set keyboard.osMode '"mac"'            # "windows" | "mac" | null (follow keyboard)
"$W" set keyboard.backlight.enabled true    # false | null
"$W" set keyboard.backlight.mode '"manual"' # "auto" | "manual" | null
"$W" set keyboard.backlight.level 4         # valid range is reported as level/maxLevel
"$W" set keyboard.backlight.batterySave true
"$W" set keyboard.bindings.0x010A '{"id":"emoji"}'
"$W" set keyboard.bindings.0x010A null      # restore that key to native
```

Only keys the connected keyboard reports are used; bindings are stored by HID++
CID so they survive switching between MX Keys / MX Mechanical models.

## Actions

Use ids from `snapshot.actions`; common ids include `menu_root`, `menu_apps`,
`workspace_prev`, `workspace_next`, `workspace_last`, `window_prev`,
`window_next`, `window_move_prev`, `window_move_next`, `layout_next`,
`layout_prev`, `layout_dwindle`, `layout_floating`, `layout_scrolling`,
`fullscreen`, `float`, `minimize`, `close_window`, `terminal`, `browser`,
`files`, `screenshot`, `lock`, `volume_up`, `volume_down`, `volume_mute`,
`mic_mute`, `emoji`, `dictation`, `media_play_pause`, `media_next`,
`media_prev`, `scroll_mode_toggle`, and `custom`.

For a custom shell command (one line, max 256 chars, no control characters):

```bash
"$W" set buttons.back.mode '"single"'
"$W" set buttons.back.action '{"id":"custom","command":"omarchy-launch-browser"}'
```

Never invent an action id; an unknown id fails validation. Check the printed
snapshot after changing a mapping.

## Devices, permissions and rescanning

- `status` / `snapshot` list all connected mice and keyboards, connection
  (`receiver` or `direct` Bluetooth), battery, controls/keys and `applied`.
- If `.state.permission` is `denied` or the udev rule is missing, ask the user
  before running the only root operation:
  `pkexec "$W" install-udev` (it reloads udev and triggers hidraw).
- Missing or sleeping device: `"$W" rescan --wait`, then `status`; the scan uses
  a patient receiver timeout (~1.2 s per slot) for sleeping keyboards. Do not
  kill or restart the daemon.
- `"$W" reset` restores **all** defaults. Only run it when the user explicitly
  asks to reset the plugin.
- For diagnostics, `"$W" watch 5` and `"$W" watch 5 --keyboard` print live
  notifications; `"$W" doctor` checks rule/config/daemon/devices/commands.

## Panel / desktop commands (only if needed)

CLI configuration does **not** require opening the panel. If the user wants to
see or select a device visually:

```bash
omarchy-shell ksiggaard.logitech-mx-widget open
omarchy-shell ksiggaard.logitech-mx-widget device <device-id>
omarchy-shell ksiggaard.logitech-mx-widget select actions_ring
omarchy-shell ksiggaard.logitech-mx-widget close
```

Do not restart the shell for ordinary config changes; the daemon applies
validated config changes itself. If editing plugin source instead, run
`python3 -m unittest discover -s tests` and `omarchy plugin validate
~/.config/omarchy/plugins/ksiggaard.logitech-mx-widget`.
