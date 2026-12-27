.pragma library

// Shared glyphs, bounds checks and data shaping for Logitech MX Widget. Everything
// the daemon writes or the helper command prints is treated as untrusted text:
// lengths are capped, control characters are removed, and markup characters
// are neutralised before anything reaches a Text or a shared tooltip.

const GLYPH = {
  mouse: "󰍽",
  keyboard: "󰌌",
  gesture: "󰟋",
  gestureTap: "󰝁",
  check: "󰄬",
  alert: "󰗖",
  info: "󰋽",
  refresh: "󰑐",
  restore: "󰦛",
  chevron: "󰅂",
  lock: "󰌾",
  backlight: "󰌵",
  brightness: "󰃟",
  function: "󰊕",
  search: "󰍉",
  emoji: "󰇵",
  microphone: "󰍬",
  microphoneOff: "󰍭",
  screenshot: "󰹑",
  calculator: "󰃬",
  playPause: "󰐎",
  previous: "󰒮",
  next: "󰒭",
  volumeHigh: "󰕾",
  volumeLow: "󰕿",
  volumeOff: "󰖁",
  home: "󰋜",
  swap: "󰓡",
  taskView: "󰖯",
  charging: "󰂄"
}

const CONTROL_GLYPHS = {
  gesture: "󰟋",
  actions_ring: "󰝁",
  back: "󰁍",
  forward: "󰁔",
  middle: "󰍽",
  mode_shift: "󰹹"
}

// Known Logitech HID++ keyboard controls (CID). The translation key is read
// from the plugin's i18n catalogue; the glyph is a Nerd Font Material glyph.
const KEY_INFO = {
  "0x00D4": { key: "key.search", glyph: "󰍉" },
  "0x00E0": { key: "key.missionControl", glyph: "󰖯" },
  "0x00E1": { key: "key.dashboard", glyph: "󰌌" },
  "0x00E2": { key: "key.backlightDown", glyph: "󰃟" },
  "0x00E3": { key: "key.backlightUp", glyph: "󰛨" },
  "0x00E4": { key: "key.previousTrack", glyph: "󰒮" },
  "0x00E5": { key: "key.playPause", glyph: "󰐎" },
  "0x00E6": { key: "key.nextTrack", glyph: "󰒭" },
  "0x00E7": { key: "key.mute", glyph: "󰖁" },
  "0x00E8": { key: "key.volumeDown", glyph: "󰕿" },
  "0x00E9": { key: "key.volumeUp", glyph: "󰕾" },
  "0x00EA": { key: "key.contextMenu", glyph: "󰌌" },
  "0x0141": { key: "key.playPause", glyph: "󰐎" },
  "0x0103": { key: "key.dictation", glyph: "󰍬" },
  "0x0108": { key: "key.emoji", glyph: "󰇵" },
  "0x010A": { key: "key.screenshot", glyph: "󰹑" },
  "0x011C": { key: "key.micMute", glyph: "󰍭" },
  "0x011D": { key: "key.dnd", glyph: "󰌌" },
  "0x000A": { key: "key.calculator", glyph: "󰃬" },
  "0x006F": { key: "key.lock", glyph: "󰌾" },
  "0x00BF": { key: "key.printScreen", glyph: "󰹑" },
  "0x00C7": { key: "key.brightnessDown", glyph: "󰃟" },
  "0x00C8": { key: "key.brightnessUp", glyph: "󰛨" },
  "0x0100": { key: "key.appSwitcher", glyph: "󰓡" },
  "0x0109": { key: "key.launchpad", glyph: "󰓡" },
  "0x0120": { key: "key.closeTab", glyph: "󰌌" },
  "0x011F": { key: "key.refresh", glyph: "󰑐" },
  "0x00F6": { key: "key.f1", glyph: "󰊕" },
  "0x00EF": { key: "key.f2", glyph: "󰊕" },
  "0x00F0": { key: "key.f3", glyph: "󰊕" },
  "0x00F1": { key: "key.f4", glyph: "󰊕" },
  "0x00F2": { key: "key.f5", glyph: "󰊕" },
  "0x00F3": { key: "key.f6", glyph: "󰊕" },
  "0x00F4": { key: "key.f7", glyph: "󰊕" },
  "0x00F5": { key: "key.f8", glyph: "󰊕" },
  "0x010B": { key: "key.grave", glyph: "󰌌" },
  "0x010C": { key: "key.tab", glyph: "󰌌" },
  "0x010D": { key: "key.capsLock", glyph: "󰘲" },
  "0x010E": { key: "key.leftShift", glyph: "󰘶" },
  "0x010F": { key: "key.leftControl", glyph: "󰘴" },
  "0x0110": { key: "key.leftOption", glyph: "󰘵" },
  "0x0111": { key: "key.leftCommand", glyph: "󰘳" },
  "0x0112": { key: "key.rightCommand", glyph: "󰘳" },
  "0x0113": { key: "key.rightOption", glyph: "󰘵" },
  "0x0114": { key: "key.rightControl", glyph: "󰘴" },
  "0x0115": { key: "key.rightShift", glyph: "󰘶" },
  "0x0116": { key: "key.insert", glyph: "󰌌" },
  "0x0117": { key: "key.delete", glyph: "󰆴" },
  "0x0118": { key: "key.home", glyph: "󰋜" },
  "0x0119": { key: "key.end", glyph: "󰌌" },
  "0x011A": { key: "key.pageUp", glyph: "󰮰" },
  "0x011B": { key: "key.pageDown", glyph: "󰮲" },
  "0x011E": { key: "key.backslash", glyph: "󰌌" },
  "0x013C": { key: "key.rightOption", glyph: "󰘵" },
  "0x00DD": { key: "key.languageSwitch", glyph: "󰗊" },
  "0x00DE": { key: "key.fLock", glyph: "󰊕" },
  "0x00D1": { key: "key.easySwitch1", glyph: "󰓡" },
  "0x00D2": { key: "key.easySwitch2", glyph: "󰓡" },
  "0x00D3": { key: "key.easySwitch3", glyph: "󰓡" },
  "0x00CA": { key: "key.openApps", glyph: "󰌌" },
  "0x00CB": { key: "key.allApps", glyph: "󰌌" },
  "0x00CC": { key: "key.switchApp", glyph: "󰓡" }
}

