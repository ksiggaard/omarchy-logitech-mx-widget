# Logitech MX Widget

An Omarchy bar plugin and background helper for **Logitech MX mice** (MX
Master 4, MX Master 3, MX Anywhere 3S and other HID++ models) and **Logitech MX
Keys-family keyboards**. It talks HID++ 2.0 directly over `/dev/hidraw`, works
through Logi Bolt/Unifying receivers and Bluetooth, and turns mice, keyboards
and their keys into Omarchy/Hyprland controls. No Logi Options+, Solaar or
logiops is required.

![Logitech MX Widget panel](preview.png)

## Supported devices

**Mouse — MX Master 4**

Logitech lists eight buttons: left click, right click, middle click, back,
forward, the gesture button below the thumb wheel, the mode shift button
behind the wheel, and the **Haptic Sense Panel** which is also the Actions Ring
button. Six of those are programmable and exposed by HID++ feature `0x1B04`:

| Control | HID++ CID | Default in Logitech MX Widget |
| --- | --- | --- |
| Gesture button | `0x00C3` | Gestures: tap app launcher, up cycle layout, down minimize, left/right workspaces, hold nothing |
| Actions Ring button (Haptic Sense Panel) | `0x01A0` | One action: Omarchy menu |
| Back | `0x0053` | Native (browser back) |
| Forward | `0x0056` | Native (browser forward) |
| Middle click | `0x0052` | Native (wheel press) |
| Mode shift | `0x00C4` | One action: toggle ratchet / free-spin |
| Thumb wheel | HID++ `0x2150` | Horizontal scroll, not inverted |
| MagSpeed wheel | HID++ `0x2121` / `0x2111` | Invert off, smooth off, SmartShift untouched |

Left and right click are deliberately not offered: Logitech does not expose
them as programmable and redirecting them could leave the mouse unusable.
`0x00D7` is a virtual control in the HID++ table, not a physical button, and is
left alone. Every programmable control can be **Native**, **One action**, or
**Gestures** (tap, hold and four drag directions). A gesture map only commits
holds/drags for directions that have an action: a control with only **Tap**
mapped behaves like a normal button even if it is held or the mouse moves a
little, so using a mode-shift button as a tap-only Omarchy menu shortcut is
reliable. While a gesture control is held, a click-through guide draws a wheel
around the pointer with five zones — centre (tap/hold) and up, down, left and
right — showing each zone's mapped action. A small indicator circle inside the
wheel follows the mouse's raw gesture movement. When it enters a direction
zone that zone lights up and releasing runs its action; moving back to the
centre clears the side zone, so the highlighted zone at release is always
exactly the action that runs, never both side and Tap. The indicator can
change direction freely while the button stays held. The wheel is compact and
low-contrast so it stays out of the way. It appears as soon as the gesture
button is pressed and disappears as soon as it is released. The guide
can be turned off with **Show gesture guide** in the gesture settings. The
switch **Swap gesture and Actions Ring buttons** exchanges the two controls'
mappings and swaps them back when turned off.

**Multiple mice — including Bluetooth**

Every connected mouse is detected and kept in its own HID++ session at the
same time: for example an MX Master 4 on a Bolt receiver, an MX Master 3 over
Bluetooth and an MX Anywhere 3S over Bluetooth. Bluetooth BLE Logitech mice
appear on Linux as `uhid` devices with HID id `0005:0000:0000`; discovery
reads their vendor report descriptor (`0xFF43` / HID++ report `0x11`) and
probes them at the direct HID++ index `0xFF`. The panel shows one device pill
per mouse with its battery and charging state, and the controls list adapts to
the selected model — for example the MX Anywhere 3S shows only Back, Forward,
Middle click and Mode shift, while the MX Master 3 adds the Gesture button.
Older models are handled too: MX Master 3 uses the classic SmartShift
`0x2110` feature (with the older Battery Status `0x1000`), and MX Anywhere 3S
uses SmartShift Enhanced `0x2111`; toggle ratchet / free-spin works on both.

