import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "Model.js" as Model

// Bar half of Logitech MX Widget. It only reads the daemon's state file and opens
// the panel; configuring the mouse and running the HID++ loop belong to the
// helper and to Service.qml.
BarWidget {
  id: root
  moduleName: "ksiggaard.logitech-mx-widget"

  readonly property string home: Quickshell.env("HOME") || ""
  readonly property string statePath: home + "/.local/state/logitech-mx-widget/state.json"

  property var deviceState: Model.emptyState()
  property bool opened: panelLoader.item ? panelLoader.item.opened === true : false

  Translations {
    id: strings
    directory: Qt.resolvedUrl("i18n")
  }

  readonly property string tooltip: {
    var state = root.deviceState
    if (!state.daemon) return strings.t("tooltip.starting")
    if (state.devices && state.devices.length > 0) {
      var parts = []
      var shown = Math.min(state.devices.length, 3)
      for (var i = 0; i < shown; i++) {
        var device = state.devices[i]
        var label = Model.safeText(device.name, 32)
          || (device.kind === "keyboard" ? strings.t("device.keyboardShort") : strings.t("app.name"))
        if (device.battery !== null)
          label += " " + Commons.I18n.formatNumber(device.battery) + "%"
        if (device.charging)
          label += " " + strings.t("hero.charging")
        parts.push(label)
      }
      if (state.devices.length > shown)
        parts.push(strings.t("tooltip.more").arg(Commons.I18n.formatNumber(state.devices.length - shown)))
      return parts.join(" · ")
    }
    if (state.permission === "denied") return strings.t("tooltip.permission")
    if (state.permission === "missing") return strings.t("tooltip.missing")
    return strings.t(state.daemon ? "tooltip.searching" : "tooltip.disabled")
  }

  function injectPanel() {
    var target = panelLoader.item
    if (!target) return
    if ("anchorItem" in target) target.anchorItem = button
    if ("hostWidget" in target) target.hostWidget = root
    if ("bar" in target) target.bar = root.bar
    if ("settings" in target) target.settings = root.settings
    if ("deviceState" in target) target.deviceState = root.deviceState
  }

  function refresh() {
    stateFile.reload()
    if (panelLoader.item && panelLoader.item.refresh) panelLoader.item.refresh()
  }

  function open() {
    if (panelLoader.item) panelLoader.item.open()
    stateFile.reload()
  }

  function close() {
    if (panelLoader.item) panelLoader.item.close()
  }

  function toggle() {
    if (root.opened) root.close()
    else root.open()
  }

  onBarChanged: root.injectPanel()
  onSettingsChanged: root.injectPanel()
  onDeviceStateChanged: root.injectPanel()
  onOpenedChanged: if (root.opened) root.refresh()

  // The daemon rewrites state.json atomically, which replaces the inode. The
  // file watch covers the common case; while the panel is open this slow poll
  // makes sure a lost inotify re-arm cannot leave the UI stale.
  FileView {
    id: stateFile
    path: root.statePath
    watchChanges: true
    printErrors: false
    onFileChanged: reload()
    onLoaded: root.deviceState = Model.parseState(text())
    onLoadFailed: root.deviceState = Model.emptyState()
  }

  Timer {
    interval: 1500
    repeat: true
    running: root.opened
    onTriggered: stateFile.reload()
  }

  Loader {
    id: panelLoader
    active: true
    source: Qt.resolvedUrl("Panel.qml")
    visible: false
    onLoaded: {
      root.injectPanel()
      Qt.callLater(root.injectPanel)
    }
  }

  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  IpcHandler {
    target: "ksiggaard.logitech-mx-widget"

    function refresh(): void { root.refresh() }
    function open(): void { root.open() }
    function close(): void { root.close() }
    function show(): void { root.open() }
    function hide(): void { root.close() }
    function toggle(): void { root.toggle() }
    // Panel helpers, handy for keyboard users and scripts:
    //   omarchy-shell ksiggaard.logitech-mx-widget select actions_ring
    //   omarchy-shell ksiggaard.logitech-mx-widget scroll 5
    function select(control: string): void {
      if (panelLoader.item && panelLoader.item.selectControl) panelLoader.item.selectControl(control)
    }
    function device(id: string): void {
      if (panelLoader.item && panelLoader.item.selectDevice) panelLoader.item.selectDevice(id)
    }
    function scroll(steps: string): void {
      if (panelLoader.item && panelLoader.item.scrollBy) panelLoader.item.scrollBy(Number(steps) || 0)
    }
  }

  WidgetButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: Model.GLYPH.mouse
    fontSize: Style.font.icon
    dimmed: !root.deviceState.connected
    tooltipText: root.tooltip
    onPressed: function(mouseButton) {
      if (mouseButton === Qt.RightButton) root.refresh()
      else root.toggle()
    }
  }
}
