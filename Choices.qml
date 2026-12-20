import QtQuick
import qs.Commons
import qs.Commons as Commons
import qs.Ui

// A setting's name with its choices beside it.
Item {
  id: root

  property string label: ""
  property var options: []
  property string value: ""
  property var values: [value]
  signal picked(string value)

  implicitHeight: Math.max(name.height, choices.height)

  Text {
    id: name
    width: Style.space(130)
    height: Math.max(implicitHeight, first.implicitHeight)
    verticalAlignment: Text.AlignVCenter
    textFormat: Text.PlainText
    text: root.label
    color: Commons.Color.muted
    font.family: Style.font.family
    font.pixelSize: Style.font.body
    wrapMode: Text.Wrap
  }
  Button { id: first; visible: false; bordered: true; text: "1" }

  Flow {
    id: choices
    anchors.left: name.right
    anchors.right: parent.right
    anchors.leftMargin: Style.space(8)
    spacing: Style.space(4)

    Repeater {
      model: root.options
      Button {
        required property var modelData
        bordered: true
        horizontalPadding: Style.space(8)
        text: modelData.label
        selected: root.values.indexOf(String(modelData.value)) >= 0
        onClicked: root.picked(String(modelData.value))
      }
    }
  }
}