Mouse scroll, thumb-wheel and button mappings are shared across connected
mice; mappings for a control a given model lacks (such as the Actions Ring
button on MX Master 3 or the Gesture button on MX Anywhere 3S) are skipped for
that mouse and shown only on models that have the control. The "Swap gesture
and Actions Ring buttons" switch appears only when both controls exist, and
the thumb-wheel section says so on a mouse without one (MX Anywhere 3S).

**Keyboards — MX Keys (full size), MX Keys S, MX Keys Mini, MX Mechanical, MX
Mechanical Mini and similar MX keyboard models**

Logitech MX Widget identifies any keyboard that reports Logitech HID++ features and
exposes only the controls that keyboard actually supports. Both full-size and
compact layouts work from the same panel: a keyboard's form factor is shown as
**Full size** or **Compact**, and its key list is built from the divertable
controls its firmware reports.

| Feature | HID++ | What Logitech MX Widget does |
| --- | --- | --- |
| Backlight | `0x1982` (Backlight2) | On/off, Automatic (ambient light) or Manual mode, an always-visible 8-step brightness slider, save-battery-at-low-charge. Dragging brightness while Automatic is active switches straight to Manual. v3 keyboards are explicitly put in the static lighting effect so the held level is visible. Works with v1 (MX Keys original) and v3 (MX Keys S / Mini / MX Mechanical). |
| Fn lock | `0x40A3`, `0x40A2`, `0x40A0` | One switch: F1–F12 first (inversion off) vs media/shortcut keys first. Multi-host writes address the current Easy-Switch host, including the MX Keys S firmware workaround. |
| Key mappings | `0x1B04` | Divert individual special and standard keys and run any Logitech MX Widget action. |
| Battery | `0x1004` or `0x1000` | Percentage and charging state, with the older Battery Status feature as a fallback for the original MX Keys. |
| Lock keys | `0x4220` | Live indicator chips for Caps Lock, Scroll Lock, Num Lock (full-size) and Fn Lock. Unsolicited lock-state reports update the chips immediately; a health read every 8 seconds catches anything missed. |
| Host OS mode | `0x4531` (MultiPlatform) | Shows whether the keyboard is in **Windows / Linux** or **Mac** mode, including the descriptor mapping and current platform index. When the keyboard allows software selection (MX Keys S, MX Keys Mini, MX Mechanical), the panel can switch mode or leave it on **Follow keyboard** for the keyboard's own OS-switch shortcut. |

Keyboard defaults are deliberately conservative: Fn lock, backlight overrides
and key bindings all start as **unmanaged** or **Native**, so installing the
plugin does not change how the keyboard behaves until you choose something in
the panel. Once you set an override it is stored in the config and re-applied
whenever the keyboard reconnects.

The key list always shows the keyboard's special keys (search, backlight,
media, mute, dictation, emoji, screenshot, microphone mute, calculator, lock,
etc. — whichever the firmware reports). **Show every remappable key** adds
standard keys such as Home/End, PgUp/PgDn, Insert/Delete, Tab and modifiers
when the keyboard exposes them. Bindings are stored by HID++ control ID, so a
mapping for a key shared by full-size and compact models follows that key; a
mapping for a key absent on the connected model is simply ignored until that
keyboard is connected.

**Bluetooth and receivers**

Discovery scans every Logitech HID++ `hidraw` node. Receiver nodes are probed
slot by slot; direct (Bluetooth or wired) nodes are probed at HID++ device
index `0xFF`. All found mice and keyboards are opened in separate sessions, so
a mouse on a Bolt receiver and a keyboard on Bluetooth (or any other
combination) can run at the same time. The daemon rescans for newly connected
devices without disturbing sessions it already owns.

## Scrolling

- **Vertical:** invert direction (natural scrolling) and smooth high-resolution
  scrolling. Both are written to HID++ feature `0x2121` and restored whenever
  the mouse reconnects.