const MAX_STATE_TEXT = 65536
const MAX_SNAPSHOT_TEXT = 524288

function emptyState() {
  return {
    daemon: false,
    connected: false,
    device: "",
    connection: "",
    battery: null,
    charging: false,
    permission: "unknown",
    error: "",
    configError: "",
    applied: false,
    devices: [],
    gesture: { active: false, last: "", at: 0, control: "", direction: "", map: {}, guide: true },
    activity: { control: "", trigger: "", action: "", at: 0 }
  }
}

function safeText(value, limit) {
  var text = String(value === undefined || value === null ? "" : value)
  text = text.replace(/[\u0000-\u001f\u007f]/g, " ")
  text = text.replace(/[<>&]/g, " ")
  text = text.replace(/\s+/g, " ").trim()
  var max = limit === undefined ? 80 : limit
  if (max > 0 && text.length > max)
    return text.slice(0, Math.max(0, max - 1)).trim() + "…"
  return text
}

function oneOf(value, allowed, fallback) {
  var text = String(value === undefined || value === null ? "" : value)
  return allowed.indexOf(text) !== -1 ? text : fallback
}

function bool(value) {
  return value === true
}

function millis(value) {
  var n = Number(value)
  return isFinite(n) && n > 0 ? Math.min(n, 4102444800000) : 0
}

function boundedNumber(value, low, high, fallback) {
  // Number(null) is 0 in JavaScript; a missing battery percentage must stay
  // "unknown"/null instead of rendering as 0%.
  if (value === null || value === undefined || value === "") return fallback
  var n = Number(value)
  if (!isFinite(n) || n < low || n > high) return fallback
  return n
}

function parseActionObject(value) {
  if (!value || typeof value !== "object") return { id: "none" }
  var id = safeText(value.id, 40)
  if (id === "custom") return { id: id, command: safeText(value.command, 256) }
  return { id: id === "" ? "none" : id }
}

