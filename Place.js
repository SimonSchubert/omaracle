.pragma library

// Where the bubble can be, as in Omalauncher's BubbleRoom: docked a little over an edge of the screen.

var EDGES = ["right", "left", "top", "bottom"]
var START = 0.6
var OVERHANG = 0.2
// The orb's sizes in cells, odd so that it has a middle.
var SIZES = [21, 25, 31, 39, 47]
var SIZE = 2

function within(v, low, high) { return Math.max(low, Math.min(v, Math.max(low, high))) }

// The top is the bar's, so nothing hangs over it there.
function room(width, height, side, top) {
  var hidden = side * OVERHANG
  return { left: -hidden, right: width - side + hidden, top: top, bottom: Math.max(top, height - side + hidden) }
}

function flat(edge) { return edge === "top" || edge === "bottom" }

// `along` runs from 0 to 1, left to right or top to bottom.
function spot(room, edge, along) {
  return flat(edge) ? { x: Math.round(room.left + (room.right - room.left) * along), y: Math.round(room[edge]) }
    : { x: Math.round(room[edge]), y: Math.round(room.top + (room.bottom - room.top) * along) }
}

function nearest(room, x, y) {
  var away = { right: room.right - x, left: x - room.left, top: y - room.top, bottom: room.bottom - y }
  return EDGES.reduce(function(a, b) { return away[b] < away[a] ? b : a })
}

function along(room, edge, x, y) {
  var low = flat(edge) ? room.left : room.top, high = flat(edge) ? room.right : room.bottom
  return high > low ? within(((flat(edge) ? x : y) - low) / (high - low), 0, 1) : START
}

function reaches(orb, bin) {
  return Math.hypot(orb.x + orb.width / 2 - bin.x - bin.width / 2, orb.y + orb.height / 2 - bin.y - bin.height / 2) < orb.width * 0.5
}

function parse(text) {
  var saved = null
  try { saved = JSON.parse(text) } catch (e) {}
  var at = saved && typeof saved.along === "number" && isFinite(saved.along) ? within(saved.along, 0, 1) : START
  var size = saved && SIZES[saved.size] ? saved.size : SIZE
  return { edge: saved && EDGES.indexOf(saved.edge) >= 0 ? saved.edge : EDGES[0], along: at, size: size }
}
