import QtQuick
import qs.Commons
import qs.Commons as Commons
import qs.Ui

Column {
  id: root

  property string label: ""
  property var options: []
  property string value: ""
  signal picked(string value)

  spacing: Style.space(4)

  Text {
    visible: root.label !== ""
    width: parent.width
    textFormat: Text.PlainText
    text: root.label
    color: Commons.Color.muted
    font.family: Style.font.family
    font.pixelSize: Style.font.body
    wrapMode: Text.Wrap
  }

  Flow {
    width: parent.width
    spacing: Style.space(4)

    Repeater {
      model: root.options
      Button {
        required property var modelData
        bordered: true
        horizontalPadding: Style.space(8)
        text: modelData.label
        selected: String(modelData.value) === root.value
        onClicked: root.picked(String(modelData.value))
      }
    }
  }
}
