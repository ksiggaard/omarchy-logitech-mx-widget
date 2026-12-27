import QtQuick
import Quickshell
import Quickshell.Hyprland
import Quickshell.Io
import Quickshell.Wayland
import qs.Commons
import qs.Commons as Commons
import "Model.js" as Model

// Radial guide shown while a gesture-diverted mouse button is held. It sits
// around the pointer on the overlay layer and never takes input, so the mouse
// stays free to drag through the five zones: centre (tap/hold), up, down,
// left and right. The daemon publishes the live direction and the mapping in
// state.json; this component only reads and renders it.
Item {
  id: root

  readonly property string statePath: (Quickshell.env("HOME") || "") + "/.local/state/logitech-mx-widget/gesture.json"
  readonly property color foreground: Color.foreground !== undefined ? Color.foreground : "#cacccc"
  readonly property color background: Color.background !== undefined ? Color.background : "#101315"
  readonly property color accentColor: Color.accent !== undefined ? Color.accent : "#cacccc"
  readonly property color dim: Qt.darker(foreground, 1.45)
  readonly property color faint: Qt.darker(foreground, 1.75)
  readonly property string fontFamily: Style.font.family
  readonly property real hudSize: Style.space(280)
  readonly property real chipSize: Style.space(74)
  readonly property real centerSize: Style.space(84)
  readonly property real ringRadius: Style.space(96)

  readonly property real dotSize: Style.space(14)
  // The indicator reaches the edge of a direction chip exactly when the raw
  // drag threshold (1.0 in the snapshot) is crossed; dragging further carries
  // it into the chip, capped at the ring radius.
  readonly property real enterRadius: Math.max(
    Style.space(30),
    root.ringRadius - root.chipSize / 2 - root.dotSize / 2 + Style.space(2)
  )
  readonly property real dotVectorX: root.liveX * root.enterRadius
  readonly property real dotVectorY: root.liveY * root.enterRadius
  readonly property real dotVectorLen: Math.sqrt(root.dotVectorX * root.dotVectorX + root.dotVectorY * root.dotVectorY)
  readonly property real dotOffsetX: root.dotVectorLen > root.ringRadius
    ? root.dotVectorX * root.ringRadius / root.dotVectorLen : root.dotVectorX
  readonly property real dotOffsetY: root.dotVectorLen > root.ringRadius
    ? root.dotVectorY * root.ringRadius / root.dotVectorLen : root.dotVectorY

  property bool active: false
  property real liveX: 0
  property real liveY: 0
  property string direction: "tap"
  property string control: ""
  property var mapping: ({})
  property bool hudReady: false
  property string cursorScreen: ""
  property real pointerX: 0
  property real pointerY: 0

  readonly property string effectiveDirection: {
    var d = root.direction
    if (d === "" || d === undefined || d === null) return "tap"
    if (["tap", "hold", "up", "down", "left", "right"].indexOf(d) === -1) return "tap"
    return d
  }
  readonly property string centerDirection: root.effectiveDirection === "hold" ? "hold" : "tap"

  Translations {
    id: strings
    directory: Qt.resolvedUrl("i18n")
  }

  function applyState(raw) {
    var gesture = Model.parseLiveGesture(raw)
    if (!gesture.active || !gesture.guide) {
      root.active = false
      root.hudReady = false
      root.cursorScreen = ""
      root.liveX = 0
      root.liveY = 0
      return
    }
    var wasActive = root.active
    root.direction = gesture.direction || "tap"
    root.control = gesture.control || ""
    root.mapping = gesture.map || ({})
    root.liveX = gesture.x
    root.liveY = gesture.y
    if (!wasActive) {
      root.hudReady = false
      root.cursorScreen = ""
      root.active = true
      if (!cursorProc.running) cursorProc.running = true
    }
  }

  function actionLabel(action) {
    var ref = Model.actionRef(action)
    if (!ref || !ref.id || ref.id === "none") return strings.t("action.none")
    if (ref.id === "custom") return strings.t("summary.custom").arg(Model.safeText(ref.command, 20))
    if (!/^[a-z0-9_]+$/.test(ref.id)) return strings.t("action.none")
    return strings.t("action." + ref.id)
  }

  function mappedLabel(key) {
    var map = root.mapping || ({})
    return root.actionLabel(map[key] || { id: "none" })
  }

  function directionMapped(key) {
    var map = root.mapping || ({})
    var action = map[key]
    return !!(action && action.id && action.id !== "none")
  }

  function fallbackCursor() {
    var monitor = Hyprland.focusedMonitor
    if (!monitor) {
      root.cursorScreen = ""
      root.hudReady = false
      return
    }
    root.pointerX = Number(monitor.width) / 2
    root.pointerY = Number(monitor.height) / 2
    root.cursorScreen = String(monitor.name)
    root.hudReady = true
  }

  function applyCursor(text) {
    try {
      var point = JSON.parse(text)
      var gx = Number(point.x)
      var gy = Number(point.y)
      if (!isFinite(gx) || !isFinite(gy)) {
        root.fallbackCursor()
        return
      }
      var monitors = Hyprland.monitors.values || []
      var match = null
      for (var i = 0; i < monitors.length; i++) {
        var m = monitors[i]
        if (gx >= m.x && gx < m.x + m.width && gy >= m.y && gy < m.y + m.height) {
          match = m
          break
        }
      }
      if (!match) {
        root.fallbackCursor()
        return
      }
      root.pointerX = gx - match.x
      root.pointerY = gy - match.y
      root.cursorScreen = String(match.name)
      root.hudReady = true
    } catch (e) {
      root.fallbackCursor()
    }
  }

  function monitorGeometry(name) {
    var monitors = Hyprland.monitors.values || []
    for (var i = 0; i < monitors.length; i++) {
      if (String(monitors[i].name) === name) return monitors[i]
    }
    return null
  }

  FileView {
    id: stateFile
    path: root.statePath
    watchChanges: true
    atomicWrites: true
    printErrors: false
    onFileChanged: reload()
    onLoaded: root.applyState(text())
    onLoadFailed: root.applyState("")
  }

  // While a button is held the daemon can update the highlighted direction
  // several times; poll quickly and relax to a slow safety poll when idle.
  Timer {
    id: activePoll
    interval: 16
    repeat: true
    running: root.active
    onTriggered: stateFile.reload()
  }

  // FileView's atomic-write watcher normally wakes us immediately; this slow
  // fallback recovers if a watch is ever lost and keeps idle cost negligible.
  Timer {
    id: idlePoll
    interval: 60
    repeat: true
    running: !root.active
    onTriggered: stateFile.reload()
  }

  Process {
    id: cursorProc
    command: ["hyprctl", "cursorpos", "-j"]
    running: false
    stdout: StdioCollector {
      id: cursorOut
      waitForEnd: true
    }
    stderr: StdioCollector {
      id: cursorErr
      waitForEnd: true
    }
    onExited: function(code) {
      if (!root.active) return
      if (code === 0) root.applyCursor(cursorOut.text)
      else root.fallbackCursor()
    }
  }

  component GestureChip: Rectangle {
    id: chip

    property string caption: ""
    property string label: ""
    property bool selected: false
    property bool mapped: true

    width: root.chipSize
    height: root.chipSize
    radius: width / 2
    color: selected
      ? Util.alpha(root.accentColor, 0.20)
      : Util.alpha(root.foreground, 0.04)
    border.width: selected ? Math.max(1.5, Style.space(1.5)) : Math.max(0.75, Style.space(0.75))
    border.color: selected ? root.accentColor : Util.alpha(root.foreground, 0.14)

    Behavior on color { ColorAnimation { duration: Style.duration(90) } }
    Behavior on border.color { ColorAnimation { duration: Style.duration(90) } }

    Column {
      anchors.centerIn: parent
      width: parent.width - Style.space(10)
      spacing: Style.space(1)

      Text {
        width: parent.width
        textFormat: Text.PlainText
        text: chip.caption
        color: chip.selected ? root.foreground : root.faint
        font.family: root.fontFamily
        font.pixelSize: Style.font.caption
        font.bold: true
        horizontalAlignment: Text.AlignHCenter
      }

      Text {
        width: parent.width
        textFormat: Text.PlainText
        text: chip.label
        color: chip.mapped
          ? (chip.selected ? root.foreground : root.dim)
          : root.faint
        font.family: root.fontFamily
        font.pixelSize: Style.font.caption
        font.bold: chip.selected
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.WordWrap
        maximumLineCount: 4
        elide: Text.ElideNone
      }
    }
  }

  Variants {
    model: Quickshell.screens

    PanelWindow {
      id: window
      required property var modelData

      readonly property string screenName: String(modelData ? modelData.name : "")
      readonly property bool showing: root.active && root.hudReady && root.cursorScreen === screenName
      readonly property var monitor: root.monitorGeometry(screenName)
      readonly property real monitorWidth: monitor && monitor.width > 0 ? monitor.width : Math.max(1, width)
      readonly property real monitorHeight: monitor && monitor.height > 0 ? monitor.height : Math.max(1, height)
      readonly property real localX: root.pointerX * (width / monitorWidth)
      readonly property real localY: root.pointerY * (height / monitorHeight)
      readonly property real margin: Style.space(12)
      readonly property real hudX: Math.max(margin, Math.min(width - root.hudSize - margin, localX - root.hudSize / 2))
      readonly property real hudY: Math.max(margin, Math.min(height - root.hudSize - margin, localY - root.hudSize / 2))

      screen: modelData
      visible: showing
      anchors { top: true; bottom: true; left: true; right: true }
      color: "transparent"
      exclusionMode: ExclusionMode.Ignore
      WlrLayershell.namespace: "kasper-logitech-mx-widget-gesture"
      WlrLayershell.layer: WlrLayer.Overlay
      WlrLayershell.keyboardFocus: WlrKeyboardFocus.None
      mask: Region {}

      Item {
        id: hud
        x: window.hudX
        y: window.hudY
        width: root.hudSize
        height: root.hudSize

        Rectangle {
          anchors.fill: parent
          radius: width / 2
          color: Util.alpha(root.background, 0.80)
          border.color: Util.alpha(root.foreground, 0.14)
          border.width: Math.max(1, Style.space(0.75))
        }

        Rectangle {
          width: root.hudSize * 0.70
          height: width
          anchors.centerIn: parent
          radius: width / 2
          color: "transparent"
          border.color: Util.alpha(root.accentColor, 0.16)
          border.width: Math.max(1, Style.space(0.75))
        }

        GestureChip {
          x: (hud.width - width) / 2
          y: hud.height / 2 - root.ringRadius - height / 2
          caption: "↑"
          label: root.mappedLabel("up")
          mapped: root.directionMapped("up")
          selected: root.effectiveDirection === "up"
        }

        GestureChip {
          x: hud.width / 2 + root.ringRadius - width / 2
          y: (hud.height - height) / 2
          caption: "→"
          label: root.mappedLabel("right")
          mapped: root.directionMapped("right")
          selected: root.effectiveDirection === "right"
        }

        GestureChip {
          x: (hud.width - width) / 2
          y: hud.height / 2 + root.ringRadius - height / 2
          caption: "↓"
          label: root.mappedLabel("down")
          mapped: root.directionMapped("down")
          selected: root.effectiveDirection === "down"
        }

        GestureChip {
          x: hud.width / 2 - root.ringRadius - width / 2
          y: (hud.height - height) / 2
          caption: "←"
          label: root.mappedLabel("left")
          mapped: root.directionMapped("left")
          selected: root.effectiveDirection === "left"
        }

        GestureChip {
          width: root.centerSize
          height: root.centerSize
          x: (hud.width - width) / 2
          y: (hud.height - height) / 2
          caption: strings.t(root.centerDirection === "hold" ? "gesture.hold" : "gesture.tap")
          label: root.mappedLabel(root.centerDirection)
          mapped: root.directionMapped(root.centerDirection)
          selected: root.effectiveDirection === "tap" || root.effectiveDirection === "hold"
        }

        // Pointer-driven indicator inside the wheel. Its position follows the
        // mouse's raw gesture displacement; the daemon selects the zone (and
        // fires it on release) as the indicator enters the chip area.
        Rectangle {
          id: indicator
          width: root.dotSize
          height: root.dotSize
          radius: width / 2
          x: (hud.width - width) / 2 + root.dotOffsetX
          y: (hud.height - height) / 2 + root.dotOffsetY
          color: root.accentColor
          border.color: root.background
          border.width: Math.max(1, Style.space(2))

          Behavior on x { NumberAnimation { duration: Style.duration(45); easing.type: Easing.OutCubic } }
          Behavior on y { NumberAnimation { duration: Style.duration(45); easing.type: Easing.OutCubic } }
        }
      }
    }
  }
}
