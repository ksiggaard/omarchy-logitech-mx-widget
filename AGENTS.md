# Logitech MX Widget — agent notes

This repository is an Omarchy shell plugin for Logitech MX mice and keyboards.

- **To configure a user's devices or troubleshoot them**, follow
  `skills/logitech-mx-widget/SKILL.md` and use
  `bin/logitech-mx-widget status|snapshot|set|rescan --wait|doctor` through the
  CLI. Do not edit `~/.config/logitech-mx-widget/config.json` by hand and do not
  require opening the panel.
- Install the skill for Omarchy agents with `bin/logitech-mx-widget install-skill`
  (symlinks it into `~/.agents/skills/logitech-mx-widget`).
- **For source changes**, follow the plugin conventions in the Omarchy
  `omarchy-make-plugin` skill. Keep the UI responsive: the daemon loop must not
  block on HID++ state reads, health checks or receiver scanning; publish
  gesture state immediately and keep device discovery off the event loop.
- Run `python3 -m unittest discover -s tests` and
  `omarchy plugin validate ~/.config/omarchy/plugins/ksiggaard.logitech-mx-widget`
  after changes. Never commit user config, state, daemon logs or caches.