function parseGesture(value) {
  var out = { active: false, last: "", at: 0, control: "", direction: "", map: {}, guide: true }
  if (!value || typeof value !== "object") return out
  out.active = bool(value.active)
  out.last = safeText(value.last, 16)
  out.at = millis(value.at)
  var control = safeText(value.control, 24)
  out.control = /^[a-z0-9_]+$/.test(control) ? control : ""
  out.guide = value.guide === undefined ? true : bool(value.guide)
  out.direction = oneOf(value.direction, ["", "tap", "hold", "up", "down", "left", "right"], "")
  if (out.direction === "" && out.active) out.direction = "tap"
  if (value.map && typeof value.map === "object" && !Array.isArray(value.map)) {
    var keys = ["tap", "hold", "up", "down", "left", "right"]
    for (var i = 0; i < keys.length; i++) {
      var key = keys[i]
      if (value.map[key] !== undefined) out.map[key] = parseActionObject(value.map[key])
    }
  }
  return out
}

function parseActivity(value) {
  var out = { control: "", trigger: "", action: "", at: 0 }
  if (value && typeof value === "object") {
    out.control = safeText(value.control, 24)
    out.trigger = safeText(value.trigger, 18)
    out.action = safeText(value.action, 32)
    out.at = millis(value.at)
  }
  return out
}

function parseBacklight(value) {
  if (!value || typeof value !== "object") return null
  return {
    supported: bool(value.supported),
    enabled: bool(value.enabled),
    mode: oneOf(value.mode, ["auto", "manual"], "auto"),
    autoSupported: bool(value.autoSupported),
    manualSupported: bool(value.manualSupported),
    manualSelectable: bool(value.manualSelectable),
    batterySaveSupported: bool(value.batterySaveSupported),
    batterySave: bool(value.batterySave),
    level: boundedNumber(value.level, 0, 31, 0),
    storedLevel: boundedNumber(value.storedLevel, 0, 31, 0),
    maxLevel: boundedNumber(value.maxLevel, 0, 31, 0),
    status: value.status === null || value.status === undefined ? null : boundedNumber(value.status, 0, 255, null)
  }
}

function parseFnLock(value) {
  if (!value || typeof value !== "object" || !bool(value.supported)) return null
  return {
    supported: true,
    feature: safeText(value.feature, 10),
    fnLock: bool(value.fnLock),
    defaultFnLock: typeof value.defaultFnLock === "boolean" ? value.defaultFnLock : null
  }
}

function canonicalCid(value) {
  var text = String(value === undefined || value === null ? "" : value).trim()
  if (!/^0x[0-9a-fA-F]{1,4}$/.test(text)) return ""
  var number = parseInt(text, 16)
  if (!isFinite(number) || number <= 0) return ""
  var hex = number.toString(16).toUpperCase()
  while (hex.length < 4) hex = "0" + hex
  return "0x" + hex
}

function parseLocks(value) {
  var out = { supported: false, numLock: false, capsLock: false, scrollLock: false }
  if (value && typeof value === "object" && bool(value.supported)) {
    out.supported = true
    out.numLock = bool(value.numLock)
    out.capsLock = bool(value.capsLock)
    out.scrollLock = bool(value.scrollLock)
  }
  return out
}

function parsePlatform(value) {
  if (!value || typeof value !== "object" || !bool(value.supported)) return null
  var options = []
  if (Array.isArray(value.options)) {
    for (var i = 0; i < value.options.length && i < 8; i++) {
      var item = value.options[i]
      if (!item || typeof item !== "object") continue
      var mode = oneOf(item.mode, ["windows", "mac"], "")
      if (mode === "") continue
      options.push({ mode: mode, index: boundedNumber(item.index, 0, 255, 0) })
    }
  }
  return {
    supported: true,
    canSet: bool(value.canSet),
    host: boundedNumber(value.host, 0, 255, 0),
    platformIndex: (value.platformIndex === null || value.platformIndex === undefined)
      ? null : boundedNumber(value.platformIndex, 0, 255, null),
    mode: oneOf(value.mode, ["windows", "mac"], ""),
    source: boundedNumber(value.source, 0, 255, 0),
    options: options
  }
}

