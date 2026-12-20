import QtQuick
import qs.Commons as Commons
import "OrbArt.js" as Art

Canvas {
  id: root

  property bool over: false
  readonly property int cells: 19
  readonly property int cell: 3
  readonly property color back: Commons.Color.background
  readonly property color rim: over ? Commons.Color.urgent : Commons.Color.muted
  readonly property color mark: over ? Commons.Color.urgent : Commons.Color.foreground

  width: cells * cell
  height: cells * cell
  onRimChanged: requestPaint()
  onMarkChanged: requestPaint()
  onBackChanged: requestPaint()

  onPaint: {
    var c = getContext("2d"), mid = cells / 2, arm = mid * 0.42
    c.clearRect(0, 0, width, height)
    function dot(x, y, color) { c.fillStyle = color; c.fillRect(x * cell, y * cell, cell, cell) }
    Art.ring(cells, mid, Qt.alpha(back, 0.9), rim, dot)
    for (var y = 0; y < cells; y++) for (var x = 0; x < cells; x++) {
      var dx = x + 0.5 - mid, dy = y + 0.5 - mid
      if (Math.abs(dx) <= arm && Math.abs(dy) <= arm && (Math.abs(dx - dy) < 0.75 || Math.abs(dx + dy) < 0.75)) dot(x, y, mark)
    }
  }
}
