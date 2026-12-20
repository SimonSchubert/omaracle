import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "Place.js" as Place

OverlayWindow {
  id: root

  required property var voice

  property bool rightSide: true
  property real down: Place.START
  property bool dragging: false
  property bool overBin: false
  property bool near: false
  readonly property alias orbArea: touch
  readonly property alias orbItem: orb
  readonly property bool setting: voice.setting && voice.ask === null
  readonly property bool cardShown: !dragging && (voice.ask !== null || voice.reading || voice.setting || near)
  readonly property var room: Place.room(width, height, orb.width, Style.bar.sizeHorizontal)

  shown: voice.opened
  // The agent and the user work in the windows below.
  shownKeyboardFocus: voice.recording ? WlrKeyboardFocus.Exclusive : WlrKeyboardFocus.None
  WlrLayershell.namespace: "omaracle"
  mask: Region {
    item: root.dragging ? everything : orb
    Region { item: root.cardShown ? card : null }
  }

  function settle() {
    orb.x = Place.edge(room, rightSide)
    orb.y = Place.height(room, down)
  }

  function drop() {
    var closes = overBin
    dragging = false
    overBin = false
    rightSide = Place.onRight(room, orb.x)
    down = closes ? down : Place.down(room, orb.y)
    if (closes) voice.end()
    else place.setText(JSON.stringify({ right: rightSide, down: down }) + "\n")
    settle()
  }

  onRoomChanged: if (!dragging) settle()

  FileView {
    id: place
    path: (Quickshell.env("XDG_STATE_HOME") || Quickshell.env("HOME") + "/.local/state") + "/omaracle-place.json"
    blockLoading: true
    printErrors: false
    onLoaded: {
      var saved = Place.parse(text())
      root.rightSide = saved.right
      root.down = saved.down
      root.settle()
    }
  }

  // Long enough to cross from the bubble to its card.
  Timer {
    interval: root.near ? 400 : 500
    running: root.near !== (touch.containsMouse || cardHover.hovered) && !root.dragging
    onTriggered: root.near = !root.near
  }
  onNearChanged: voice.hovered = near

  Item { id: everything; anchors.fill: parent }

  PixelBin {
    id: bin
    over: root.overBin
    x: (parent.width - width) / 2
    y: parent.height - height - Style.space(24)
    opacity: root.dragging ? 1 : 0
    visible: opacity > 0
    Behavior on opacity { NumberAnimation { duration: Style.duration(150); easing.type: Easing.OutCubic } }
  }

  Orb {
    id: orb
    cols: 31
    dot: 2
    rest: 0.6
    framed: true
    mode: root.voice.orbMode
    level: root.voice.level
    listenColor: root.voice.listenColor

    Behavior on x { enabled: !root.dragging && root.contentRevealed; NumberAnimation { duration: Style.duration(250); easing.type: Easing.OutCubic } }
    Behavior on y { enabled: !root.dragging && root.contentRevealed; NumberAnimation { duration: Style.duration(250); easing.type: Easing.OutCubic } }

    Connections {
      target: root.voice
      function onWord() { orb.beat() }
    }

    MouseArea {
      id: touch
      anchors.fill: parent
      hoverEnabled: true
      acceptedButtons: Qt.LeftButton | Qt.RightButton
      cursorShape: root.dragging ? Qt.ClosedHandCursor : Qt.PointingHandCursor
      property point grabbed: Qt.point(0, 0)

      onPressed: function(mouse) { grabbed = Qt.point(mouse.x, mouse.y) }
      onPositionChanged: function(mouse) {
        if (!(pressedButtons & Qt.LeftButton)) return
        var dx = mouse.x - grabbed.x, dy = mouse.y - grabbed.y
        if (!root.dragging && Math.hypot(dx, dy) < 6) return
        root.dragging = true
        orb.x = Place.within(orb.x + dx, root.room.left, root.room.right)
        orb.y = Place.within(orb.y + dy, root.room.top, root.room.bottom)
        root.overBin = Place.reaches(orb, bin)
      }
      onReleased: function(mouse) {
        if (root.dragging) root.drop()
        else if (mouse.button === Qt.RightButton) root.voice.tell({ do: "cancel" })
        else root.voice.talk()
      }
      onCanceled: if (root.dragging) { root.overBin = false; root.drop() }
    }
  }

  component Label: Text {
    textFormat: Text.PlainText
    color: Commons.Color.popups.text
    font.family: Style.font.family
    font.pixelSize: Style.font.body
    wrapMode: Text.Wrap
  }

  BorderSurface {
    id: card
    width: Style.space(root.setting ? 476 : 320)
    height: column.implicitHeight + contentTopInset + contentBottomInset
    x: orb.x > root.width / 2 ? orb.x - width - Style.space(4) : orb.x + orb.width + Style.space(4)
    y: Place.within(orb.y + (orb.height - height) / 2, root.room.top + Style.gapsOut, root.height - height - Style.gapsOut)
    radius: Style.cornerRadius
    padding: Style.spacing.popupPadding
    color: Commons.Color.popups.background
    borderSpec: Border.surfaceSpec("popups", "border", Commons.Color.popups.border, Math.max(1, Style.space(2)))
    opacity: root.cardShown ? 1 : 0
    visible: opacity > 0
    Behavior on opacity { NumberAnimation { duration: Style.duration(root.cardShown ? 180 : 120); easing.type: Easing.OutCubic } }

    HoverHandler { id: cardHover; enabled: root.cardShown }

    Column {
      id: column
      x: card.contentLeftInset
      y: card.contentTopInset
      width: card.width - card.contentLeftInset - card.contentRightInset
      spacing: Style.space(8)

      Label {
        width: parent.width
        visible: !root.setting && (root.near || root.voice.ask !== null)
        elide: Text.ElideRight
        wrapMode: Text.NoWrap
        color: Commons.Color.muted
        text: root.voice.phase === "working" && root.voice.step !== "" ? root.voice.step : root.voice.strings.t("phase." + root.voice.phase)
      }

      Label {
        width: parent.width
        visible: !root.setting && root.near && root.voice.you !== ""
        maximumLineCount: 3
        elide: Text.ElideRight
        color: Commons.Color.muted
        text: "“" + root.voice.you + "”"
      }

      Flickable {
        width: parent.width
        height: Math.min(answer.implicitHeight, Style.space(260))
        visible: !root.setting && root.voice.reply !== ""
        clip: true
        contentHeight: answer.implicitHeight
        boundsBehavior: Flickable.StopAtBounds
        onContentHeightChanged: if (root.voice.phase !== "idle") contentY = Math.max(0, contentHeight - height)

        Label { id: answer; width: parent.width; text: root.voice.reply }
      }

      Label {
        width: parent.width
        visible: root.voice.notice !== ""
        maximumLineCount: 6
        elide: Text.ElideRight
        color: Commons.Color.warning
        text: root.voice.notice
      }

      Label {
        width: parent.width
        visible: root.voice.ask !== null
        font.bold: true
        text: root.voice.ask ? root.voice.strings.t("ask").arg(root.voice.stepText(root.voice.ask.verb, root.voice.ask.what)) : ""
      }

      Flickable {
        width: parent.width
        height: Math.min(detail.implicitHeight, Style.space(120))
        visible: root.voice.ask !== null
        clip: true
        contentHeight: detail.implicitHeight
        boundsBehavior: Flickable.StopAtBounds

        Label {
          id: detail
          width: parent.width
          wrapMode: Text.WrapAnywhere
          color: Commons.Color.muted
          text: root.voice.ask ? String(root.voice.ask.detail || "") : ""
        }
      }

      SettingsView {
        width: parent.width
        visible: root.setting
        voice: root.voice
      }

      Flow {
        width: parent.width
        visible: root.near || root.voice.ask !== null || root.setting
        spacing: Style.space(8)

        Button {
          visible: root.voice.ask !== null
          bordered: true
          text: root.voice.strings.t("allow")
          onClicked: root.voice.tell({ do: "answer", id: root.voice.ask.id, allow: true })
        }
        Button {
          visible: root.voice.ask !== null
          bordered: true
          text: root.voice.strings.t("deny")
          onClicked: root.voice.tell({ do: "answer", id: root.voice.ask.id, allow: false })
        }
        Button {
          visible: !root.setting && (root.voice.phase !== "idle" || root.voice.speaking) && root.voice.ask === null
          text: root.voice.strings.t(root.voice.phase === "working" || root.voice.phase === "idle" ? "stop" : "cancel")
          onClicked: root.voice.tell({ do: "cancel" })
        }
        Button {
          visible: !root.setting && root.voice.phase === "idle" && root.voice.you !== ""
          text: root.voice.strings.t("new")
          onClicked: root.voice.tell({ do: "new" })
        }
        Button {
          visible: !root.setting && root.voice.canSpeak
          text: root.voice.strings.t(root.voice.muted ? "unmute" : "mute")
          onClicked: root.voice.tell({ do: "mute" })
        }
        Button {
          visible: root.voice.ask === null
          text: root.voice.strings.t(root.setting ? "done" : "settings")
          onClicked: root.setting ? root.voice.setting = false : root.voice.showSettings()
        }
      }
    }
  }
}
