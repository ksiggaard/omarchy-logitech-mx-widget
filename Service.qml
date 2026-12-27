import QtQuick
import Quickshell
import Quickshell.Io

// Headless half of Logitech MX Widget. The shell mounts it whenever the plugin is
// enabled, so the HID++ daemon lives exactly as long as the shell session.
// The daemon itself rotates its log under ~/.local/state/logitech-mx-widget.
Item {
  id: service

  // Injected by the host's service loader.
  property var shell: null
  property var manifest: null

  readonly property string binPath: String(Qt.resolvedUrl("bin/logitech-mx-widget")).replace(/^file:\/\//, "")

  property bool stopping: false

  Component.onCompleted: daemon.running = true
  Component.onDestruction: {
    service.stopping = true
    daemon.running = false
    restartTimer.stop()
  }

  Process {
    id: daemon
    command: [service.binPath, "daemon"]
    running: false
    stdout: SplitParser {
      onRead: function(line) {
        if (line) console.log("logitech-mx-widget: " + line)
      }
    }
    stderr: SplitParser {
      onRead: function(line) {
        if (line) console.warn("logitech-mx-widget: " + line)
      }
    }
    onExited: function(exitCode) {
      if (service.stopping) return
      // Exit code 3 means another daemon still holds the lock, usually the
      // previous generation during a plugin reload. Give it longer to finish
      // exiting, then retry; otherwise come back quickly after a crash.
      restartTimer.interval = exitCode === 3 ? 4000 : 1500
      restartTimer.restart()
    }
  }

  Timer {
    id: restartTimer
    interval: 1500
    repeat: false
    onTriggered: {
      if (!service.stopping) daemon.running = true
    }
  }

  GestureOverlay {}
}
