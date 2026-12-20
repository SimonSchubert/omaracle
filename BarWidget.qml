import QtQuick
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "."

BarWidget {
  id: root
  moduleName: "io.github.simonschubert.omaracle"
  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  readonly property string phase: Voice.phase
  readonly property bool opened: Voice.opened

  readonly property bool locked: bar !== null && bar.sessionLocked === true
  onLockedChanged: Voice.locked = locked
  Component.onCompleted: {
    Voice.widgets++
    Voice.locked = locked
  }
  Component.onDestruction: Voice.widgets--

  function open() { if (!Voice.opened) Voice.talk() }
  function close() { Voice.close() }

  WidgetButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: "󱡓"
    foreground: root.phase === "listening" ? Voice.listenColor
      : root.phase !== "idle" ? Commons.Color.accent
      : root.bar ? root.bar.barForeground : Commons.Color.foreground
    tooltipText: root.opened ? "" : Voice.strings.t(root.phase === "idle" ? "tooltip" : "phase." + root.phase)
    onPressed: function(mouseButton) {
      if (mouseButton !== Qt.RightButton) Voice.toggle()
      else if (Voice.opened) Voice.close()
      else Voice.open()
    }
  }
}
