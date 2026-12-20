import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui

Column {
  id: root

  required property var voice
  readonly property var strings: voice.strings
  readonly property var now: voice.settings

  function set(key, value) {
    voice.tell({ do: "set", key: key, value: value, sample: strings.t("sample"), lang: Commons.I18n.language })
  }
  function home(path) {
    var base = Quickshell.env("HOME")
    return path === base ? "~" : path.indexOf(base + "/") === 0 ? "~" + path.slice(base.length) : path
  }
  function voices(from) {
    return [0, 1, 2, 3, 4].map(function(i) { return { value: from + i, label: Commons.I18n.formatNumber(i + 1) } })
  }

  spacing: Style.space(12)

  Choices {
    width: parent.width
    visible: root.voice.canSpeak
    label: root.strings.t("set.aloud")
    options: ["always", "spoken", "never"].map(function(v) { return { value: v, label: root.strings.t("aloud." + v) } })
    value: root.voice.muted ? "never" : String(root.now.aloud)
    onPicked: function(value) { root.set("aloud", value) }
  }
  Choices {
    width: parent.width
    visible: root.voice.canSpeak
    label: root.strings.t("set.text")
    options: ["always", "unspoken"].map(function(v) { return { value: v, label: root.strings.t("text." + v) } })
    value: String(root.now.text)
    onPicked: function(value) { root.set("text", value) }
  }
  Choices {
    width: parent.width
    visible: root.voice.canSpeak
    label: root.strings.t("set.female")
    options: root.voices(0)
    value: String(root.now.voice)
    onPicked: function(value) { root.set("voice", Number(value)) }
  }
  Choices {
    width: parent.width
    visible: root.voice.canSpeak
    label: root.strings.t("set.male")
    options: root.voices(5)
    value: String(root.now.voice)
    onPicked: function(value) { root.set("voice", Number(value)) }
  }
  Choices {
    width: parent.width
    visible: root.voice.canSpeak
    label: root.strings.t("set.speed")
    options: [0.8, 1, 1.25, 1.5].map(function(v) { return { value: v, label: Commons.I18n.formatNumber(v, v === 1 ? 0 : v === 1.25 ? 2 : 1) + "×" } })
    value: String(root.now.speed)
    onPicked: function(value) { root.set("speed", Number(value)) }
  }
  Text {
    width: parent.width
    visible: !root.voice.canSpeak
    textFormat: Text.PlainText
    wrapMode: Text.Wrap
    color: Commons.Color.muted
    font.family: Style.font.family
    font.pixelSize: Style.font.body
    text: root.strings.t("nospeech")
  }
  Choices {
    width: parent.width
    label: root.strings.t("set.permissions")
    options: ["auto", "manual"].map(function(v) { return { value: v, label: root.strings.t("permissions." + v) } })
    value: String(root.now.permissions)
    onPicked: function(value) { root.set("permissions", value) }
  }
  Choices {
    width: parent.width
    label: root.strings.t("set.folder")
    options: [{ value: "", label: root.home(String(root.now.folder)) }]
    value: "-"
    onPicked: if (!picker.running) picker.running = true
  }

  Process {
    id: picker
    command: ["omarchy-file-select", "--directory", "--title", root.strings.t("set.folder")]
    stdout: StdioCollector {
      onStreamFinished: {
        var path = text.replace(/\n$/, "")
        if (path !== "") root.set("folder", path)
      }
    }
  }
}
