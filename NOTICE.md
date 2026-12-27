# Notice

Logitech MX Widget is licensed under GPL-3.0-or-later (see `LICENSE`).

Its HID++ 2.0 protocol layer under `lib/logitechmx/hidpp/` and the gesture
recognizer in `lib/logitechmx/gestures.py` are adapted from
[logi-tune-linux](https://github.com/renangraciano/logi-tune-linux) by Renan
Graciano, also GPL-3.0-or-later. The gesture thresholds were measured on an
MX Master 4 by that project, and the HID++ feature wrappers for SmartShift,
HiResWheel, ThumbWheel, reprog controls, battery and haptics follow its
hardware-verified implementation.

The MX Master 4 control IDs and Features (0x1B04, 0x2111, 0x2121, 0x2150,
0x1B04 control 0x01A0, haptic feature 0x19B0) were cross-checked against the
public HID++ 2.0 documentation, Solaar, logiops issue reports and OpenLogi's
MX Master 4 device notes.

Keyboard protocol layouts for Backlight2 (0x1982), Fn inversion (0x40A3 /
0x40A2 / 0x40A0), Battery Status (0x1000) and the HID++ keyboard control IDs
were implemented against the hardware-verified wrappers and documentation of
Solaar (GPL-2.0-or-later) and OpenLogi (GPL-3.0-or-later); no source code from
either project is vendored here. Full-size and compact MX keyboard models are
identified from the HID++ feature tables they report. The Omarchy actions,
panel, multi-device daemon, keyboard session, config schema and tests in this
plugin are original to this plugin.

Logitech, Logi, MX Master and Logi Bolt are trademarks of Logitech
International S.A. This plugin is not affiliated with or endorsed by Logitech.
