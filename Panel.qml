import QtQuick
import QtQuick.Controls
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "Model.js" as Model

// Logitech MX Widget's settings panel. BarWidget owns the daemon snapshot and the
// IPC; this panel edits the config through the helper and mirrors the state
// file the daemon publishes.
Panel {
  id: root
  moduleName: "ksiggaard.logitech-mx-widget"

  property var anchorItem: null
  property var hostWidget: null
  readonly property var barIdentity: hostWidget || root

  // Mirrored from BarWidget.
  property var deviceState: Model.emptyState()

  readonly property string binPath: String(Qt.resolvedUrl("bin/logitech-mx-widget")).replace(/^file:\/\//, "")
  readonly property string pkexecPath: "/usr/bin/pkexec"

  property var config: ({})
  property var actions: []
  property var controls: []
  property var gestureKeys: ["tap", "hold", "up", "down", "left", "right"]
  property var paths: ({ config: "", state: "", log: "" })

  property bool loaded: false
  property string loadError: ""
  property string writeError: ""
  property string setupNotice: ""
  property bool installing: false
  property string selectedControl: "gesture"
  property var writeQueue: []

  // Action pickers register here while their menu or text field owns the
  // keyboard, so the panel key catcher steps aside for search and typing.
  property var lockOwners: ({})
  readonly property int lockedEditors: {
    var count = 0
    for (var key in root.lockOwners) if (root.lockOwners[key]) count++
    return count
  }

  property bool resetConfirmOpen: false
  property string selectedDeviceId: ""
  property bool showAllKeys: false
  property string selectedKey: ""
  property bool checking: false

  // Color.* is loaded by the running shell. In the plugin preview harness it
  // can still be unset when this panel is built, so keep theme-matching
  // fallbacks rather than binding an undefined color.
  readonly property color foreground: bar && bar.foreground !== undefined ? bar.foreground
    : (Color.foreground !== undefined ? Color.foreground : "#cacccc")
  readonly property color background: bar && bar.background !== undefined ? bar.background
    : (Color.background !== undefined ? Color.background : "#101315")
  readonly property color accentColor: Color.accent !== undefined ? Color.accent : "#cacccc"
  readonly property color urgentColor: Color.urgent !== undefined ? Color.urgent : "#a55555"
  readonly property color dim: Qt.darker(foreground, 1.45)
  readonly property color faint: Qt.darker(foreground, 1.7)
  readonly property string fontFamily: bar ? bar.fontFamily : Style.font.family
  readonly property bool busy: reloadProc.running || writeProc.running || root.writeQueue.length > 0 || resetProc.running

  // ------------------------------------------------------------ inline UI kit

  component ControlRow: BorderSurface {
    id: row

    property string glyph: ""
    property string title: ""
    property string summary: ""
    property bool selected: false
    property bool hovered: false
    property color foreground: root.foreground
    property color accent: root.accentColor
    property string fontFamily: Style.font.family

    signal clicked()

    implicitHeight: Style.space(48)
    radius: Style.cornerRadius
    color: selected
      ? Style.selectedFillFor(foreground, accent)
      : Style.controlFill(false, hovered, foreground, accent)
    borderSpec: Border.controlSpec(selected ? "selected" : (hovered ? "hover-cursor" : "normal"), foreground, accent)

    Behavior on color { ColorAnimation { duration: Style.duration(100) } }

    Row {
      anchors.fill: parent
      anchors.leftMargin: Style.spacing.controlPaddingX
      anchors.rightMargin: Style.spacing.controlPaddingX
      spacing: Style.spacing.sm

      Text {
        textFormat: Text.PlainText
        text: row.glyph
        color: row.foreground
        font.family: row.fontFamily
        font.pixelSize: Style.font.icon
        width: Style.space(24)
        horizontalAlignment: Text.AlignHCenter
        anchors.verticalCenter: parent.verticalCenter
      }

      Column {
        width: parent.width - Style.space(24) - chevron.width - parent.spacing * 2
        spacing: Style.space(1)
        anchors.verticalCenter: parent.verticalCenter

        Text {
          textFormat: Text.PlainText
          text: row.title
          color: row.foreground
          font.family: row.fontFamily
          font.pixelSize: Style.font.subtitle
          font.bold: true
          elide: Text.ElideRight
          width: parent.width
        }

        Text {
          textFormat: Text.PlainText
          text: row.summary
          color: Qt.darker(row.foreground, 1.55)
          font.family: row.fontFamily
          font.pixelSize: Style.font.caption
          elide: Text.ElideRight
          width: parent.width
        }
      }

      Text {
        id: chevron
        textFormat: Text.PlainText
        text: Model.GLYPH.chevron
        color: row.selected ? row.foreground : Qt.darker(row.foreground, 1.6)
        font.family: row.fontFamily
        font.pixelSize: Style.font.body
        anchors.verticalCenter: parent.verticalCenter
      }
    }

    MouseArea {
      anchors.fill: parent
      hoverEnabled: true
      cursorShape: Qt.PointingHandCursor
      onEntered: row.hovered = true
      onExited: row.hovered = false
      onClicked: row.clicked()
    }
  }

  component ActionPicker: Column {
    id: picker

    property string label: ""
    property var action: ({ id: "none" })
    property var options: []
    property string ownerId: ""
    property string fontFamily: Style.font.family

    // Local selection lets "Custom command…" be chosen before a command has
    // been typed; only a valid command is sent to the helper.
    property string selectedId: "none"
    property string commandText: ""
    property bool lockReported: false

    readonly property bool dropdownOpen: choice.popupOpen
    readonly property bool typing: commandField.activeFocus
    readonly property bool locked: dropdownOpen || typing
    readonly property string trimmedCommand: commandText.trim()
    readonly property bool commandValid: trimmedCommand.length > 0 && trimmedCommand.length <= 256 && !/[\u0000-\u001f\u007f]/.test(trimmedCommand)
    readonly property bool canApplyCustom: commandValid && (!action || action.id !== "custom" || action.command !== trimmedCommand)

    signal picked(var action)
    signal lockChanged(string owner, bool locked)

    width: parent ? parent.width : implicitWidth
    spacing: Style.spacing.xs

    function syncFromAction() {
      var ref = Model.actionRef(action)
      selectedId = ref.id
      if (ref.id === "custom") commandText = ref.command || ""
    }

    function commitCustom() {
      if (!canApplyCustom) return
      picked({ id: "custom", command: trimmedCommand })
      commandField.focus = false
    }

    function pickQuick(actionId) {
      selectedId = actionId
      picked({ id: actionId })
      commandField.focus = false
    }

    function focusRequested() {
      if (selectedId === "custom") Qt.callLater(function() { commandField.forceActiveFocus() })
    }

    onActionChanged: syncFromAction()
    Component.onCompleted: syncFromAction()
    onLockedChanged: if (ownerId !== "" && lockReported !== locked) {
      lockReported = locked
      lockChanged(ownerId, locked)
    }

    SearchableDropdown {
      id: choice
      width: parent.width
      label: picker.label
      value: picker.selectedId
      options: picker.options
      triggerLabel: strings.t("action.pick")
      placeholderText: strings.t("action.search")
      emptyText: strings.t("action.empty")
      showLabel: picker.label !== ""
      fontFamily: picker.fontFamily
      foreground: root.foreground
      background: root.background
      popupBorder: root.dim
      accent: root.accentColor
      onChanged: function(value) {
        picker.selectedId = value
        if (value === "custom") {
          if (!picker.action || picker.action.id !== "custom")
            picker.commandText = ""
          picker.focusRequested()
        } else {
          picker.picked({ id: value })
        }
      }
    }

    Flow {
      width: parent.width
      spacing: Style.spacing.xs

      Button {
        text: strings.t("quick.workspacePrev")
        selected: Model.actionRef(picker.action).id === "workspace_prev"
        bordered: true
        focusable: false
        foreground: root.foreground
        background: root.background
        accent: root.accentColor
        fontFamily: picker.fontFamily
        fontSize: Style.font.bodySmall
        onClicked: picker.pickQuick("workspace_prev")
      }

      Button {
        text: strings.t("quick.workspaceNext")
        selected: Model.actionRef(picker.action).id === "workspace_next"
        bordered: true
        focusable: false
        foreground: root.foreground
        background: root.background
        accent: root.accentColor
        fontFamily: picker.fontFamily
        fontSize: Style.font.bodySmall
        onClicked: picker.pickQuick("workspace_next")
      }
    }

    Row {
      visible: picker.selectedId === "custom"
      width: parent.width
      spacing: Style.spacing.xs

      TextField {
        id: commandField
        width: parent.width - applyButton.width - parent.spacing
        text: picker.commandText
        placeholderText: strings.t("action.custom.placeholder")
        foreground: root.foreground
        accent: root.accentColor
        font.family: picker.fontFamily
        onTextEdited: picker.commandText = text
        onActiveFocusChanged: if (activeFocus) {
          // Start from what the config has, not a stale draft from a previous
          // open, so Cancel (Esc) really cancels.
          if (picker.action && picker.action.id === "custom") text = picker.action.command || ""
          picker.commandText = text
        }
        Keys.onReturnPressed: picker.commitCustom()
        Keys.onEnterPressed: picker.commitCustom()
        Keys.onEscapePressed: {
          picker.syncFromAction()
          focus = false
        }
      }

      PanelActionButton {
        id: applyButton
        iconText: Model.GLYPH.check
        bordered: true
        enabled: picker.canApplyCustom
        tooltipText: strings.t("action.custom.apply")
        foreground: root.foreground
        fontFamily: picker.fontFamily
        onClicked: picker.commitCustom()
      }
    }

    Text {
      visible: picker.selectedId === "custom" && !picker.commandValid
      width: parent.width
      textFormat: Text.PlainText
      text: strings.t("action.custom.invalid")
      color: root.urgentColor
      font.family: picker.fontFamily
      font.pixelSize: Style.font.caption
      wrapMode: Text.WordWrap
    }
  }

  // ------------------------------------------------------- dashboard sections

  component ScrollingSection: Column {
    id: scrollingSection
    width: parent ? parent.width : implicitWidth
    spacing: Style.spacing.sm

        // SCROLLING
        PanelSectionHeader {
          width: parent.width
          text: strings.t("section.scrolling")
          foreground: root.foreground
          fontFamily: root.fontFamily
        }

        Toggle {
          width: parent.width
          label: strings.t("scroll.vertical.title")
          description: strings.t("scroll.vertical.desc")
          checked: root.cfg("vertical.invert", false)
          foreground: root.foreground
          accent: root.accentColor
          fontFamily: root.fontFamily
          onClicked: root.setValue("vertical.invert", !root.cfg("vertical.invert", false))
        }

        Toggle {
          width: parent.width
          label: strings.t("scroll.smooth.title")
          description: strings.t("scroll.smooth.desc")
          checked: root.cfg("vertical.smooth", false)
          foreground: root.foreground
          accent: root.accentColor
          fontFamily: root.fontFamily
          onClicked: root.setValue("vertical.smooth", !root.cfg("vertical.smooth", false))
        }

        Text {
          width: parent.width
          textFormat: Text.PlainText
          text: strings.t("scroll.hint")
          color: root.faint
          font.family: root.fontFamily
          font.pixelSize: Style.font.caption
          wrapMode: Text.WordWrap
        }
  }

  component ThumbSection: Column {
    id: thumbSection
    width: parent ? parent.width : implicitWidth
    spacing: Style.spacing.sm

        // HORIZONTAL THUMB WHEEL
        PanelSectionHeader {
          width: parent.width
          text: strings.t("section.thumbwheel")
          foreground: root.foreground
          fontFamily: root.fontFamily
        }

        Text {
          visible: !root.mouseFeature("thumbwheel")
          width: parent.width
          textFormat: Text.PlainText
          text: strings.t("thumb.notAvailable")
          color: root.dim
          font.family: root.fontFamily
          font.pixelSize: Style.font.bodySmall
          wrapMode: Text.WordWrap
        }

        Text {
          visible: root.mouseFeature("thumbwheel")
          width: parent.width
          textFormat: Text.PlainText
          text: strings.t("thumb.mode.label")
          color: root.dim
          font.family: root.fontFamily
          font.pixelSize: Style.font.caption
          font.bold: true
        }

        ButtonGroup {
          visible: root.mouseFeature("thumbwheel")
          options: [
            { value: "scroll", label: strings.t("thumb.mode.scroll") },
            { value: "actions", label: strings.t("thumb.mode.actions") }
          ]
          value: root.cfg("thumbwheel.mode", "scroll")
          foreground: root.foreground
          background: root.background
          accent: root.accentColor
          fontFamily: root.fontFamily
          onChanged: function(value) {
            if (value !== root.cfg("thumbwheel.mode", "scroll"))
              root.setValue("thumbwheel.mode", value)
          }
        }

        Toggle {
          visible: root.mouseFeature("thumbwheel") && root.cfg("thumbwheel.mode", "scroll") === "scroll"
          width: parent.width
          label: strings.t("thumb.invert.title")
          description: strings.t("thumb.invert.desc")
          checked: root.cfg("thumbwheel.invert", false)
          foreground: root.foreground
          accent: root.accentColor
          fontFamily: root.fontFamily
          onClicked: root.setValue("thumbwheel.invert", !root.cfg("thumbwheel.invert", false))
        }

        Column {
          visible: root.mouseFeature("thumbwheel") && root.cfg("thumbwheel.mode", "scroll") === "actions"
          width: parent.width
          spacing: Style.spacing.sm

          ActionPicker {
            width: parent.width
            label: strings.t("thumb.actions.left")
            ownerId: "thumb.left"
            action: Model.actionRef(root.cfg("thumbwheel.left", ({ id: "workspace_prev" })))
            options: root.actionOptions()
            onPicked: function(action) { root.setThumbAction("left", action) }
            onLockChanged: function(owner, locked) { root.setLock(owner, locked) }
          }

          ActionPicker {
            width: parent.width
            label: strings.t("thumb.actions.right")
            ownerId: "thumb.right"
            action: Model.actionRef(root.cfg("thumbwheel.right", ({ id: "workspace_next" })))
            options: root.actionOptions()
            onPicked: function(action) { root.setThumbAction("right", action) }
            onLockChanged: function(owner, locked) { root.setLock(owner, locked) }
          }

          Text {
            width: parent.width
            textFormat: Text.PlainText
            text: strings.t("thumb.actions.hint")
            color: root.faint
            font.family: root.fontFamily
            font.pixelSize: Style.font.caption
            wrapMode: Text.WordWrap
          }
        }
  }

  component ButtonsSection: Column {
    id: buttonsSection
    width: parent ? parent.width : implicitWidth
    spacing: Style.spacing.sm

        // BUTTONS
        PanelSectionHeader {
          width: parent.width
          text: strings.t("section.buttons")
          foreground: root.foreground
          fontFamily: root.fontFamily
        }

        Text {
          width: parent.width
          textFormat: Text.PlainText
          text: strings.t("buttons.hint")
          color: root.dim
          font.family: root.fontFamily
          font.pixelSize: Style.font.bodySmall
          wrapMode: Text.WordWrap
        }

        Toggle {
          visible: root.controlAvailable("gesture") && root.controlAvailable("actions_ring")
          width: parent.width
          label: strings.t("buttons.swap.title")
          description: strings.t("buttons.swap.desc")
          checked: root.cfg("swapGestureRing", false)
          foreground: root.foreground
          accent: root.accentColor
          fontFamily: root.fontFamily
          onClicked: root.setValue("swapGestureRing", !root.cfg("swapGestureRing", false))
        }

        Column {
          width: parent.width
          spacing: Style.space(4)

          Repeater {
            model: root.visibleMouseControls()

            delegate: ControlRow {
              required property var modelData
              width: parent.width
              glyph: root.controlGlyph(modelData.key)
              title: root.controlTitle(modelData.key)
              summary: root.controlSummary(modelData.key)
              selected: root.selectedControl === modelData.key
              foreground: root.foreground
              accent: root.accentColor
              fontFamily: root.fontFamily
              onClicked: {
                root.selectedControl = modelData.key
                keyCatcher.forceActiveFocus()
              }
            }
          }
        }
  }

  component EditorSection: Column {
    id: editorSection
    width: parent ? parent.width : implicitWidth
    spacing: Style.spacing.sm

    PanelSectionHeader {
      width: parent.width
      text: strings.t("section.editor")
      foreground: root.foreground
      fontFamily: root.fontFamily
    }

    Text {
      visible: root.controls.length === 0
      width: parent.width
      textFormat: Text.PlainText
      text: strings.t("buttons.choose")
      color: root.dim
      font.family: root.fontFamily
      font.pixelSize: Style.font.bodySmall
      wrapMode: Text.WordWrap
    }

    Column {
      width: parent.width
      spacing: Style.spacing.sm
      visible: root.controls.length > 0

            Row {
              width: parent.width
              spacing: Style.spacing.sm

              Text {
                textFormat: Text.PlainText
                text: root.controlGlyph(root.selectedControl)
                color: root.foreground
                font.family: root.fontFamily
                font.pixelSize: Style.font.icon
                width: Style.space(24)
                horizontalAlignment: Text.AlignHCenter
                anchors.verticalCenter: parent.verticalCenter
              }

              Column {
                width: parent.width - Style.space(24) - parent.spacing
                spacing: Style.space(1)
                anchors.verticalCenter: parent.verticalCenter

                Text {
                  textFormat: Text.PlainText
                  text: strings.t("buttons.editing") + " · " + root.controlTitle(root.selectedControl).toUpperCase()
                  color: root.dim
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.caption
                  font.bold: true
                  font.letterSpacing: 1.1
                  elide: Text.ElideRight
                  width: parent.width
                }

                Text {
                  textFormat: Text.PlainText
                  text: root.controlDescription(root.selectedControl)
                  color: root.foreground
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.bodySmall
                  wrapMode: Text.WordWrap
                  width: parent.width
                }
              }
            }

            Text {
              width: parent.width
              textFormat: Text.PlainText
              text: strings.t("mode.label")
              color: root.dim
              font.family: root.fontFamily
              font.pixelSize: Style.font.caption
              font.bold: true
            }

            ButtonGroup {
              options: [
                { value: "native", label: strings.t("mode.native") },
                { value: "single", label: strings.t("mode.single") },
                { value: "gestures", label: strings.t("mode.gestures") }
              ]
              value: root.selectedMode()
              foreground: root.foreground
              background: root.background
              accent: root.accentColor
              fontFamily: root.fontFamily
              onChanged: function(value) { root.setButtonMode(root.selectedControl, value) }
            }

            // Single action
            ActionPicker {
              visible: root.selectedMode() === "single"
              width: parent.width
              label: strings.t("button.single.action")
              ownerId: "single." + root.selectedControl
              action: root.singleAction(root.selectedControl)
              options: root.actionOptions()
              onPicked: function(action) { root.setSingleAction(root.selectedControl, action) }
              onLockChanged: function(owner, locked) { root.setLock(owner, locked) }
            }

            // Gesture map
            Column {
              visible: root.selectedMode() === "gestures"
              width: parent.width
              spacing: Style.spacing.sm

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: strings.t("button.gesture.map")
                color: root.dim
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                font.bold: true
              }

              Grid {
                id: gestureGrid
                width: parent.width
                columns: width >= Style.space(760) ? 3 : 2
                columnSpacing: Style.spacing.sm
                rowSpacing: Style.spacing.sm

                Repeater {
                  model: root.gestureKeys

                  delegate: ActionPicker {
                    required property string modelData
                    width: (gestureGrid.width - gestureGrid.columnSpacing * (gestureGrid.columns - 1)) / gestureGrid.columns
                    label: root.gestureLabel(modelData)
                    ownerId: "gesture." + root.selectedControl + "." + modelData
                    action: root.gestureAction(root.selectedControl, modelData)
                    options: root.actionOptions()
                    onPicked: function(action) { root.setGestureAction(root.selectedControl, modelData, action) }
                    onLockChanged: function(owner, locked) { root.setLock(owner, locked) }
                  }
                }
              }

              Row {
                width: parent.width
                spacing: Style.spacing.sm

                Button {
                  id: workspacePresetButton
                  text: strings.t("quick.workspaceGesturePreset")
                  bordered: true
                  focusable: false
                  foreground: root.foreground
                  background: root.background
                  accent: root.accentColor
                  fontFamily: root.fontFamily
                  fontSize: Style.font.bodySmall
                  tooltipText: strings.t("quick.workspaceGesturePreset.tip")
                  onClicked: root.applyWorkspaceGesturePreset()
                }

                Text {
                  width: parent.width - workspacePresetButton.width - parent.spacing
                  textFormat: Text.PlainText
                  text: strings.t("quick.workspaceGesturePreset.hint")
                  color: root.faint
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.caption
                  wrapMode: Text.WordWrap
                  anchors.verticalCenter: parent.verticalCenter
                }
              }

              PanelSeparator { width: parent.width; foreground: root.foreground }

              PanelSectionHeader {
                width: parent.width
                text: strings.t("section.gestureFeel")
                foreground: root.foreground
                fontFamily: root.fontFamily
              }

              Row {
                width: parent.width
                spacing: Style.spacing.sm

                Text {
                  id: sensitivityLabel
                  textFormat: Text.PlainText
                  text: strings.t("gesture.sensitivity")
                  color: root.foreground
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.bodySmall
                  width: Style.space(104)
                  elide: Text.ElideRight
                  anchors.verticalCenter: parent.verticalCenter
                }

                ButtonGroup {
                  options: [
                    { value: "low", label: strings.t("gesture.sensitivity.low") },
                    { value: "medium", label: strings.t("gesture.sensitivity.medium") },
                    { value: "high", label: strings.t("gesture.sensitivity.high") }
                  ]
                  value: root.cfg("gestures.sensitivity", "medium")
                  foreground: root.foreground
                  background: root.background
                  accent: root.accentColor
                  fontFamily: root.fontFamily
                  fontSize: Style.font.bodySmall
                  onChanged: function(value) {
                    if (value !== root.cfg("gestures.sensitivity", "medium"))
                      root.setValue("gestures.sensitivity", value)
                  }
                }
              }

              Row {
                width: parent.width
                spacing: Style.spacing.sm

                Text {
                  id: holdLabel
                  textFormat: Text.PlainText
                  text: strings.t("gesture.holdDelay")
                  color: root.foreground
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.bodySmall
                  width: Style.space(104)
                  elide: Text.ElideRight
                  anchors.verticalCenter: parent.verticalCenter
                }

                PanelSlider {
                  id: holdSlider
                  width: parent.width - holdLabel.width - holdValue.width - parent.spacing * 2
                  anchors.verticalCenter: parent.verticalCenter
                  bar: root.bar
                  minimum: 250
                  maximum: 1500
                  step: 50
                  integer: true
                  value: root.cfg("gestures.holdMs", 500)
                  fillColor: root.foreground
                  knobColor: root.foreground
                  onReleased: function(value) {
                    var rounded = Math.round(value / 50) * 50
                    if (rounded !== root.cfg("gestures.holdMs", 500))
                      root.setValue("gestures.holdMs", rounded)
                  }
                }

                Text {
                  id: holdValue
                  textFormat: Text.PlainText
                  text: strings.t("gesture.holdDelay.value").arg(Commons.I18n.formatNumber(Math.round(holdSlider.liveValue)))
                  color: root.dim
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.caption
                  width: Style.space(58)
                  horizontalAlignment: Text.AlignRight
                  anchors.verticalCenter: parent.verticalCenter
                }
              }

              Toggle {
                width: parent.width
                label: strings.t("gesture.haptics.title")
                description: strings.t("gesture.haptics.desc")
                checked: root.cfg("gestures.haptics", true)
                foreground: root.foreground
                accent: root.accentColor
                fontFamily: root.fontFamily
                onClicked: root.setValue("gestures.haptics", !root.cfg("gestures.haptics", true))
              }

              Toggle {
                width: parent.width
                label: strings.t("gesture.guide.title")
                description: strings.t("gesture.guide.desc")
                checked: root.cfg("gestures.guide", true)
                foreground: root.foreground
                accent: root.accentColor
                fontFamily: root.fontFamily
                onClicked: root.setValue("gestures.guide", !root.cfg("gestures.guide", true))
              }

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: strings.t("gesture.hint")
                color: root.faint
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.WordWrap
              }
            }
    }
  }

  component StatusChip: BorderSurface {
    id: chip

    property string label: ""
    property string stateText: ""
    property bool active: false
    property color foreground: root.foreground
    property color accent: root.accentColor
    property string fontFamily: root.fontFamily

    implicitWidth: chipRow.implicitWidth + Style.space(20)
    implicitHeight: Style.space(27)
    radius: Style.cornerRadius
    color: active ? Style.selectedFillFor(foreground, accent) : "transparent"
    borderSpec: Border.controlSpec(active ? "selected" : "normal", foreground, accent)

    Row {
      id: chipRow
      anchors.centerIn: parent
      spacing: Style.space(6)

      Text {
        textFormat: Text.PlainText
        text: chip.label
        color: chip.active ? chip.foreground : Qt.darker(chip.foreground, 1.5)
        font.family: chip.fontFamily
        font.pixelSize: Style.font.caption
        font.bold: chip.active
      }

      Text {
        textFormat: Text.PlainText
        text: chip.stateText
        color: chip.active ? chip.foreground : Qt.darker(chip.foreground, 1.75)
        font.family: chip.fontFamily
        font.pixelSize: Style.font.caption
        font.bold: chip.active
      }
    }
  }

  component KeyboardSettingsSection: Column {
    id: keyboardSettings
    width: parent ? parent.width : implicitWidth
    spacing: Style.spacing.sm

    PanelSectionHeader {
      width: parent.width
      text: strings.t("section.keyboard")
      foreground: root.foreground
      fontFamily: root.fontFamily
    }

    Flow {
      visible: root.selectedKeyboard() !== null
      width: parent.width
      spacing: Style.spacing.xs

      StatusChip {
        visible: root.lockChipAvailable("capsLock")
        label: strings.t("lock.caps")
        stateText: strings.t(root.lockActive("capsLock") ? "lock.on" : "lock.off")
        active: root.lockActive("capsLock")
        foreground: root.foreground
        accent: root.accentColor
        fontFamily: root.fontFamily
      }

      StatusChip {
        visible: root.lockChipAvailable("scrollLock")
        label: strings.t("lock.scroll")
        stateText: strings.t(root.lockActive("scrollLock") ? "lock.on" : "lock.off")
        active: root.lockActive("scrollLock")
        foreground: root.foreground
        accent: root.accentColor
        fontFamily: root.fontFamily
      }

      StatusChip {
        visible: root.lockChipAvailable("numLock")
        label: strings.t("lock.num")
        stateText: strings.t(root.lockActive("numLock") ? "lock.on" : "lock.off")
        active: root.lockActive("numLock")
        foreground: root.foreground
        accent: root.accentColor
        fontFamily: root.fontFamily
      }

      StatusChip {
        visible: root.fnLockAvailable()
        label: strings.t("lock.fn")
        stateText: strings.t(root.effFnLock() ? "lock.on" : "lock.off")
        active: root.effFnLock()
        foreground: root.foreground
        accent: root.accentColor
        fontFamily: root.fontFamily
      }
    }

    BorderSurface {
      visible: root.selectedKeyboard() === null
      width: parent.width
      implicitHeight: offlineColumn.implicitHeight + Style.space(24)
      color: Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.035)
      borderSpec: Border.controlSpec("normal", root.foreground, root.accentColor)
      radius: Style.cornerRadius

      Column {
        id: offlineColumn
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.margins: Style.space(12)
        spacing: Style.spacing.xs

        Row {
          spacing: Style.spacing.xs
          width: parent.width

          Text {
            textFormat: Text.PlainText
            text: Model.GLYPH.info
            color: root.foreground
            font.family: root.fontFamily
            font.pixelSize: Style.font.subtitle
            anchors.verticalCenter: parent.verticalCenter
          }

          Text {
            textFormat: Text.PlainText
            text: strings.t("keyboard.offline.title")
            color: root.foreground
            font.family: root.fontFamily
            font.pixelSize: Style.font.subtitle
            font.bold: true
            width: parent.width - Style.space(26)
            elide: Text.ElideRight
            anchors.verticalCenter: parent.verticalCenter
          }
        }

        Text {
          width: parent.width
          textFormat: Text.PlainText
          text: strings.t("keyboard.offline.body")
          color: Qt.darker(root.foreground, 1.35)
          font.family: root.fontFamily
          font.pixelSize: Style.font.bodySmall
          wrapMode: Text.WordWrap
        }
      }
    }

    Column {
      visible: root.backlightAvailable()
      width: parent.width
      spacing: Style.spacing.sm

      PanelSectionHeader {
        width: parent.width
        text: strings.t("section.backlight")
        foreground: root.foreground
        fontFamily: root.fontFamily
      }

      Toggle {
        width: parent.width
        label: strings.t("backlight.enabled.title")
        description: strings.t("backlight.enabled.desc")
        checked: root.effBacklightEnabled()
        foreground: root.foreground
        accent: root.accentColor
        fontFamily: root.fontFamily
        onClicked: root.setBacklightEnabled(!root.effBacklightEnabled())
      }

      Column {
        visible: root.effBacklightEnabled() && root.autoSupported() && root.manualSelectable()
        width: parent.width
        spacing: Style.spacing.xs

        Text {
          width: parent.width
          textFormat: Text.PlainText
          text: strings.t("backlight.mode.label")
          color: root.dim
          font.family: root.fontFamily
          font.pixelSize: Style.font.caption
          font.bold: true
        }

        ButtonGroup {
          options: [
            { value: "auto", label: strings.t("backlight.mode.auto") },
            { value: "manual", label: strings.t("backlight.mode.manual") }
          ]
          value: root.effBacklightMode()
          enabled: root.effBacklightEnabled()
          foreground: root.foreground
          background: root.background
          accent: root.accentColor
          fontFamily: root.fontFamily
          onChanged: function(value) {
            if (value !== root.effBacklightMode())
              root.setBacklightMode(value)
          }
        }
      }

      Row {
        visible: root.effBacklightEnabled() && root.backlightMaxLevel() > 0
        width: parent.width
        spacing: Style.spacing.sm

        Text {
          id: brightnessLabel
          textFormat: Text.PlainText
          text: strings.t("backlight.brightness")
          color: root.foreground
          font.family: root.fontFamily
          font.pixelSize: Style.font.bodySmall
          width: Style.space(110)
          elide: Text.ElideRight
          anchors.verticalCenter: parent.verticalCenter
        }

        PanelSlider {
          id: brightnessSlider
          width: parent.width - brightnessLabel.width - brightnessValue.width - parent.spacing * 2
          anchors.verticalCenter: parent.verticalCenter
          bar: root.bar
          minimum: 0
          maximum: Math.max(1, root.backlightMaxLevel())
          step: 1
          integer: true
          tickCount: root.backlightMaxLevel() + 1
          value: root.effBacklightLevel()
          enabled: root.effBacklightEnabled()
          fillColor: root.foreground
          knobColor: root.foreground
          onReleased: function(value) {
            var rounded = Math.round(value)
            if (rounded !== root.effBacklightLevel())
              root.setBacklightLevel(rounded)
          }
        }

        Text {
          id: brightnessValue
          textFormat: Text.PlainText
          text: strings.t("backlight.levelValue")
            .arg(Commons.I18n.formatNumber(Math.round(brightnessSlider.liveValue) + 1))
            .arg(Commons.I18n.formatNumber(root.backlightMaxLevel() + 1))
          color: root.dim
          font.family: root.fontFamily
          font.pixelSize: Style.font.caption
          width: Style.space(58)
          horizontalAlignment: Text.AlignRight
          anchors.verticalCenter: parent.verticalCenter
        }
      }

      Text {
        visible: root.effBacklightEnabled() && root.backlightMaxLevel() > 0
        width: parent.width
        textFormat: Text.PlainText
        text: root.effBacklightMode() === "manual"
          ? strings.t("backlight.hint.manual")
          : strings.t("backlight.hint.auto")
        color: root.dim
        font.family: root.fontFamily
        font.pixelSize: Style.font.caption
        wrapMode: Text.WordWrap
      }

      Toggle {
        visible: root.batterySaveSupported()
        width: parent.width
        label: strings.t("backlight.batterySave.title")
        description: strings.t("backlight.batterySave.desc")
        checked: root.effBatterySave()
        foreground: root.foreground
        accent: root.accentColor
        fontFamily: root.fontFamily
        onClicked: root.setBatterySave(!root.effBatterySave())
      }

      Text {
        width: parent.width
        textFormat: Text.PlainText
        text: strings.t("backlight.hint")
        color: root.faint
        font.family: root.fontFamily
        font.pixelSize: Style.font.caption
        wrapMode: Text.WordWrap
      }
    }

    PanelSeparator {
      visible: root.backlightAvailable() && root.fnLockAvailable()
      width: parent.width
      foreground: root.foreground
    }

    Column {
      visible: root.fnLockAvailable()
      width: parent.width
      spacing: Style.spacing.sm

      PanelSectionHeader {
        width: parent.width
        text: strings.t("section.fnLock")
        foreground: root.foreground
        fontFamily: root.fontFamily
      }

      Toggle {
        width: parent.width
        label: strings.t("fnLock.title")
        description: strings.t("fnLock.desc")
        checked: root.effFnLock()
        foreground: root.foreground
        accent: root.accentColor
        fontFamily: root.fontFamily
        onClicked: root.setFnLockValue(!root.effFnLock())
      }
    }

    PanelSeparator {
      visible: root.platformAvailable() && (root.backlightAvailable() || root.fnLockAvailable())
      width: parent.width
      foreground: root.foreground
    }

    Column {
      visible: root.platformAvailable()
      width: parent.width
      spacing: Style.spacing.sm

      PanelSectionHeader {
        width: parent.width
        text: strings.t("section.keyboardMode")
        foreground: root.foreground
        fontFamily: root.fontFamily
      }

      Text {
        width: parent.width
        textFormat: Text.PlainText
        text: strings.t("keyboardMode.live").arg(root.platformLiveLabel())
        color: root.foreground
        font.family: root.fontFamily
        font.pixelSize: Style.font.bodySmall
        wrapMode: Text.WordWrap
      }

      ButtonGroup {
        options: root.keyboardModeOptions()
        value: root.effectiveOsMode()
        enabled: root.platformCanSet()
        foreground: root.foreground
        background: root.background
        accent: root.accentColor
        fontFamily: root.fontFamily
        fontSize: Style.font.bodySmall
        onChanged: function(value) {
          if (value !== root.effectiveOsMode())
            root.setOsMode(value)
        }
      }

      Text {
        width: parent.width
        textFormat: Text.PlainText
        text: root.platformCanSet()
          ? strings.t("keyboardMode.hint")
          : strings.t("keyboardMode.readOnly")
        color: root.faint
        font.family: root.fontFamily
        font.pixelSize: Style.font.caption
        wrapMode: Text.WordWrap
      }
    }

    Text {
      visible: root.selectedKeyboard() !== null && !root.backlightAvailable() && !root.fnLockAvailable() && !root.platformAvailable()
      width: parent.width
      textFormat: Text.PlainText
      text: strings.t("keyboard.noSettings")
      color: root.dim
      font.family: root.fontFamily
      font.pixelSize: Style.font.bodySmall
      wrapMode: Text.WordWrap
    }

    Text {
      width: parent.width
      textFormat: Text.PlainText
      text: strings.t("keyboard.modelHint")
      color: root.faint
      font.family: root.fontFamily
      font.pixelSize: Style.font.caption
      wrapMode: Text.WordWrap
    }
  }

  component KeyboardKeysSection: Column {
    id: keyboardKeys
    width: parent ? parent.width : implicitWidth
    spacing: Style.spacing.sm

    PanelSectionHeader {
      width: parent.width
      text: strings.t("section.keys")
      foreground: root.foreground
      fontFamily: root.fontFamily
    }

    Text {
      width: parent.width
      textFormat: Text.PlainText
      text: strings.t("keys.hint")
      color: root.dim
      font.family: root.fontFamily
      font.pixelSize: Style.font.bodySmall
      wrapMode: Text.WordWrap
    }

    Text {
      visible: root.selectedKeyboard() === null
      width: parent.width
      textFormat: Text.PlainText
      text: strings.t("keys.offline")
      color: root.faint
      font.family: root.fontFamily
      font.pixelSize: Style.font.bodySmall
      wrapMode: Text.WordWrap
    }

    Column {
      visible: root.selectedKeyboard() !== null
      width: parent.width
      spacing: Style.spacing.sm

      Toggle {
        visible: root.keyboardHasStandardKeys()
        width: parent.width
        label: strings.t("keys.showAll.title")
        description: strings.t("keys.showAll.desc")
        checked: root.showAllKeys
        foreground: root.foreground
        accent: root.accentColor
        fontFamily: root.fontFamily
        onClicked: root.showAllKeys = !root.showAllKeys
      }

      Text {
        visible: root.visibleKeyboardKeys().length === 0
        width: parent.width
        textFormat: Text.PlainText
        text: strings.t("keys.none")
        color: root.faint
        font.family: root.fontFamily
        font.pixelSize: Style.font.bodySmall
        wrapMode: Text.WordWrap
      }

      Column {
        visible: root.visibleKeyboardKeys().length > 0
        width: parent.width
        spacing: Style.space(4)

        Repeater {
          model: root.visibleKeyboardKeys()

          delegate: ControlRow {
            required property var modelData
            width: parent.width
            glyph: root.keyGlyphFor(modelData)
            title: root.keyLabelFor(modelData)
            summary: root.keySummaryFor(modelData.cid)
            selected: root.normalizedSelectedKey() === modelData.cid
            foreground: root.foreground
            accent: root.accentColor
            fontFamily: root.fontFamily
            onClicked: root.selectedKey = modelData.cid
          }
        }
      }

    }
  }

  component KeyboardKeyEditorSection: Column {
    id: keyboardKeyEditor
    width: parent ? parent.width : implicitWidth
    spacing: Style.spacing.sm

    PanelSectionHeader {
      width: parent.width
      text: strings.t("section.keyAction")
      foreground: root.foreground
      fontFamily: root.fontFamily
    }

    Text {
      visible: root.selectedKeyboard() === null
      width: parent.width
      textFormat: Text.PlainText
      text: strings.t("keys.offline")
      color: root.faint
      font.family: root.fontFamily
      font.pixelSize: Style.font.bodySmall
      wrapMode: Text.WordWrap
    }

    Column {
      visible: root.visibleKeyboardKeys().length > 0
      width: parent.width
      spacing: Style.spacing.sm

      Row {
        width: parent.width
        spacing: Style.spacing.sm

        Text {
          textFormat: Text.PlainText
          text: root.keyGlyphFor(root.currentKeyboardKey())
          color: root.foreground
          font.family: root.fontFamily
          font.pixelSize: Style.font.icon
          width: Style.space(24)
          horizontalAlignment: Text.AlignHCenter
          anchors.verticalCenter: parent.verticalCenter
        }

        Column {
          width: parent.width - Style.space(24) - parent.spacing
          spacing: Style.space(1)
          anchors.verticalCenter: parent.verticalCenter

          Text {
            textFormat: Text.PlainText
            text: strings.t("keys.editing").arg(root.keyLabelFor(root.currentKeyboardKey()).toUpperCase())
            color: root.dim
            font.family: root.fontFamily
            font.pixelSize: Style.font.caption
            font.bold: true
            font.letterSpacing: 1.1
            elide: Text.ElideRight
            width: parent.width
          }

          Text {
            textFormat: Text.PlainText
            text: strings.t("keys.editorHint")
            color: root.foreground
            font.family: root.fontFamily
            font.pixelSize: Style.font.bodySmall
            wrapMode: Text.WordWrap
            width: parent.width
          }
        }
      }

      ActionPicker {
        width: parent.width
        label: strings.t("button.single.action")
        ownerId: "key." + root.normalizedSelectedKey()
        action: root.keyEditorAction(root.normalizedSelectedKey())
        options: root.keyboardActionOptions()
        onPicked: function(action) {
          var cid = root.normalizedSelectedKey()
          if (cid === "") return
          if (action && action.id === "native") root.setKeyBinding(cid, null)
          else root.setKeyBinding(cid, action)
        }
        onLockChanged: function(owner, locked) { root.setLock(owner, locked) }
      }
    }
  }

  component FooterRow: Row {
    id: footerRow
    width: parent ? parent.width : implicitWidth
    spacing: Style.spacing.sm

    Text {
      textFormat: Text.PlainText
      text: root.writeError !== ""
        ? root.writeError
        : (root.busy ? strings.t("footer.saving") : strings.t("footer.saved"))
      color: root.writeError !== "" ? root.urgentColor : root.faint
      font.family: root.fontFamily
      font.pixelSize: Style.font.caption
      elide: Text.ElideRight
      width: parent.width - resetButton.width - parent.spacing
      anchors.verticalCenter: parent.verticalCenter
    }

    PanelActionButton {
      id: resetButton
      iconText: Model.GLYPH.restore
      bordered: true
      tooltipText: strings.t("footer.reset")
      foreground: root.foreground
      fontFamily: root.fontFamily
      onClicked: {
        resetDialog.selectedIndex = 1
        root.resetConfirmOpen = true
      }
    }
  }

  // ------------------------------------------------------------- data access

  function cfg(path, fallback) {
    var cursor = root.config
    var parts = String(path).split(".")
    for (var i = 0; i < parts.length; i++) {
      if (cursor === null || typeof cursor !== "object" || !(parts[i] in cursor))
        return fallback
      cursor = cursor[parts[i]]
    }
    return cursor === undefined || cursor === null ? fallback : cursor
  }

  function mapping(key) {
    var value = root.cfg("buttons." + key, null)
    return value && typeof value === "object" && !Array.isArray(value) ? value : ({ mode: "native" })
  }

  function mappingMode(key) {
    return Model.oneOf(root.mapping(key).mode, ["native", "single", "gestures"], "native")
  }

  function singleAction(key) {
    return Model.actionRef(root.mapping(key).action)
  }

  function gestureMap(key) {
    var raw = root.mapping(key).map
    var out = {}
    for (var i = 0; i < root.gestureKeys.length; i++) {
      var gesture = root.gestureKeys[i]
      out[gesture] = Model.actionRef(raw && typeof raw === "object" ? raw[gesture] : null)
    }
    return out
  }

  function gestureAction(key, gesture) {
    return root.gestureMap(key)[gesture] || ({ id: "none" })
  }

  function controlGlyph(key) {
    return Model.CONTROL_GLYPHS[key] || Model.GLYPH.mouse
  }

  function controlTitle(key) {
    return strings.t("control." + key)
  }

  function controlDescription(key) {
    return strings.t("control." + key + ".desc")
  }

  function gestureLabel(key) {
    return strings.t("gesture." + key)
  }

  function actionLabel(action) {
    var ref = Model.actionRef(action)
    if (ref.id === "custom")
      return strings.t("summary.custom").arg(Model.safeText(ref.command, 34))
    return strings.t("action." + ref.id)
  }

  function actionOptions() {
    var list = []
    for (var i = 0; i < root.actions.length; i++) {
      var item = root.actions[i]
      list.push({
        value: item.id,
        label: strings.t("action." + item.id),
        description: strings.t("action." + item.id + ".desc")
      })
    }
    return list
  }

  function controlSummary(key) {
    var mode = root.mappingMode(key)
    if (mode === "native") return strings.t("summary.native")
    if (mode === "single") {
      var action = root.singleAction(key)
      if (action.id === "none") return strings.t("summary.none")
      return strings.t("summary.single").arg(root.actionLabel(action))
    }
    var map = root.gestureMap(key)
    return strings.t("summary.gestures")
      .arg(root.actionLabel(map.tap))
      .arg(root.actionLabel(map.left))
      .arg(root.actionLabel(map.right))
  }

  function selectedMode() {
    return root.mappingMode(root.selectedControl)
  }

  // ------------------------------------------------------------- devices

  function selectedDevice() {
    var devices = (root.deviceState && root.deviceState.devices) ? root.deviceState.devices : []
    for (var i = 0; i < devices.length; i++) {
      if (devices[i].id === root.selectedDeviceId) return devices[i]
    }
    return null
  }

  function selectedKeyboard() {
    var device = root.selectedDevice()
    return device && device.kind === "keyboard" ? device : null
  }

  function selectedIsMouse() {
    var device = root.selectedDevice()
    if (device) return device.kind === "mouse"
    return String(root.selectedDeviceId).indexOf("keyboard:") !== 0
  }

  function syncSelectedDevice() {
    var devices = (root.deviceState && root.deviceState.devices) ? root.deviceState.devices : []
    var ids = []
    var firstMouse = ""
    var firstKeyboard = ""
    for (var i = 0; i < devices.length; i++) {
      ids.push(devices[i].id)
      if (devices[i].kind === "keyboard" && firstKeyboard === "") firstKeyboard = devices[i].id
      if (devices[i].kind === "mouse" && firstMouse === "") firstMouse = devices[i].id
    }
    var id = String(root.selectedDeviceId || "")
    if (id === "") {
      root.selectedDeviceId = firstMouse || firstKeyboard || "mouse:placeholder"
      return
    }
    if (ids.indexOf(id) !== -1) return
    if (id.indexOf("keyboard:") === 0)
      root.selectedDeviceId = firstKeyboard || "keyboard:placeholder"
    else if (id.indexOf("mouse:") === 0)
      root.selectedDeviceId = firstMouse || "mouse:placeholder"
    else
      root.selectedDeviceId = firstMouse || firstKeyboard || "mouse:placeholder"
  }

  function selectDevice(id) {
    root.selectedDeviceId = String(id)
    root.selectedKey = ""
    root.showAllKeys = false
    root.syncSelectedControl()
  }

  function mouseControlsForDevice() {
    var device = root.selectedDevice()
    if (device && device.kind === "mouse" && Array.isArray(device.controls) && device.controls.length > 0)
      return device.controls
    return null
  }

  function controlAvailable(key) {
    var controls = root.mouseControlsForDevice()
    if (controls === null) return true
    for (var i = 0; i < controls.length; i++) {
      if (controls[i].key === key)
        return controls[i].available !== false && controls[i].divertable !== false
    }
    return false
  }

  function mouseFeature(name) {
    var device = root.selectedDevice()
    if (device && device.kind === "mouse" && device.features && typeof device.features === "object" && (name in device.features))
      return !!device.features[name]
    return true
  }

  function visibleMouseControls() {
    var list = []
    for (var i = 0; i < root.controls.length; i++) {
      if (root.controlAvailable(root.controls[i].key)) list.push(root.controls[i])
    }
    return list
  }

  function syncSelectedControl() {
    var list = root.visibleMouseControls()
    if (list.length === 0) return
    for (var i = 0; i < list.length; i++) {
      if (list[i].key === root.selectedControl) return
    }
    root.selectedControl = list[0].key
  }

  function devicePills() {
    var devices = (root.deviceState && root.deviceState.devices) ? root.deviceState.devices : []
    var mice = []
    var keyboards = []
    for (var i = 0; i < devices.length; i++) {
      var device = devices[i]
      var label = Model.safeText(device.name, 36)
        || strings.t(device.kind === "keyboard" ? "device.keyboardShort" : "app.name")
      if (device.battery !== null)
        label += " · " + Commons.I18n.formatNumber(device.battery) + "%"
      if (device.charging)
        label += " " + Model.GLYPH.charging
      if (device.kind === "keyboard" && device.formFactor !== "")
        label += " · " + strings.t("device." + device.formFactor)
      var pill = {
        id: device.id,
        label: label,
        glyph: device.kind === "keyboard" ? Model.GLYPH.keyboard : Model.GLYPH.mouse,
        selected: root.selectedDeviceId === device.id
      }
      if (device.kind === "keyboard") keyboards.push(pill)
      else mice.push(pill)
    }
    if (mice.length === 0) {
      mice.push({
        id: "mouse:placeholder",
        label: strings.t("device.mousePlaceholder"),
        glyph: Model.GLYPH.mouse,
        selected: root.selectedDeviceId === "mouse:placeholder"
      })
    }
    if (keyboards.length === 0) {
      keyboards.push({
        id: "keyboard:placeholder",
        label: strings.t("device.mxKeysPlaceholder"),
        glyph: Model.GLYPH.keyboard,
        selected: root.selectedDeviceId === "keyboard:placeholder"
      })
    }
    return mice.concat(keyboards)
  }

  function heroTitle() {
    var device = root.selectedDevice()
    if (device && device.name !== "") return device.name
    return root.selectedIsMouse() ? strings.t("app.name") : strings.t("device.mxKeysTitle")
  }

  function heroDetail() {
    var device = root.selectedDevice()
    if (!device) return ""
    if (device.kind === "keyboard") {
      if (device.formFactor === "compact") return strings.t("device.compact")
      if (device.formFactor === "full") return strings.t("device.full")
      return ""
    }
    if (device.battery === null) return ""
    return Commons.I18n.formatNumber(device.battery) + "%"
  }

  function heroMeta() {
    var state = root.deviceState
    var device = root.selectedDevice()
    if (!state.daemon) return strings.t("hero.meta.starting")
    if (state.permission === "denied") return strings.t("hero.meta.permission")
    if (state.permission === "missing") return strings.t("hero.meta.missing")
    if (device) {
      var parts = [
        strings.t("hero.connected"),
        strings.t("connection." + Model.oneOf(device.connection, ["receiver", "direct"], "receiver"))
      ]
      if (device.battery !== null) parts.push(Commons.I18n.formatNumber(device.battery) + "%")
      if (device.charging) parts.push(strings.t("hero.charging"))
      if (device.kind === "keyboard" && device.platform
          && (device.platform.mode === "windows" || device.platform.mode === "mac"))
        parts.push(strings.t("mode." + device.platform.mode))
      return parts.join(" · ")
    }
    return root.selectedIsMouse() ? strings.t("hero.meta.searching") : strings.t("hero.meta.keyboardOffline")
  }

  function setupKind() {
    var state = root.deviceState
    if (state.permission === "denied") return "permission"
    if (!state.daemon) return "starting"
    if (state.permission === "missing") return "missing"
    if (root.selectedIsMouse() && root.selectedDevice() === null) return "searching"
    return ""
  }

  function setupTitle() {
    var kind = root.setupKind()
    if (kind === "permission") return strings.t("setup.title.permission")
    if (kind === "missing") return strings.t("setup.title.missing")
    if (kind === "searching") return strings.t("setup.title.searching")
    return strings.t("setup.title.starting")
  }

  function setupBody() {
    var kind = root.setupKind()
    if (kind === "permission") return strings.t("setup.body.permission")
    if (kind === "missing") return strings.t("setup.body.missing")
    if (kind === "searching") return strings.t("setup.body.searching")
    return strings.t("setup.body.starting")
  }

  // ------------------------------------------------------------- keyboard

  function backlightInfo() {
    var keyboard = root.selectedKeyboard()
    return keyboard && keyboard.backlight ? keyboard.backlight : null
  }

  function backlightAvailable() {
    return root.backlightInfo() !== null
  }

  function effBacklightEnabled() {
    var override = root.cfg("keyboard.backlight.enabled", null)
    if (override !== null) return !!override
    var live = root.backlightInfo()
    return !!(live && live.enabled)
  }

  function effBacklightMode() {
    var override = root.cfg("keyboard.backlight.mode", null)
    if (override !== null) return override
    var live = root.backlightInfo()
    return live ? live.mode : "auto"
  }

  function effBacklightLevel() {
    var override = root.cfg("keyboard.backlight.level", null)
    if (override !== null) return Number(override)
    var live = root.backlightInfo()
    return live ? live.level : 0
  }

  function backlightMaxLevel() {
    var live = root.backlightInfo()
    return live ? live.maxLevel : 0
  }

  function effBatterySave() {
    var override = root.cfg("keyboard.backlight.batterySave", null)
    if (override !== null) return !!override
    var live = root.backlightInfo()
    return !!(live && live.batterySave)
  }

  function autoSupported() {
    var live = root.backlightInfo()
    return !!(live && live.autoSupported)
  }

  function manualSelectable() {
    var live = root.backlightInfo()
    return !!(live && live.manualSelectable)
  }

  function batterySaveSupported() {
    var live = root.backlightInfo()
    return !!(live && live.batterySaveSupported)
  }

  function setBacklightEnabled(value) { root.setValue("keyboard.backlight.enabled", !!value) }
  function setBacklightMode(value) { root.setValue("keyboard.backlight.mode", String(value)) }
  function setBacklightLevel(value) {
    var level = Math.max(0, Math.min(15, Math.round(value)))
    // Dragging the brightness control is an explicit request for manual
    // brightness; leave Automatic mode if it is active so the level takes
    // effect immediately.
    if (root.effBacklightMode() !== "manual")
      root.setValue("keyboard.backlight.mode", "manual")
    root.setValue("keyboard.backlight.level", level)
  }
  function setBatterySave(value) { root.setValue("keyboard.backlight.batterySave", !!value) }

  function fnLockAvailable() {
    var keyboard = root.selectedKeyboard()
    return !!(keyboard && keyboard.fnLock && keyboard.fnLock.supported)
  }

  function effFnLock() {
    var override = root.cfg("keyboard.fnLock", null)
    if (override !== null) return !!override
    var keyboard = root.selectedKeyboard()
    return !!(keyboard && keyboard.fnLock && keyboard.fnLock.fnLock)
  }

  function setFnLockValue(value) { root.setValue("keyboard.fnLock", !!value) }

  function lockInfo() {
    var keyboard = root.selectedKeyboard()
    return keyboard && keyboard.locks && keyboard.locks.supported ? keyboard.locks : null
  }

  function lockChipAvailable(which) {
    var locks = root.lockInfo()
    if (!locks) return false
    if (which === "numLock") {
      // Num Lock only makes sense on a full-size keyboard with a numpad.
      var keyboard = root.selectedKeyboard()
      return !!(keyboard && keyboard.formFactor === "full")
    }
    return true
  }

  function lockActive(which) {
    var locks = root.lockInfo()
    return !!(locks && locks[which])
  }

  function platformInfo() {
    var keyboard = root.selectedKeyboard()
    return keyboard && keyboard.platform ? keyboard.platform : null
  }

  function platformAvailable() {
    return root.platformInfo() !== null
  }

  function platformCanSet() {
    var platform = root.platformInfo()
    return !!(platform && platform.canSet)
  }

  function platformOffers(mode) {
    var platform = root.platformInfo()
    if (!platform || !Array.isArray(platform.options)) return false
    for (var i = 0; i < platform.options.length; i++) {
      if (platform.options[i].mode === mode) return true
    }
    return false
  }

  function keyboardModeOptions() {
    var list = []
    if (root.platformOffers("windows"))
      list.push({ value: "windows", label: strings.t("mode.windows") })
    if (root.platformOffers("mac"))
      list.push({ value: "mac", label: strings.t("mode.mac") })
    list.push({ value: "follow", label: strings.t("mode.follow") })
    return list
  }

  function effectiveOsMode() {
    if (!root.platformCanSet()) return "follow"
    var override = root.cfg("keyboard.osMode", null)
    if ((override === "windows" || override === "mac") && root.platformOffers(override))
      return override
    return "follow"
  }

  function setOsMode(value) {
    if (!root.platformCanSet()) return
    root.setValue("keyboard.osMode", value === "follow" ? null : String(value))
  }

  function platformLiveLabel() {
    var platform = root.platformInfo()
    if (!platform) return strings.t("mode.unknown")
    if (platform.mode === "windows" || platform.mode === "mac")
      return strings.t("mode." + platform.mode)
    return strings.t("mode.unknown")
  }

  function selectedKeyboardKeys() {
    var keyboard = root.selectedKeyboard()
    return keyboard && Array.isArray(keyboard.keys) ? keyboard.keys : []
  }

  function keyboardHasStandardKeys() {
    var keys = root.selectedKeyboardKeys()
    for (var i = 0; i < keys.length; i++) {
      if (keys[i].group === "standard") return true
    }
    return false
  }

  function visibleKeyboardKeys() {
    var keys = root.selectedKeyboardKeys()
    var out = []
    for (var i = 0; i < keys.length; i++) {
      if (keys[i].group === "special" || root.showAllKeys) out.push(keys[i])
    }
    return out
  }

  function normalizedSelectedKey() {
    var keys = root.visibleKeyboardKeys()
    for (var i = 0; i < keys.length; i++) {
      if (keys[i].cid === root.selectedKey) return keys[i].cid
    }
    return keys.length > 0 ? keys[0].cid : ""
  }

  function currentKeyboardKey() {
    var keys = root.visibleKeyboardKeys()
    var cid = root.normalizedSelectedKey()
    for (var i = 0; i < keys.length; i++) {
      if (keys[i].cid === cid) return keys[i]
    }
    return ({ cid: "", group: "special", label: "" })
  }

  function keyLabelFor(key) {
    if (!key || !key.cid) return ""
    var info = Model.keyInfo(key.cid)
    if (info.key !== "") return strings.t(info.key)
    return Model.safeText(key.label, 48) || strings.t("key.generic").arg(Model.canonicalCid(key.cid))
  }

  function keyGlyphFor(key) {
    return (key && key.cid) ? Model.keyInfo(key.cid).glyph : Model.GLYPH.keyboard
  }

  function keyBinding(cid) {
    var key = Model.canonicalCid(cid)
    if (key === "") return null
    var bindings = root.cfg("keyboard.bindings", ({}))
    if (!bindings || typeof bindings !== "object") return null
    var binding = bindings[key]
    return binding && typeof binding === "object" ? binding : null
  }

  function keyEditorAction(cid) {
    var binding = root.keyBinding(cid)
    return binding ? Model.actionRef(binding) : ({ id: "native" })
  }

  function keySummaryFor(cid) {
    var binding = root.keyBinding(cid)
    if (!binding) return strings.t("summary.native")
    var action = Model.actionRef(binding)
    if (action.id === "none") return strings.t("summary.keySwallowed")
    return strings.t("summary.single").arg(root.actionLabel(action))
  }

  function setKeyBinding(cid, action) {
    var key = Model.canonicalCid(cid)
    if (key === "") return
    root.setValue("keyboard.bindings." + key, action === null ? null : action)
  }

  function keyboardActionOptions() {
    var options = [{
      value: "native",
      label: strings.t("action.native"),
      description: strings.t("action.native.desc")
    }]
    return options.concat(root.actionOptions())
  }

  // ------------------------------------------------------------ loading/saving

  function applySnapshot(text, code) {
    if (code !== 0) {
      root.loadError = Model.safeText(text, 140) || "helper failed"
      return false
    }
    var snapshot = Model.parseSnapshot(text)
    if (!snapshot.ok) {
      root.loadError = snapshot.error
      return false
    }
    root.config = snapshot.config
    root.actions = snapshot.actions
    root.controls = snapshot.controls
    root.gestureKeys = snapshot.gestureKeys
    root.paths = snapshot.paths
    root.loaded = true
    root.loadError = ""
    root.writeError = ""
    var stillThere = false
    for (var i = 0; i < root.controls.length; i++) {
      if (root.controls[i].key === root.selectedControl) stillThere = true
    }
    if (!stillThere && root.controls.length > 0) root.selectedControl = root.controls[0].key
    root.syncSelectedDevice()
    root.syncSelectedControl()
    return true
  }

  function refresh() {
    if (reloadProc.running) return
    reloadProc.command = [root.binPath, "snapshot"]
    reloadProc.running = true
  }

  function checkAgain() {
    if (rescanProc.running) return
    root.checking = true
    rescanProc.command = [root.binPath, "rescan", "--wait"]
    rescanProc.running = true
  }

  function setValue(path, value) {
    root.writeQueue.push({ path: String(path), valueJson: JSON.stringify(value) })
    root.pumpWrites()
  }

  function pumpWrites() {
    if (writeProc.running || root.writeQueue.length === 0) return
    var job = root.writeQueue.shift()
    writeProc.jobPath = job.path
    writeProc.command = [root.binPath, "set", job.path, job.valueJson]
    writeProc.running = true
  }

  function setThumbAction(side, action) {
    root.setValue("thumbwheel." + side, action)
  }

  function setButtonMode(control, mode) {
    if (mode === root.mappingMode(control)) return
    var current = root.mapping(control)
    var next = { mode: mode }
    if (mode === "single") {
      var action = current.action
      if (!action && current.map && current.map.tap) action = current.map.tap
      next.action = Model.actionRef(action || { id: "none" })
    } else if (mode === "gestures") {
      var map = Model.blankGestureMap(root.gestureKeys)
      if (current.map && typeof current.map === "object") {
        for (var i = 0; i < root.gestureKeys.length; i++) {
          var key = root.gestureKeys[i]
          if (current.map[key]) map[key] = Model.actionRef(current.map[key])
        }
      } else if (current.action) {
        map.tap = Model.actionRef(current.action)
      }
      next.map = map
    }
    root.setValue("buttons." + control, next)
  }

  function setSingleAction(control, action) {
    root.setValue("buttons." + control + ".action", action)
  }

  function setGestureAction(control, gesture, action) {
    root.setValue("buttons." + control + ".map." + gesture, action)
  }

  function applyWorkspaceGesturePreset() {
    var control = root.selectedControl
    if (root.mappingMode(control) !== "gestures") return
    root.setGestureAction(control, "left", { id: "workspace_prev" })
    root.setGestureAction(control, "right", { id: "workspace_next" })
  }

  function setLock(owner, locked) {
    var next = {}
    for (var key in root.lockOwners) next[key] = root.lockOwners[key]
    if (locked) next[owner] = true
    else delete next[owner]
    root.lockOwners = next
  }

  function clearLocks() {
    root.lockOwners = ({})
  }

  function scrollBy(steps) {
    var maxY = Math.max(0, scrollArea.contentHeight - scrollArea.height)
    scrollArea.contentY = Math.max(0, Math.min(maxY, scrollArea.contentY + steps * Style.space(72)))
  }

  function selectControl(key) {
    for (var i = 0; i < root.controls.length; i++) {
      if (root.controls[i].key === String(key) && root.controlAvailable(root.controls[i].key)) {
        root.selectedControl = root.controls[i].key
        return true
      }
    }
    return false
  }

  function startInstall() {
    if (root.installing) return
    root.installing = true
    root.setupNotice = ""
    installProc.command = [root.pkexecPath, root.binPath, "install-udev"]
    installProc.running = true
  }

  function confirmReset() {
    root.resetConfirmOpen = false
    if (resetProc.running) return
    resetProc.command = [root.binPath, "reset"]
    resetProc.running = true
  }

  // ----------------------------------------------------------- panel lifecycle

  function open() {
    root.controller.show()
    root.refresh()
    Qt.callLater(function() { if (root.opened) keyCatcher.forceActiveFocus() })
  }

  function close() {
    root.controller.hide()
    root.clearLocks()
    root.resetConfirmOpen = false
  }

  function switchPanel(direction) {
    if (root.bar && typeof root.bar.switchPanelFrom === "function")
      return root.bar.switchPanelFrom(root.barIdentity, direction)
    return false
  }

  Component.onCompleted: {
    root.syncSelectedDevice()
    root.refresh()
  }
  onDeviceStateChanged: {
    root.syncSelectedDevice()
    root.syncSelectedControl()
  }
  onSelectedDeviceIdChanged: root.syncSelectedControl()

  Translations {
    id: strings
    directory: Qt.resolvedUrl("i18n")
  }

  // ------------------------------------------------------------------- helpers

  Process {
    id: reloadProc
    property string outText: ""
    property string errText: ""
    stdout: StdioCollector { waitForEnd: true; onStreamFinished: reloadProc.outText = text }
    stderr: StdioCollector { waitForEnd: true; onStreamFinished: reloadProc.errText = text }
    onExited: function(code) {
      root.applySnapshot(code === 0 ? reloadProc.outText : reloadProc.errText, code)
      reloadProc.outText = ""
      reloadProc.errText = ""
    }
  }

  Process {
    id: writeProc
    property string jobPath: ""
    property string outText: ""
    property string errText: ""
    stdout: StdioCollector { waitForEnd: true; onStreamFinished: writeProc.outText = text }
    stderr: StdioCollector { waitForEnd: true; onStreamFinished: writeProc.errText = text }
    onExited: function(code) {
      if (code === 0) {
        root.applySnapshot(writeProc.outText, 0)
      } else {
        root.writeError = strings.t("write.error").arg(Model.safeText(writeProc.errText, 120) || "helper failed")
        // The UI should show what is actually stored after a rejected edit.
        reloadProc.command = [root.binPath, "snapshot"]
        if (!reloadProc.running) reloadProc.running = true
      }
      writeProc.outText = ""
      writeProc.errText = ""
      writeProc.jobPath = ""
      root.pumpWrites()
    }
  }

  Process {
    id: rescanProc
    property string outText: ""
    property string errText: ""
    stdout: StdioCollector { waitForEnd: true; onStreamFinished: rescanProc.outText = text }
    stderr: StdioCollector { waitForEnd: true; onStreamFinished: rescanProc.errText = text }
    onExited: function(code) {
      root.checking = false
      if (root.hostWidget && root.hostWidget.refresh) root.hostWidget.refresh()
      root.refresh()
      rescanProc.outText = ""
      rescanProc.errText = ""
    }
  }

  Process {
    id: resetProc
    property string outText: ""
    property string errText: ""
    stdout: StdioCollector { waitForEnd: true; onStreamFinished: resetProc.outText = text }
    stderr: StdioCollector { waitForEnd: true; onStreamFinished: resetProc.errText = text }
    onExited: function(code) {
      if (code === 0) {
        root.applySnapshot(resetProc.outText, 0)
      } else {
        root.writeError = strings.t("write.error").arg(Model.safeText(resetProc.errText, 120) || "helper failed")
      }
      resetProc.outText = ""
      resetProc.errText = ""
    }
  }

  Process {
    id: installProc
    property string outText: ""
    property string errText: ""
    stdout: StdioCollector { waitForEnd: true; onStreamFinished: installProc.outText = text }
    stderr: StdioCollector { waitForEnd: true; onStreamFinished: installProc.errText = text }
    onExited: function(code) {
      root.installing = false
      if (code === 0) {
        root.setupNotice = strings.t("setup.installed")
        root.refresh()
        refreshAfterInstall.restart()
      } else if (code === 126 || code === 127) {
        root.setupNotice = strings.t("setup.cancelled")
      } else {
        root.setupNotice = strings.t("setup.failed").arg(
          Model.safeText(installProc.errText || installProc.outText, 100) || strings.t("app.name"))
      }
      installProc.outText = ""
      installProc.errText = ""
    }
  }

  Timer {
    id: refreshAfterInstall
    interval: 1600
    onTriggered: root.refresh()
  }
  // ----------------------------------------------------------------------- UI

  readonly property real wideGap: Style.space(24)
  readonly property real wideColumnWidth: Math.max(0, Math.round((contentColumn.width - root.wideGap) / 2))
  readonly property real wideKeyboardOne: Math.round((contentColumn.width - root.wideGap * 2) * 0.35)
  readonly property real wideKeyboardTwo: Math.round((contentColumn.width - root.wideGap * 2) * 0.33)
  readonly property real wideKeyboardThree: Math.max(0, contentColumn.width - root.wideGap * 2 - root.wideKeyboardOne - root.wideKeyboardTwo)
  readonly property bool wideLayout: contentColumn.width >= Style.space(1040)

  KeyboardPanel {
    id: panel
    anchorItem: root.anchorItem
    owner: root.barIdentity
    bar: root.bar
    open: root.opened
    yielding: root.installing
    focusTarget: keyCatcher
    // A near-fullscreen dashboard: up to 1960 px wide, at least 760 px tall
    // when there is room, and capped by what the bar leaves available.
    // Smaller screens fall back to one scrolling column.
    contentWidth: panel.fittedContentWidth(Math.min(panel.availableCardWidth, Style.space(1960)))
    contentHeight: panel.fittedContentHeight(
      Math.max(contentColumn.implicitHeight + footerArea.implicitHeight + Style.spacing.sm, Style.space(760)),
      panel.availableCardHeight)

    PanelKeyCatcher {
      id: keyCatcher
      anchors.fill: parent
      blocked: root.lockedEditors > 0 || root.resetConfirmOpen
      onMoveRequested: function(dx, dy) { if (dy !== 0) root.scrollBy(dy) }
      onCloseRequested: root.close()
      onTabRequested: function(direction) { root.switchPanel(direction) }

      Flickable {
        id: scrollArea
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.bottom: footerArea.top
        anchors.bottomMargin: Style.spacing.sm
        contentWidth: width
        contentHeight: contentColumn.implicitHeight
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        interactive: true

        Column {
          id: contentColumn
          width: scrollArea.width
          spacing: Style.spacing.sm
          // ---------- Hero ----------
          PanelHero {
            width: parent.width
            title: root.heroTitle()
            meta: root.heroMeta()
            detail: root.heroDetail()
            foreground: root.foreground
            fontFamily: root.fontFamily
            iconComponent: Component {
              Text {
                text: root.selectedIsMouse() ? Model.GLYPH.mouse : Model.GLYPH.keyboard
                textFormat: Text.PlainText
                color: root.foreground
                font.family: root.fontFamily
                font.pixelSize: Style.font.display
              }
            }
          }

          // ---------- Device selector ----------
          Flow {
            visible: root.deviceState.daemon && (root.deviceState.devices.length > 0 || root.loaded)
            width: parent.width
            spacing: Style.spacing.xs

            Repeater {
              model: root.devicePills()

              delegate: Button {
                required property var modelData
                text: modelData.label
                iconText: modelData.glyph
                selected: modelData.selected
                bordered: true
                focusable: false
                foreground: root.foreground
                background: root.background
                accent: root.accentColor
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                onClicked: root.selectDevice(modelData.id)
              }
            }

            Button {
              text: root.checking ? strings.t("devices.checking") : strings.t("devices.checkAgain")
              iconText: Model.GLYPH.refresh
              bordered: true
              enabled: !root.checking
              focusable: false
              foreground: root.foreground
              background: root.background
              accent: root.accentColor
              fontFamily: root.fontFamily
              fontSize: Style.font.bodySmall
              onClicked: root.checkAgain()
            }
          }

          // ---------- Setup / status banner ----------
          BorderSurface {
            visible: root.setupKind() !== ""
            width: parent.width
            implicitHeight: bannerColumn.implicitHeight + Style.space(24)
            color: Qt.rgba(root.foreground.r, root.foreground.g, root.foreground.b, 0.035)
            borderSpec: Border.controlSpec("normal", root.foreground, root.accentColor)
            radius: Style.cornerRadius

            Column {
              id: bannerColumn
              anchors.left: parent.left
              anchors.right: parent.right
              anchors.top: parent.top
              anchors.margins: Style.space(12)
              spacing: Style.spacing.xs

              Row {
                spacing: Style.spacing.xs
                width: parent.width

                Text {
                  textFormat: Text.PlainText
                  text: root.setupKind() === "permission" || root.setupKind() === "missing"
                    ? Model.GLYPH.alert : Model.GLYPH.info
                  color: root.setupKind() === "permission" || root.setupKind() === "missing"
                    ? root.urgentColor : root.foreground
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.subtitle
                  anchors.verticalCenter: parent.verticalCenter
                }

                Text {
                  textFormat: Text.PlainText
                  text: root.setupTitle()
                  color: root.foreground
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.subtitle
                  font.bold: true
                  width: parent.width - Style.space(26)
                  elide: Text.ElideRight
                  anchors.verticalCenter: parent.verticalCenter
                }
              }

              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: root.setupBody()
                color: Qt.darker(root.foreground, 1.35)
                font.family: root.fontFamily
                font.pixelSize: Style.font.bodySmall
                wrapMode: Text.WordWrap
              }

              Button {
                visible: root.setupKind() === "permission"
                text: root.installing ? strings.t("setup.button.installing") : strings.t("setup.button.grant")
                iconText: Model.GLYPH.lock
                bordered: true
                enabled: !root.installing
                foreground: root.foreground
                background: root.background
                accent: root.accentColor
                fontFamily: root.fontFamily
                onClicked: root.startInstall()
              }

              Text {
                visible: root.setupNotice !== ""
                width: parent.width
                textFormat: Text.PlainText
                text: root.setupNotice
                color: root.foreground
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.WordWrap
              }
            }
          }

          Text {
            visible: root.deviceState.configError !== "" || root.writeError !== ""
            width: parent.width
            textFormat: Text.PlainText
            text: root.deviceState.configError !== ""
              ? strings.t("config.error").arg(root.deviceState.configError)
              : root.writeError
            color: root.urgentColor
            font.family: root.fontFamily
            font.pixelSize: Style.font.caption
            wrapMode: Text.WordWrap
          }

          // ---------- Loading / load failure ----------
          Column {
            visible: !root.loaded
            width: parent.width
            spacing: Style.spacing.sm

            Text {
              width: parent.width
              textFormat: Text.PlainText
              text: root.loadError !== ""
                ? strings.t("load.error").arg(root.loadError)
                : strings.t("loading")
              color: root.loadError !== "" ? root.urgentColor : root.dim
              font.family: root.fontFamily
              font.pixelSize: Style.font.body
              wrapMode: Text.WordWrap
            }

            Button {
              visible: root.loadError !== ""
              text: strings.t("retry")
              iconText: Model.GLYPH.refresh
              bordered: true
              foreground: root.foreground
              background: root.background
              accent: root.accentColor
              fontFamily: root.fontFamily
              onClicked: root.refresh()
            }
          }

          // ---------- Everything configurable ----------
          Column {
            visible: root.loaded
            width: parent.width
            spacing: Style.spacing.sm

            PanelSeparator { width: parent.width; foreground: root.foreground }

            // Wide mouse page: scrolling and thumb wheel on the first row,
            // the button list and selected editor on the second.
            Column {
              visible: root.selectedIsMouse() && root.wideLayout
              width: parent.width
              spacing: root.wideGap

              Row {
                width: parent.width
                spacing: root.wideGap

                ScrollingSection { width: root.wideColumnWidth }
                ThumbSection { width: root.wideColumnWidth }
              }

              Row {
                width: parent.width
                spacing: root.wideGap

                ButtonsSection { width: root.wideColumnWidth }
                EditorSection { width: root.wideColumnWidth }
              }
            }

            // Narrow mouse page: the same sections in one scrolling column.
            Column {
              visible: root.selectedIsMouse() && !root.wideLayout
              width: parent.width
              spacing: Style.spacing.sm

              ScrollingSection { width: parent.width }

              PanelSeparator { width: parent.width; foreground: root.foreground }

              ThumbSection { width: parent.width }

              PanelSeparator { width: parent.width; foreground: root.foreground }

              ButtonsSection { width: parent.width }

              EditorSection { width: parent.width }
            }

            // Wide keyboard page: settings, key list, and the selected key's
            // action side by side.
            Row {
              visible: !root.selectedIsMouse() && root.wideLayout
              width: parent.width
              spacing: root.wideGap

              KeyboardSettingsSection { width: root.wideKeyboardOne }
              KeyboardKeysSection { width: root.wideKeyboardTwo }
              KeyboardKeyEditorSection { width: root.wideKeyboardThree }
            }

            // Narrow keyboard page.
            Column {
              visible: !root.selectedIsMouse() && !root.wideLayout
              width: parent.width
              spacing: Style.spacing.sm

              KeyboardSettingsSection { width: parent.width }

              PanelSeparator { width: parent.width; foreground: root.foreground }

              KeyboardKeysSection { width: parent.width }

              KeyboardKeyEditorSection { width: parent.width }
            }
          }
        }
      }

      // Pinned to the bottom of the card so it stays reachable wherever the
      // dashboard is scrolled.
      Column {
        id: footerArea
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        spacing: Style.spacing.sm

        PanelSeparator { width: parent.width; foreground: root.foreground }

        FooterRow { width: parent.width }
      }
      ConfirmDialog {
        id: resetDialog
        anchors.fill: parent
        opened: root.resetConfirmOpen
        message: strings.t("reset.title") + "\n\n" + strings.t("reset.body")
        cancelText: strings.t("reset.cancel")
        confirmText: strings.t("reset.confirm")
        background: root.background
        foreground: root.foreground
        fontFamily: root.fontFamily
        onCanceled: root.resetConfirmOpen = false
        onConfirmed: root.confirmReset()
      }
    }
  }
}
