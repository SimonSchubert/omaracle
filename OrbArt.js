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
// Bayer subpixel offsets sorted by threshold: 0 -> (0,0), 1 -> (1,1), 2 -> (1,0), 3 -> (0,1).
var ORDER_X = [0, 1, 1, 0]
var ORDER_Y = [0, 1, 0, 1]

var GRIDS = {}
var BAND_RECTS = [[], [], [], [], [], []]
var BAND_LEN = [0, 0, 0, 0, 0, 0]
var RING_CACHE = { cols: 0, radius: -1, back: [], backLen: 0, rim: [], rimLen: 0, shade: [], shadeLen: 0 }
var PULSE_RAD = [0, 0, 0, 0, 0, 0, 0, 0]
var PULSE_GAIN = [0, 0, 0, 0, 0, 0, 0, 0]

function clamp(v, low, high) { return v < low ? low : v > high ? high : v }

function gridFor(cols) {
  var g = GRIDS[cols]
  if (g) return g
  var n = cols * cols, half = cols / 2
  // Plain Arrays outperform TypedArrays in QV4's interpreter/JIT.
  var px = new Array(n), py = new Array(n), d = new Array(n), angle = new Array(n)
  var sin3 = new Array(n), cos3 = new Array(n), sin5 = new Array(n), cos5 = new Array(n)
  var idx = 0
  for (var y = 0; y < cols; y++) {
    var cy = y + 0.5 - half
    for (var x = 0; x < cols; x++, idx++) {
      var cx = x + 0.5 - half
      var a = Math.atan2(cy, cx)
      px[idx] = cx
      py[idx] = cy
      d[idx] = Math.sqrt(cx * cx + cy * cy)
      angle[idx] = a
      sin3[idx] = Math.sin(3 * a)
      cos3[idx] = Math.cos(3 * a)
      sin5[idx] = Math.sin(5 * a)
      cos5[idx] = Math.cos(5 * a)
    }
  }
  g = { px: px, py: py, d: d, angle: angle, sin3: sin3, cos3: cos3, sin5: sin5, cos5: cos5 }
  GRIDS[cols] = g
  return g
}

function gradient(ramp, at) {
  var scaled = clamp(at, 0, 1) * (ramp.length - 1)
  var i = Math.min(Math.floor(scaled), ramp.length - 2)
  var f = scaled - i, a = ramp[i], b = ramp[i + 1]
  return [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, a[2] + (b[2] - a[2]) * f]
}

// Precomputes the discrete Qt.rgba colors for the sphere's body bands from a ramp.
function bandColors(ramp) {
  var out = [null]
  for (var i = 1; i <= BANDS; i++) {
    var col = gradient(ramp, i / BANDS)
    out.push(Qt.rgba(col[0] / 255, col[1] / 255, col[2] / 255, 1))
  }
  return out
}

function pushRect(arr, len, x, y, w, h) {
  // Merge contiguous horizontal runs of the same height on the same row.
  if (len >= 4 && arr[len - 3] === y && arr[len - 1] === h && arr[len - 4] + arr[len - 2] === x) {
    arr[len - 2] += w
    return len
  }
  arr[len] = x
  arr[len + 1] = y
  arr[len + 2] = w
  arr[len + 3] = h
  return len + 4
}

