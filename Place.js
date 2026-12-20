.pragma library

// Where the bubble can be, as in Omalauncher's BubbleRoom: docked a little over the left or right edge.

var START = 0.6
var OVERHANG = 0.2

function within(v, low, high) { return Math.max(low, Math.min(v, Math.max(low, high))) }

function room(width, height, side, top) {
  return { left: -side * OVERHANG, right: width - side + side * OVERHANG, top: top, bottom: Math.max(top, height - side) }
}

function edge(room, right) { return Math.round(right ? room.right : room.left) }

function height(room, down) { return Math.round(room.top + (room.bottom - room.top) * down) }

function onRight(room, x) { return x > (room.left + room.right) / 2 }

function down(room, y) { return room.bottom > room.top ? within((y - room.top) / (room.bottom - room.top), 0, 1) : START }

function reaches(orb, bin) {
  return Math.hypot(orb.x + orb.width / 2 - bin.x - bin.width / 2, orb.y + orb.height / 2 - bin.y - bin.height / 2) < orb.width * 0.5
}

function parse(text) {
  var saved = null
  try { saved = JSON.parse(text) } catch (e) {}
  var at = saved && typeof saved.down === "number" && isFinite(saved.down) ? within(saved.down, 0, 1) : START
  return { right: !saved || saved.right !== false, down: at }
}