function parseControls(value) {
  if (!Array.isArray(value)) return null
  var out = []
  for (var i = 0; i < value.length && i < 16; i++) {
    var item = value[i]
    if (!item || typeof item !== "object") continue
    var key = safeText(item.key, 24)
    if (!/^[a-z_]+$/.test(key)) continue
    out.push({
      key: key,
      available: bool(item.available),
      divertable: bool(item.divertable),
      rawXy: bool(item.rawXy)
    })
  }
  return out.length > 0 ? out : null
}

function parseKeys(value) {
  var keys = []
  if (!Array.isArray(value)) return keys
  for (var i = 0; i < value.length && i < 128; i++) {
    var item = value[i]
    if (!item || typeof item !== "object") continue
    var cid = canonicalCid(safeText(item.cid, 8))
    if (cid === "") continue
    keys.push({
      cid: cid,
      group: oneOf(item.group, ["special", "standard"], "standard"),
      label: safeText(item.label, 48)
    })
  }
  return keys
}

function parseDevice(value) {
  if (!value || typeof value !== "object") return null
  var kind = oneOf(value.kind, ["mouse", "keyboard"], "")
  if (kind === "") return null
  var id = safeText(value.id, 48)
  if (id === "") return null
  var device = {
    id: id,
    kind: kind,
    name: safeText(value.name, 48),
    connection: oneOf(value.connection, ["receiver", "direct"], ""),
    battery: boundedNumber(value.battery, 0, 100, null),
    charging: bool(value.charging),
    applied: bool(value.applied),
    formFactor: oneOf(value.formFactor, ["full", "compact"], ""),
    features: (value.features && typeof value.features === "object") ? value.features : ({}),
    activity: parseActivity(value.activity),
    gesture: parseGesture(null)
  }
  if (device.battery !== null) device.battery = Math.round(device.battery)
  if (kind === "mouse") {
    device.gesture = parseGesture(value.gesture)
    device.backlight = null
    device.fnLock = null
    device.keys = []
    device.locks = null
    device.platform = null
    device.controls = parseControls(value.controls)
  } else {
    device.backlight = parseBacklight(value.backlight)
    device.fnLock = parseFnLock(value.fnLock)
    device.keys = parseKeys(value.keys)
    device.locks = parseLocks(value.locks)
    device.platform = parsePlatform(value.platform)
    device.controls = null
  }
  return device
}

function parseState(text) {
  var state = emptyState()
  var raw = String(text || "")
  if (raw.length === 0 || raw.length > MAX_STATE_TEXT) return state
  var data
  try {
    data = JSON.parse(raw)
  } catch (e) {
    return state
  }
  if (!data || typeof data !== "object" || Array.isArray(data)) return state

  state.daemon = bool(data.daemon)
  state.device = safeText(data.device, 48)
  state.connection = oneOf(data.connection, ["receiver", "direct"], "")
  state.charging = bool(data.charging)
  state.permission = oneOf(data.permission, ["unknown", "ok", "denied", "missing"], "unknown")
  state.error = safeText(data.error, 160)
  state.configError = safeText(data.configError, 160)
  state.applied = bool(data.applied)
  state.battery = boundedNumber(data.battery, 0, 100, null)
  if (state.battery !== null) state.battery = Math.round(state.battery)
  state.gesture = parseGesture(data.gesture)
  state.activity = parseActivity(data.activity)

  var devices = []
  if (Array.isArray(data.devices)) {
    for (var i = 0; i < data.devices.length && i < 16; i++) {
      var device = parseDevice(data.devices[i])
      if (device !== null) devices.push(device)
    }
  }
  // Older state files only described one mouse; keep them readable.
  if (devices.length === 0 && bool(data.connected) && state.device !== "") {
    devices.push({
      id: "legacy:mouse",
      kind: "mouse",
      name: state.device,
      connection: state.connection,
      battery: state.battery,
      charging: state.charging,
      applied: state.applied,
      formFactor: "",
      features: (data.features && typeof data.features === "object") ? data.features : {},
      activity: state.activity,
      gesture: state.gesture,
      backlight: null,
      fnLock: null,
      keys: [],
      locks: null,
      platform: null,
      controls: null
    })
  }
  state.devices = devices
  state.connected = bool(data.connected) && state.daemon && devices.length > 0
  return state
}