function updateRing(cols, radius, dArr) {
  var rc = RING_CACHE
  if (rc.cols === cols && rc.radius === radius) return rc
  rc.cols = cols
  rc.radius = radius
  var back = rc.back, rim = rc.rim, shade = rc.shade
  var backLen = 0, rimLen = 0, shadeLen = 0
  var r1 = radius - 1, r2 = radius - 2, half = cols / 2
  var rSq = radius * radius
  var yMin = Math.max(0, Math.floor(half - radius))
  var yMax = Math.min(cols - 1, Math.ceil(half + radius) - 1)
  for (var ry = yMin; ry <= yMax; ry++) {
    var cy = ry + 0.5 - half, rem = rSq - cy * cy
    if (rem <= 0) continue
    var dx = Math.sqrt(rem)
    var xMin = Math.max(0, Math.floor(half - dx))
    var xMax = Math.min(cols - 1, Math.ceil(half + dx) - 1)
    var py2 = ry * 2, rowOff = ry * cols, runStart = -1
    for (var rx = xMin; rx <= xMax; rx++) {
      var rd = dArr[rowOff + rx]
      if (rd >= radius) {
        if (runStart >= 0) {
          back[backLen] = runStart * 2; back[backLen + 1] = py2; back[backLen + 2] = (rx - runStart) * 2; back[backLen + 3] = 2
          backLen += 4; runStart = -1
        }
        continue
      }
      if (rd >= r1) {
        if (runStart >= 0) {
          back[backLen] = runStart * 2; back[backLen + 1] = py2; back[backLen + 2] = (rx - runStart) * 2; back[backLen + 3] = 2
          backLen += 4; runStart = -1
        }
        rimLen = pushRect(rim, rimLen, rx * 2, py2, 2, 2)
      } else if (rd >= r2 && ((rx + ry) & 1) === 0) {
        if (runStart >= 0) {
          back[backLen] = runStart * 2; back[backLen + 1] = py2; back[backLen + 2] = (rx - runStart) * 2; back[backLen + 3] = 2
          backLen += 4; runStart = -1
        }
        shadeLen = pushRect(shade, shadeLen, rx * 2, py2, 2, 2)
      } else if (runStart < 0) {
        runStart = rx
      }
    }
    if (runStart >= 0) {
      back[backLen] = runStart * 2; back[backLen + 1] = py2; back[backLen + 2] = (xMax + 1 - runStart) * 2; back[backLen + 3] = 2
      backLen += 4
    }
  }
  rc.backLen = backLen
  rc.rimLen = rimLen
  rc.shadeLen = shadeLen
  return rc
}

