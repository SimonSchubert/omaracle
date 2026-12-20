import QtQuick
import qs.Commons
import qs.Commons as Commons
import "OrbArt.js" as Art

Item {
  id: root

  // idle, listening, working, speaking or asking
  property string mode: "idle"
  property real level: 0
  property color listenColor: Commons.Color.accent
  property int cols: 41
  property int dot: 3
  property real rest: 0
  property bool framed: false

  readonly property bool moves: Style.duration(1000) > 0
  readonly property bool active: mode !== "idle"
  readonly property color tint: mode === "listening" ? listenColor : active ? Commons.Color.accent : Commons.Color.muted

  implicitWidth: cols * 2 * dot
  implicitHeight: implicitWidth

  property var orb: ({ fill: 0, loud: 0, wobble: 0, swell: 0, glow: 0, drift: 0, ripple: 0, turn: 0, hollow: 0, scale: 0.7, pulses: [], listening: false, working: false })
  property var ramp: []
  property var motion: ({ clock: 0, last: 0, size: 0.7, sizeSpeed: 0, loud: 0, loudSpeed: 0, kick: 0, kickSpeed: 0, press: 0, beat: -9, red: -1, green: 0, blue: 0 })

  function beat() {
    if (!moves || motion.clock - motion.beat < 0.2) return
    motion.beat = motion.clock
    motion.kick = 1
    motion.kickSpeed = 0
    if (orb.pulses.length < 6) orb.pulses.push(0)
  }

  function spring(name, to, stiffness, damping, dt) {
    var m = motion, speed = name + "Speed"
    for (var i = 0; i < 4; i++) {
      m[speed] += (stiffness * (to - m[name]) - 2 * damping * Math.sqrt(stiffness) * m[speed]) * dt / 4
      m[name] += m[speed] * dt / 4
    }
  }

  function makeRamp(dt) {
    var m = motion, f = m.red < 0 || !moves ? 1 : 1 - Math.exp(-dt / 0.1)
    if (m.red < 0) m.red = 0
    m.red += (tint.r - m.red) * f
    m.green += (tint.g - m.green) * f
    m.blue += (tint.b - m.blue) * f
    var c = Qt.rgba(m.red, m.green, m.blue, 1), back = Commons.Color.background, front = Commons.Color.foreground
    function turned(degrees) { return Qt.hsva(((c.hsvHue < 0 ? 0 : c.hsvHue) + degrees / 360 + 1) % 1, c.hsvSaturation, c.hsvValue, 1) }
    function mix(a, b, t) { return [255 * (a.r + (b.r - a.r) * t), 255 * (a.g + (b.g - a.g) * t), 255 * (a.b + (b.b - a.b) * t)] }
    ramp = [mix(turned(-32), back, 0.3), mix(c, c, 0), mix(turned(32), front, 0.35), mix(front, front, 0)]
  }

  function tick() {
    var now = Date.now() / 1000, m = motion, o = orb
    var dt = m.last ? Math.min(0.1, now - m.last) : 0.033
    m.last = now
    m.clock += dt
    var hears = mode === "listening", asks = mode === "asking", speaks = mode === "speaking"
    var size = hears ? 0.84 + 0.16 * level : speaks ? 0.86 : asks ? 0.8 : mode === "working" ? 0.74 : 0.7
    function ease(from, to, seconds) { return moves ? from + (to - from) * (1 - Math.exp(-dt / seconds)) : to }
    if (moves) {
      spring("size", size, 400, 0.6, dt)
      spring("loud", hears ? level : 0, 400, 1, dt)
      spring("kick", 0, 200, 0.45, dt)
    } else {
      m.size = size
      m.loud = hears ? level : 0
    }
    if (speaks && m.clock - m.beat > 0.65) beat()
    o.pulses = o.pulses.map(function(p) { return p + dt * 1.6 * (1.15 - p) }).filter(function(p) { return p < 1 })
    o.fill = ease(o.fill, active ? 1 : rest, 0.15)
    o.hollow = ease(o.hollow, hears ? 1 : 0, 0.13)
    o.wobble = ease(o.wobble, hears ? 0.03 : speaks ? 0.035 : active ? 0.02 : 0, 0.2)
    o.loud = clamp01(m.loud)
    o.listening = hears
    o.working = mode === "working"
    if (moves) {
      o.drift = m.clock / 7 * Math.PI * 2 % (Math.PI * 2)
      o.ripple = m.clock / 2.4 % 1
      o.turn = m.clock / 1.4 % 1
    }
    o.swell = asks && moves ? 0.5 - 0.5 * Math.cos(m.clock / 1.6 * Math.PI) : 0
    o.glow = 0.06 + o.fill * (0.14 + 0.10 * o.swell + 0.16 * o.loud + 0.14 * m.kick)
    o.scale = Math.min(1, m.size * (1 + 0.045 * m.kick))
    makeRamp(dt)
    canvas.requestPaint()
    if (!active && Math.abs(o.fill - rest) < 0.01 && Math.abs(m.size - size) < 0.002 && Math.abs(m.kick) < 0.01 && Math.abs(tint.r - m.red) < 0.01) timer.settled = true
  }

  function clamp01(v) { return v < 0 ? 0 : v > 1 ? 1 : v }
  function wake() { timer.settled = false }

  onModeChanged: wake()
  onLevelChanged: if (mode === "listening") wake()
  onTintChanged: wake()
  onColsChanged: wake()
  onVisibleChanged: { motion.last = 0; wake() }

  Timer {
    id: timer
    property bool settled: false
    interval: 33
    repeat: true
    triggeredOnStart: true
    running: root.visible && !settled
    onTriggered: root.tick()
  }

  Canvas {
    id: canvas
    width: root.cols * 2
    height: root.cols * 2
    transformOrigin: Item.TopLeft
    scale: root.dot
    smooth: false
    antialiasing: false
    onPaint: {
      var c = getContext("2d")
      c.clearRect(0, 0, width, height)
      if (root.framed) Art.ring(root.cols, Art.frameRadius(root.cols, root.orb), Qt.alpha(Commons.Color.background, 0.85), Commons.Color.accent, function(x, y, color) {
        c.fillStyle = color
        c.fillRect(x * 2, y * 2, 2, 2)
      })
      Art.draw(root.cols, root.orb, root.ramp, function(x, y, color) {
        c.fillStyle = Qt.rgba(color[0] / 255, color[1] / 255, color[2] / 255, 1)
        c.fillRect(x, y, 1, 1)
      })
    }
  }
}