function parseLiveGesture(raw) {
  var out = parseGesture(null)
  out.x = 0
  out.y = 0
  var text = String(raw || "")
  if (text.length === 0 || text.length > 4096) return out
  var data
  try {
    data = JSON.parse(text)
  } catch (e) {
    return out
  }
  if (!data || typeof data !== "object" || Array.isArray(data)) return out
  out = parseGesture(data)
  out.x = boundedNumber(data.x, -4, 4, 0)
  out.y = boundedNumber(data.y, -4, 4, 0)
  return out
}

function actionRef(value) {
  if (!value || typeof value !== "object") return { id: "none" }
  var id = safeText(value.id, 40)
  if (id === "custom") return { id: id, command: safeText(value.command, 256) }
  return { id: id === "" ? "none" : id }
}

function keyInfo(cid) {
  var info = KEY_INFO[canonicalCid(cid)]
  return info || { key: "", glyph: GLYPH.keyboard }
}

function normalizeSnapshot(data) {
  if (!data || typeof data !== "object" || Array.isArray(data))
    throw new Error("snapshot is not an object")
  if (!data.config || typeof data.config !== "object" || Array.isArray(data.config))
    throw new Error("snapshot has no config")
  if (!Array.isArray(data.actions) || !Array.isArray(data.controls) || !Array.isArray(data.gestureKeys))
    throw new Error("snapshot is missing its catalog")

  var actions = []
  for (var i = 0; i < data.actions.length && i < 128; i++) {
    var item = data.actions[i]
    if (!item || typeof item !== "object") continue
    var id = safeText(item.id, 40)
    if (id === "") continue
    actions.push({
      id: id,
      category: safeText(item.category, 24),
      label: safeText(item.label, 80)
    })
  }

  var controls = []
  for (var j = 0; j < data.controls.length && j < 24; j++) {
    var control = data.controls[j]
    if (!control || typeof control !== "object") continue
    var key = safeText(control.key, 24)
    if (!/^[a-z_]+$/.test(key)) continue
    controls.push({ key: key, cid: safeText(control.cid, 12) })
  }

  var gestureKeys = []
  for (var k = 0; k < data.gestureKeys.length && k < 16; k++) {
    var gesture = safeText(data.gestureKeys[k], 16)
    if (/^[a-z_]+$/.test(gesture)) gestureKeys.push(gesture)
  }

  var paths = { config: "", state: "", log: "" }
  if (data.paths && typeof data.paths === "object") {
    paths.config = safeText(data.paths.config, 240)
    paths.state = safeText(data.paths.state, 240)
    paths.log = safeText(data.paths.log, 240)
  }

  return {
    version: safeText(data.version, 20),
    config: data.config,
    configError: safeText(data.configError, 160),
    actions: actions,
    controls: controls,
    gestureKeys: gestureKeys,
    paths: paths
  }
}

function parseSnapshot(text) {
  var raw = String(text || "")
  if (raw.length === 0) return { ok: false, error: "empty response" }
  if (raw.length > MAX_SNAPSHOT_TEXT) return { ok: false, error: "response is too large" }
  var data
  try {
    data = JSON.parse(raw)
  } catch (e) {
    return { ok: false, error: "invalid JSON from helper" }
  }
  try {
    var snapshot = normalizeSnapshot(data)
    snapshot.ok = true
    snapshot.error = ""
    return snapshot
  } catch (e) {
    return { ok: false, error: safeText(e.message || e, 120) }
  }
}

function setPath(root, path, value) {
  var copy = JSON.parse(JSON.stringify(root || {}))
  var parts = String(path).split(".")
  var cursor = copy
  for (var i = 0; i < parts.length - 1; i++) {
    if (!cursor[parts[i]] || typeof cursor[parts[i]] !== "object" || Array.isArray(cursor[parts[i]]))
      cursor[parts[i]] = {}
    cursor = cursor[parts[i]]
  }
  cursor[parts[parts.length - 1]] = value
  return copy
}

function blankGestureMap(keys) {
  var map = {}
  for (var i = 0; i < keys.length; i++) map[keys[i]] = { id: "none" }
  return map
}