// Paints the orb (and optional pixel ring frame) onto a Canvas 2D context, batching fillStyle and merging runs.
function paint(c, cols, orb, ramp, bands, framed, back, rim, shade) {
  var g = gridFor(cols)
  var pxArr = g.px, pyArr = g.py, dArr = g.d, angleArr = g.angle
  var sin3Arr = g.sin3, cos3Arr = g.cos3, sin5Arr = g.sin5, cos5Arr = g.cos5

  if (framed) {
    var rc = updateRing(cols, frameRadius(cols, orb), dArr)
    if (rc.backLen > 0) {
      c.fillStyle = back
      var rb = rc.back
      for (var bi0 = 0; bi0 < rc.backLen; bi0 += 4) c.fillRect(rb[bi0], rb[bi0 + 1], rb[bi0 + 2], rb[bi0 + 3])
    }
    if (rc.rimLen > 0) {
      c.fillStyle = rim
      var rr = rc.rim
      for (var ri = 0; ri < rc.rimLen; ri += 4) c.fillRect(rr[ri], rr[ri + 1], rr[ri + 2], rr[ri + 3])
    }
    if (rc.shadeLen > 0) {
      c.fillStyle = shade
      var rs = rc.shade
      for (var si = 0; si < rc.shadeLen; si += 4) c.fillRect(rs[si], rs[si + 1], rs[si + 2], rs[si + 3])
    }
  }

  for (var b = 1; b <= BANDS; b++) BAND_LEN[b] = 0
  var extraBuckets = null, extraKeys = null

  var half = cols / 2
  var outer = (half - 0.5) * REACH * orb.scale
  var outerLimit = outer + 0.5
  var outerLimitSq = outerLimit * outerLimit
  var core = outer * CORE * (1 + 0.035 * orb.swell)
  var span = outer - core
  var a = orb.wobble + 0.04 * orb.loud
  var spin = orb.turn * TAU
  var working = orb.working, listening = orb.listening
  var lx = working ? Math.cos(spin) * 0.75 : -0.5
  var ly = working ? Math.sin(spin) * 0.45 - 0.35 : -0.6
  var lz = Math.sqrt(Math.max(0, 1 - lx * lx - ly * ly))

  var cos2d = Math.cos(2 * orb.drift), sin2d = Math.sin(2 * orb.drift)
  var cosd = Math.cos(orb.drift), sind = Math.sin(orb.drift)
  var fill = orb.fill, hollow = orb.hollow, loud = orb.loud, glow = orb.glow
  var rimGain = (1 - fill) * 0.5
  var hasHaze = glow > HAZE, hazeBase = glow - HAZE, invHaloRing = 1 / (HALO * RING)
  var invShell = 1 / (SHELL * (1 + 1.5 * loud))
  var openGain = 0.6 + 0.4 * loud
  var shineGain = loud * 0.2, drift6 = orb.drift * 6
  var spinRadius = outer * SPINNER
  var rampMax = ramp.length - 1, rampLast = ramp.length - 2
  var invRing = 1 / RING, invTail = 1 / TAIL

  var ripR0 = 0, ripG0 = 0, ripR1 = 0, ripG1 = 0
  if (listening) {
    var p0 = orb.ripple % 1, p1 = (orb.ripple + 0.5) % 1
    var lGain = 6.75 * (0.25 + 0.55 * loud)
    ripR0 = outer - span * p0; ripG0 = p0 * p0 * (1 - p0) * lGain
    ripR1 = outer - span * p1; ripG1 = p1 * p1 * (1 - p1) * lGain
  }

  var pulses = orb.pulses, pulseCount = Math.min(pulses.length, PULSE_RAD.length)
  for (var pi = 0; pi < pulseCount; pi++) {
    var q = pulses[pi]
    PULSE_RAD[pi] = core + span * q
    PULSE_GAIN[pi] = 0.8 * (1 - q) * (1 - q)
  }

  var yMin = Math.max(0, Math.floor(half - outerLimit))
  var yMax = Math.min(cols - 1, Math.ceil(half + outerLimit) - 1)
  var bRects = BAND_RECTS, bLen = BAND_LEN

  for (var y = yMin; y <= yMax; y++) {
    var cy = y + 0.5 - half, remSq = outerLimitSq - cy * cy
    if (remSq < 0) continue
    var dxMax = Math.sqrt(remSq)
    var xMin = Math.max(0, Math.floor(half - dxMax))
    var xMax = Math.min(cols - 1, Math.ceil(half + dxMax) - 1)
    var baseY = y * 2, rowIdx = y * cols
    for (var x = xMin; x <= xMax; x++) {
      var idx = rowIdx + x
      var d = dArr[idx]
      if (d > outerLimit) continue

      var edge = a !== 0
        ? core * (1 + a * (0.6 * (sin3Arr[idx] * cos2d + cos3Arr[idx] * sin2d) + 0.4 * (sin5Arr[idx] * cosd - cos5Arr[idx] * sind)))
        : core
      var level = 0, block = -1, body = false

      if (d < edge) {
        var invEdge = 1 / edge
        var nx = pxArr[idx] * invEdge, ny = pyArr[idx] * invEdge
        var nz2 = 1 - nx * nx - ny * ny
        var nz = nz2 > 0 ? Math.sqrt(nz2) : 0
        var shine = listening ? shineGain * Math.sin(d * 0.6 - drift6) : 0
        var ndotl = nx * lx + ny * ly + nz * lz
        var lit = (ndotl > 0 ? ndotl : 0) + shine
        if (lit < 0) lit = 0; else if (lit > 1) lit = 1
        var solid = fill * (0.08 + 0.92 * lit)
        var shell = (d * invEdge - 1) * invShell + 1
        if (shell < 0) shell = 0; else if (shell > 1) shell = 1
        var open = fill * (0.05 + shell * shell * openGain * (0.75 + 0.25 * lit))
        level = solid + (open - solid) * hollow
        if (level > 1) level = 1
        body = true
      }

      var dc = d - core
      var rimFactor = 1 - (dc < 0 ? -dc : dc) * invRing
      if (rimFactor > 0) {
        var rimLevel = rimGain * rimFactor
        if (rimLevel > level) { level = rimLevel; block = 2; body = false }
      }

      if (d >= edge && hasHaze && ((x + y) & 1) === 0) {
        var haze = hazeBase * (1 - (d - edge) * invHaloRing)
        if (haze > level) { level = haze; block = 0; body = false }
      }

      if (listening) {
        var dw0 = d - ripR0
        var w0 = (1 - (dw0 < 0 ? -dw0 : dw0) * invRing) * ripG0
        if (w0 > level) { level = w0; block = -1; body = false }
        var dw1 = d - ripR1
        var w1 = (1 - (dw1 < 0 ? -dw1 : dw1) * invRing) * ripG1
        if (w1 > level) { level = w1; block = -1; body = false }
      }

      for (var i = 0; i < pulseCount; i++) {
        var dp = d - PULSE_RAD[i]
        var pulse = (1 - (dp < 0 ? -dp : dp) * invRing) * PULSE_GAIN[i]
        if (pulse > level) { level = pulse; block = -1; body = false }
      }

      if (working) {
        var ds = d - spinRadius
        var near = 1 - (ds < 0 ? -ds : ds) * invRing
        if (near > 0) {
          var behind = ((spin - angleArr[idx]) % TAU + TAU) % TAU
          if (behind < TAIL) {
            var spinLevel = near * (1 - behind * invTail)
            if (spinLevel > level) { level = spinLevel; block = -1; body = false }
          }
        }
      }

      if (level <= 0.02) continue

      var baseX = x * 2
      if (body) {
        var scaled = level * BANDS
        var band = scaled | 0
        if (band >= BANDS) band = BANDS - 1
        var step = ((scaled - band) * 4 + 0.5) | 0
        if (step === 4) {
          var nb = band + 1
          bLen[nb] = pushRect(bRects[nb], bLen[nb], baseX, baseY, 2, 2)
        } else {
          if (band > 0) bLen[band] = pushRect(bRects[band], bLen[band], baseX, baseY, 2, 2)
          if (step > 0) {
            var next = band + 1, arr = bRects[next], len = bLen[next]
            if (step === 3) {
              len = pushRect(arr, len, baseX, baseY, 2, 1)
              len = pushRect(arr, len, baseX + 1, baseY + 1, 1, 1)
            } else {
              for (var s = 0; s < step; s++) len = pushRect(arr, len, baseX + ORDER_X[s], baseY + ORDER_Y[s], 1, 1)
            }
            bLen[next] = len
          }
        }
      } else {
        var count = (block >= 0 ? block : (level >= 0.75 ? 3 : (level * 4) | 0)) + 1
        var lv = level < 0 ? 0 : level > 1 ? 1 : level
        var gs = lv * rampMax
        var gi = gs >= rampLast ? rampLast : (gs | 0)
        var gf = gs - gi, ga = ramp[gi], gb = ramp[gi + 1]
        var cr = (ga[0] + (gb[0] - ga[0]) * gf + 0.5) | 0
        var cg = (ga[1] + (gb[1] - ga[1]) * gf + 0.5) | 0
        var cb = (ga[2] + (gb[2] - ga[2]) * gf + 0.5) | 0
        var key = (cr << 16) | (cg << 8) | cb
        if (!extraBuckets) { extraBuckets = {}; extraKeys = [] }
        var bucket = extraBuckets[key]
        if (!bucket) { bucket = []; extraBuckets[key] = bucket; extraKeys.push(key) }
        if (count === 4) {
          bucket.push(baseX, baseY, 2, 2)
        } else if (count === 3) {
          bucket.push(baseX, baseY, 2, 1, baseX + 1, baseY + 1, 1, 1)
        } else {
          for (var k = 0; k < count; k++) bucket.push(baseX + ORDER_X[k], baseY + ORDER_Y[k], 1, 1)
        }
      }
    }
  }

  for (var bi = 1; bi <= BANDS; bi++) {
    var blen = bLen[bi]
    if (blen === 0) continue
    c.fillStyle = bands[bi]
    var brects = bRects[bi]
    for (var j = 0; j < blen; j += 4) c.fillRect(brects[j], brects[j + 1], brects[j + 2], brects[j + 3])
  }

  if (extraKeys) {
    for (var ei = 0; ei < extraKeys.length; ei++) {
      var ek = extraKeys[ei], eb = extraBuckets[ek]
      c.fillStyle = Qt.rgba(((ek >> 16) & 255) / 255, ((ek >> 8) & 255) / 255, (ek & 255) / 255, 1)
      for (var ej = 0; ej < eb.length; ej += 4) c.fillRect(eb[ej], eb[ej + 1], eb[ej + 2], eb[ej + 3])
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
