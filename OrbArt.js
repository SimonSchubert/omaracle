.pragma library

// Omalauncher's OrbArt.kt: a sphere shaded in block characters, each cell drawn as 2x2 dots.

var BANDS = 5
var REACH = 0.9
var CORE = 0.8
var SHELL = 0.18
var SPINNER = 0.92
var RING = 0.5
var HAZE = 0.1
var HALO = 5
var TAU = Math.PI * 2
var TAIL = TAU * 0.7
var BAYER = [0, 2, 3, 1]

function clamp(v, low, high) { return v < low ? low : v > high ? high : v }

function gradient(ramp, at) {
  var scaled = clamp(at, 0, 1) * (ramp.length - 1)
  var i = Math.min(Math.floor(scaled), ramp.length - 2)
  var f = scaled - i, a = ramp[i], b = ramp[i + 1]
  return [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, a[2] + (b[2] - a[2]) * f]
}

// Calls dot(x, y, color) for each lit dot of a grid 2 * cols dots wide. `block` runs from 0 (░) to 3 (█).
function draw(cols, orb, ramp, dot) {
  function cell(x, y, block, level) {
    var color = gradient(ramp, level)
    for (var d = 0; d < 4; d++) if (BAYER[d] <= block) dot(x * 2 + d % 2, y * 2 + (d >> 1), color)
  }
  var outer = (cols / 2 - 0.5) * REACH * orb.scale
  var core = outer * CORE * (1 + 0.035 * orb.swell)
  var a = orb.wobble + 0.04 * orb.loud
  var spin = orb.turn * TAU
  var lx = orb.working ? Math.cos(spin) * 0.75 : -0.5
  var ly = orb.working ? Math.sin(spin) * 0.45 - 0.35 : -0.6
  var lz = Math.sqrt(Math.max(0, 1 - lx * lx - ly * ly))
  for (var y = 0; y < cols; y++) {
    for (var x = 0; x < cols; x++) {
      var px = x + 0.5 - cols / 2, py = y + 0.5 - cols / 2
      var d = Math.sqrt(px * px + py * py)
      if (d > outer + 0.5) continue
      var angle = Math.atan2(py, px)
      var edge = core * (1 + a * (0.6 * Math.sin(3 * angle + 2 * orb.drift) + 0.4 * Math.sin(5 * angle - orb.drift)))
      var level = 0, block = -1, body = false
      if (d < edge) {
        var nx = px / edge, ny = py / edge
        var nz = Math.sqrt(Math.max(0, 1 - nx * nx - ny * ny))
        var shine = orb.listening ? orb.loud * 0.2 * Math.sin(d * 0.6 - orb.drift * 6) : 0
        var lit = clamp(Math.max(0, nx * lx + ny * ly + nz * lz) + shine, 0, 1)
        var solid = orb.fill * (0.08 + 0.92 * lit)
        var shell = clamp((d / edge - 1) / (SHELL * (1 + 1.5 * orb.loud)) + 1, 0, 1)
        var open = orb.fill * (0.05 + shell * shell * (0.6 + 0.4 * orb.loud) * (0.75 + 0.25 * lit))
        level = Math.min(1, solid + (open - solid) * orb.hollow)
        body = true
      }
      var rim = 1 - Math.abs(d - core) / RING
      if (rim > 0 && (1 - orb.fill) * 0.5 * rim > level) {
        level = (1 - orb.fill) * 0.5 * rim
        block = 2
        body = false
      }
      if (d >= edge && orb.glow > HAZE && (x + y) % 2 === 0) {
        var haze = (orb.glow - HAZE) * (1 - (d - edge) / (HALO * RING))
        if (haze > level) { level = haze; block = 0; body = false }
      }
      if (orb.listening) {
        for (var k = 0; k < 2; k++) {
          var p = (orb.ripple + k * 0.5) % 1
          var wave = (1 - Math.abs(d - (outer - (outer - core) * p)) / RING) * 6.75 * p * p * (1 - p) * (0.25 + 0.55 * orb.loud)
          if (wave > level) { level = wave; block = -1; body = false }
        }
      }
      for (var i = 0; i < orb.pulses.length; i++) {
        var q = orb.pulses[i]
        var pulse = (1 - Math.abs(d - (core + (outer - core) * q)) / RING) * 0.8 * (1 - q) * (1 - q)
        if (pulse > level) { level = pulse; block = -1; body = false }
      }
      if (orb.working) {
        var near = 1 - Math.abs(d - outer * SPINNER) / RING
        var behind = ((spin - angle) % TAU + TAU) % TAU
        if (near > 0 && behind < TAIL && near * (1 - behind / TAIL) > level) {
          level = near * (1 - behind / TAIL)
          block = -1
          body = false
        }
      }
      if (level <= 0.02) continue
      if (body) {
        var scaled = level * BANDS
        var band = Math.min(Math.floor(scaled), BANDS - 1)
        if (band > 0) cell(x, y, 3, band / BANDS)
        var step = Math.floor((scaled - band) * 4 + 0.5)
        if (step > 0) cell(x, y, step - 1, (band + 1) / BANDS)
      } else {
        cell(x, y, block >= 0 ? block : Math.min(3, Math.floor(level * 4)), level)
      }
    }
  }
}

// How far the frame around the orb reaches, in cells.
function frameRadius(cols, orb) {
  var outer = (cols / 2 - 0.5) * REACH * orb.scale
  return Math.min(cols / 2, outer * CORE + outer * (1 - CORE) * orb.hollow + 3.5)
}

// Omalauncher's pixelRing: a filled disc with a pixel rim, cell(x, y, color) for each of its cells.
function ring(count, radius, back, rim, cell) {
  var mid = count / 2, shade = Qt.alpha(rim, rim.a * 0.5)
  for (var y = 0; y < count; y++) for (var x = 0; x < count; x++) {
    var d = Math.hypot(x + 0.5 - mid, y + 0.5 - mid)
    if (d >= radius) continue
    cell(x, y, d >= radius - 1 ? rim : d >= radius - 2 && (x + y) % 2 === 0 ? shade : back)
  }
}