- **Horizontal thumb wheel:** leave it as horizontal scrolling (with an invert
  switch) or switch it to **Run actions**. In actions mode the wheel is
  diverted (`0x2150`), units are grouped into detents using the mouse's own
  reported resolution (120 diverted units / 20 native = 6 per detent), and
  each detent runs the action for turning left or right.

## Actions available for buttons, keys and the thumb wheel

Omarchy actions:

- Omarchy menu, App launcher
- Previous / next / last workspace
- Previous / next app (window cycle)
- Move app to previous / next workspace
- Cycle screen layout, cycle back, or set Tiling / Floating / Scrolling
- Toggle fullscreen, toggle floating, minimize to dock, close app
- Open terminal, browser, file manager, take a screenshot, lock screen
- Volume up / down / mute, microphone mute, play-pause / next / previous track
- Open emoji picker, toggle dictation
- Toggle ratchet / free-spin (works through the mouse's `0x2111` feature)
- Nothing (swallow the button/key)
- **Custom command…** — one-line command up to 256 characters, run through
  `/bin/sh -c` with the session environment and Omarchy's bin directory on
  `PATH`.
- Keyboard-only: **Native behaviour** restores the key's printed function.

Workspace and window actions use Omarchy's per-monitor workspace helpers
(`o.workspaces.focus(slot)` / `o.workspaces.move_window(slot)`), moving only
inside the focused monitor's own 1-10 block and holding at its ends. If a
guest workspace from another block happens to be active, the next/previous
action recovers to slot 1 of the monitor's block instead of getting stuck
outside the workspace row. App switching uses `cycle_next()`.
Layout actions use `omarchy-hyprland-workspace-layout-toggle`, which shows
Omarchy's own notification. Volume uses `omarchy-audio-output-volume` so the
OSD appears. Media and lock use Omarchy's shell commands; emoji uses
`omarchy-menu-emoji`; dictation uses `omarchy-dictation toggle` when a backend
is installed.

## Enabling and permissions

The plugin is enabled on the bar as `ksiggaard.logitech-mx-widget` and ships a headless
`Service.qml` that keeps `bin/logitech-mx-widget daemon` alive while the shell runs.
The daemon exits cleanly when the shell stops and restores every diverted
mouse control and keyboard key.

HID++ access needs one udev rule. The first time the panel opens without
access it shows **Grant access…**; pressing it runs:

```bash
pkexec ~/.config/omarchy/plugins/ksiggaard.logitech-mx-widget/bin/logitech-mx-widget install-udev
```

and installs `/etc/udev/rules.d/70-logitech-mx-widget.rules`:

```udev
ACTION=="remove", GOTO="logitech_mx_widget_end"
SUBSYSTEM!="hidraw", GOTO="logitech_mx_widget_end"
ATTRS{idVendor}=="046d", GOTO="logitech_mx_widget_apply"
ATTRS{id/bustype}=="0005", GOTO="logitech_mx_widget_apply"
KERNELS=="0005:046D:*", GOTO="logitech_mx_widget_apply"
GOTO="logitech_mx_widget_end"
LABEL="logitech_mx_widget_apply"
TAG+="uaccess"
LABEL="logitech_mx_widget_end"
```

This grants the active local session access to Logitech HID interfaces over
USB receivers and Bluetooth; no other device or command gets root. Bluetooth
BLE devices are exposed through `uhid` with a synthetic `0005:0000:0000` HID
id, so the rule also matches the Bluetooth HID bus. `udevadm` is reloaded and
triggered immediately. If a device is still not found, unplug and replug its
receiver or reconnect the Bluetooth device. To remove it:

```bash
sudo rm /etc/udev/rules.d/70-logitech-mx-widget.rules
sudo udevadm control --reload-rules
```

## Using the panel

Click the mouse glyph on the bar. Right-click refreshes its state.

The panel is a near-fullscreen dashboard: it grows up to 1960 px wide and
takes at least 760 px of height when the monitor has room, capped only by the
bar and screen margins. Device pills under the hero switch between connected
mice and keyboards; a placeholder pill keeps each page reachable while a
device is off or disconnected. **Check again** beside the device pills asks
the daemon for an immediate full receiver/Bluetooth rescan, with a more
patient timeout so a connected but sleeping keyboard can wake and answer.

- **Mouse page:** on wide screens, **Scrolling** and **Horizontal thumb wheel**
  share the first row and **Buttons** and the button editor share the second.
  On narrow screens the sections stack in one scrolling column.
- **Keyboard page:** on wide screens, keyboard settings, the key list, and the
  selected key's action sit side by side. On narrow screens they stack. At the
  top of the settings column, status chips show **Caps Lock**, **Scroll Lock**,
  **Num Lock** (full-size keyboards) and **Fn Lock** as On/Off; active chips
  are highlighted. The **Keyboard mode** section shows what the keyboard
  currently reports (`Mac` or `Windows / Linux`) and lets you pick that mode,
  `Mac`, or `Follow keyboard`.
- **Keyboard brightness:** the brightness slider stays visible whenever the
  backlight is on and the keyboard reports levels. In Automatic mode it shows
  the stored/manual level; dragging it queues Manual mode plus the chosen
  level so the keyboard visibly changes brightness instead of staying under
  the ambient-light sensor. The slider shows 1-based levels (for example
  `8 / 8` at maximum).
- **Workspace shortcuts:** every action picker (mouse button, gesture direction,
  thumb-wheel action and keyboard key) has one-click **← Previous workspace**
  and **Next workspace →** buttons, so mapping a key or gesture to workspace
  navigation does not require opening the searchable action list. In a
  gesture map, the **Map ←/→ to workspaces** button sets left drag to Previous
  workspace and right drag to Next workspace in one click while leaving the
  other directions untouched.
- **Gesture guide:** holding a gesture button shows a radial wheel around the
  pointer with the centre (tap/hold), up, down, left and right zones, each
  labelled with its mapped action. A small indicator circle moves inside the
  wheel with the mouse; entering a side zone highlights it, and releasing runs
  that zone's action. Move back to the centre for Tap. Toggle **Show gesture
  guide** under Gesture feel to hide it.
- Every change is saved immediately to `~/.config/logitech-mx-widget/config.json`;
  the daemon notices the file change and re-applies it.
- Up/down keys or `j`/`k` scroll the panel, Tab switches panels, Esc closes it.
- The reset button at the bottom restores every default after confirmation.
  For keyboards, null overrides mean "leave the keyboard's current state
  alone", so resetting the config does not force a hardware change.

State lives in `~/.local/state/logitech-mx-widget/state.json` (watched by the bar)
and the daemon log is `~/.local/state/logitech-mx-widget/daemon.log` (rotated at
256 KiB).

## Configuration

`~/.config/logitech-mx-widget/config.json` is validated by the helper. Defaults:

```json
{
  "version": 2,
  "swapGestureRing": false,
  "vertical": { "invert": false, "smooth": false },
  "thumbwheel": {
    "mode": "scroll",
    "invert": false,
    "left": { "id": "workspace_prev" },
    "right": { "id": "workspace_next" }
  },
  "gestures": { "sensitivity": "medium", "holdMs": 500, "haptics": true, "guide": true },
  "keyboard": {
    "fnLock": null,
    "osMode": null,
    "backlight": {
      "enabled": null,
      "mode": null,
      "level": null,
      "batterySave": null
    },
    "bindings": {}
  },
  "buttons": {
    "gesture": {
      "mode": "gestures",
      "map": {
        "tap": { "id": "menu_apps" },
        "hold": { "id": "none" },
        "up": { "id": "layout_next" },
        "down": { "id": "minimize" },
        "left": { "id": "workspace_prev" },
        "right": { "id": "workspace_next" }
      }
    },
    "actions_ring": { "mode": "single", "action": { "id": "menu_root" } },
    "back": { "mode": "native" },
    "forward": { "mode": "native" },
    "middle": { "mode": "native" },
    "mode_shift": { "mode": "single", "action": { "id": "scroll_mode_toggle" } }
  }
}
```

A custom action looks like:

```json
{ "id": "custom", "command": "omarchy-launch-browser" }
```

Keyboard examples:

```json
"fnLock": true,
"osMode": "windows",
"backlight": { "enabled": true, "mode": "manual", "level": 4, "batterySave": true },
"bindings": {
  "0x010A": "screenshot",
  "0x0108": "emoji",
  "0x011C": "mic_mute"
}
```

Setting any of those fields to `null` (or removing a binding) returns that
part to unmanaged/native behaviour.

## CLI and diagnostics

```bash
bin/logitech-mx-widget snapshot          # config + daemon state + action catalog (JSON)
bin/logitech-mx-widget status            # daemon state (JSON)
bin/logitech-mx-widget probe             # every connected mouse/keyboard, features, live state
bin/logitech-mx-widget rescan --wait     # ask the daemon to rescan receivers/Bluetooth now
bin/logitech-mx-widget install-skill     # link the AI agent skill into ~/.agents/skills
bin/logitech-mx-widget doctor            # rule, config, daemon, devices and command checks
bin/logitech-mx-widget watch 10          # live mouse button/movement/thumb-wheel events
bin/logitech-mx-widget watch 10 --keyboard
bin/logitech-mx-widget set vertical.invert true
bin/logitech-mx-widget set thumbwheel.mode '"actions"'
bin/logitech-mx-widget set swapGestureRing true
bin/logitech-mx-widget set keyboard.fnLock true
bin/logitech-mx-widget set keyboard.osMode '"windows"'   # or "mac", or null to follow the keyboard
bin/logitech-mx-widget set keyboard.backlight.mode '"manual"'
bin/logitech-mx-widget set keyboard.backlight.level 4
bin/logitech-mx-widget set keyboard.bindings.0x010A '{"id":"emoji"}'
bin/logitech-mx-widget set keyboard.bindings.0x010A null
bin/logitech-mx-widget reset
bin/logitech-mx-widget daemon -v
```

## AI agents

The plugin ships an Omarchy agent skill at
`skills/logitech-mx-widget/SKILL.md` so coding agents can inspect and configure
devices through the validated CLI without opening the panel or editing JSON by
hand. Install the skill into the user's agent skill directory:

```bash
bin/logitech-mx-widget install-skill
# links ~/.agents/skills/logitech-mx-widget ->
#        ~/.config/omarchy/plugins/ksiggaard.logitech-mx-widget/skills/logitech-mx-widget
```

The skill documents `status`, `snapshot`, `set`, `rescan --wait`, `doctor`,
action ids, control/key mappings, keyboard settings and safety rules. Agents
should use `bin/logitech-mx-widget set <path> <json-value>` and read back the
snapshot rather than editing config files directly; the daemon applies validated
changes immediately.

From the panel or IPC:

```bash
omarchy-shell ksiggaard.logitech-mx-widget toggle
omarchy-shell ksiggaard.logitech-mx-widget open
omarchy-shell ksiggaard.logitech-mx-widget device hidraw5:1   # select a device pill
omarchy-shell ksiggaard.logitech-mx-widget select actions_ring
omarchy-shell ksiggaard.logitech-mx-widget scroll 5
```

Run the Python tests (standard library only):

```bash
python3 -m unittest discover -s tests -v
omarchy plugin validate ~/.config/omarchy/plugins/ksiggaard.logitech-mx-widget
```

## Design notes

- `lib/logitechmx/hidpp/` is the HID++ 2.0 transport and feature wrappers
  (GPL-3.0-or-later, adapted from logi-tune-linux; see `NOTICE.md`), extended
  with Backlight2, Fn inversion and Battery Status for keyboards.
- `sessions.py` runs one independent session per device, each with its own
  hidraw descriptor and HID++ software ID. Discovery probes use separate IDs,
  so scans and CLI diagnostics cannot mistake the daemon's replies for their
  own or vice versa.
- The daemon is a single `select()` loop over all session descriptors and
  gesture deadlines. Button reports are handled and their gesture state is
  published before any optional health work, so the overlay tracks press,
  drag and release immediately. Battery and charging state are read every 10
  seconds, lock state every 8 seconds, and overrides are re-applied after a
  device sleeps and wakes or when configuration changes; periodic checks only
  run while the pointer is idle and one session per loop turn. Discovery runs
  off the event loop: direct Bluetooth devices are checked every 4 seconds and
  receivers get a full rescan every 30 seconds, so probing empty receiver
  slots never stalls button input. Receiver probes allow 1.2 s per slot
  (empty slots answer immediately) so a paired sleeping keyboard has time to
  wake and answer. Manual
  rescans request `SIGUSR1` through `logitech-mx-widget rescan [--wait]`; the state
  file publishes `lastScanAt` so the panel can wait for completion and refresh
  its device pills. Configuration changes apply only to the
  affected device type, and toggling the gesture guide updates published state
  without reconfiguring hardware. The live indicator offset is written to a
  tiny `gesture.json` on every movement while a gesture is held (without
  fsync), keeping the dot smooth while full state writes stay rare.
- Keyboard safety: only keys with an explicit binding are diverted; all other
  keys remain native. Bindings are validated against the action allowlist and
  ignored at apply time when the connected keyboard does not report that key.
- Device, state and config text is treated as untrusted in QML: lengths are
  capped and markup characters are neutralised before anything enters a `Text`
  or shared tooltip.
- Editing `Panel.qml` while the shell is running may need
  `omarchy restart shell` on this Omarchy build because the shell's file
  watcher is disabled; enable/reload picks the plugin up again as usual.

## Compatibility and testing

Built and tested on Omarchy 4.6.3 / Hyprland 0.57.2 with:

- MX Master 4 (`046D:B042`) and MX Mechanical Mini (`046D:B367`) on a Logi
  Bolt receiver (`046D:C548`).
- MX Master 3 and MX Anywhere 3S connected directly over Bluetooth (BLE via
  `uhid`, HID id `0005:0000:0000`). Both are discovered at index `0xFF`,
  report battery (100% and 90% at the time of testing) and run alongside the
  receiver devices. Classic SmartShift `0x2110` toggle was exercised on the
  real MX Master 3 and restored to ratchet.
- Backlight2 modes/levels, Fn lock, key diversion, mouse gestures and mouse
  mappings were exercised against the real devices. Lock Key State (`0x4220`)
  and MultiPlatform (`0x4531`) reads were also exercised live; switching the
  MX Mechanical Mini between its Mac and Windows/Linux host platforms was
  verified by read-back and then restored to its original Mac mode.
- Full-size **MX Keys Wireless Keyboard** connected directly over Bluetooth
  (BLE via `uhid`, index `0xFF`) was exercised live: 50% battery, full-size
  layout, Backlight2, Fn inversion (`0x40A3`), MultiPlatform in Mac mode, Lock
  Key State and 22 remappable keys; its keyboard page was verified in the
  panel alongside the three receiver/Bluetooth devices.
- An MX Keys Mini (and other MX keyboard models not listed above) was not
  physically present during testing; their receiver/Bluetooth hardware shares
  the same feature implementations (Backlight2, Fn inversion, MultiPlatform,
  reprog controls and battery), with model differences handled by capability
  flags and firmware-version fallbacks.
- 104 unit tests cover config validation, gesture logic (including the live
  indicator offset, reversible zone selection, tap-only gesture maps, unmapped
  hold/drag fallbacks and click-jolt filtering), per-monitor workspace slot
  navigation, live gesture-file publication, mouse sessions, classic and
  enhanced SmartShift, cached HID++ control tables, background discovery,
  keyboard backlight math and wire payloads,
  Fn inversion variants, lock-key decoding, MultiPlatform mode
  reading/switching, key diversion and notification dispatch (locks, platform,
  backlight, Fn lock), BLE descriptor detection, direct/Bluetooth discovery and
  skipping owned slots on rescan.
