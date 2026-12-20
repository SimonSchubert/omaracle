.pragma library

// What a key press is called in Hyprland's bindings.

var RIGHT = [134, 105, 108, 62]
var TYPED = {}
TYPED[Qt.Key_Space] = "SPACE"
TYPED[Qt.Key_Return] = "RETURN"
TYPED[Qt.Key_Tab] = "TAB"
TYPED[Qt.Key_Backtab] = "TAB"
TYPED[Qt.Key_Backspace] = "BACKSPACE"
TYPED[Qt.Key_Delete] = "DELETE"
TYPED[Qt.Key_Escape] = "ESCAPE"
TYPED[Qt.Key_Home] = "HOME"
TYPED[Qt.Key_End] = "END"
TYPED[Qt.Key_PageUp] = "PAGE_UP"
TYPED[Qt.Key_PageDown] = "PAGE_DOWN"
TYPED[Qt.Key_Left] = "LEFT"
TYPED[Qt.Key_Right] = "RIGHT"
TYPED[Qt.Key_Up] = "UP"
TYPED[Qt.Key_Down] = "DOWN"
var OTHER = {}
OTHER[Qt.Key_Print] = "PRINT"
OTHER[Qt.Key_Insert] = "INSERT"
OTHER[Qt.Key_Pause] = "PAUSE"
OTHER[Qt.Key_Menu] = "MENU"

// "Super_R" for a modifier, "" for any other key. AltGr types characters.
function modifier(key, scanCode) {
  var side = RIGHT.indexOf(scanCode) >= 0 ? "_R" : "_L"
  switch (key) {
  case Qt.Key_Meta: case Qt.Key_Super_L: case Qt.Key_Super_R: return "Super" + side
  case Qt.Key_Control: return "Control" + side
  case Qt.Key_Alt: return "Alt" + side
  case Qt.Key_Shift: return "Shift" + side
  case Qt.Key_AltGr: return "AltGr"
  }
  return ""
}

function lone(name) {
  if (name === "AltGr") return { error: "unusable" }
  return { keys: { Super: "SUPER", Control: "CTRL", Alt: "ALT", Shift: "SHIFT" }[name.slice(0, -2)] + " + " + name }
}

function chord(key, modifiers, scanCode, text) {
  var mods = []
  if (modifiers & Qt.MetaModifier) mods.push("SUPER")
  if (modifiers & Qt.ControlModifier) mods.push("CTRL")
  if (modifiers & Qt.AltModifier) mods.push("ALT")
  var free = mods.length > 0
  if (modifiers & Qt.ShiftModifier) mods.push("SHIFT")

  var name = TYPED[key] || OTHER[key]
  if (key >= Qt.Key_A && key <= Qt.Key_Z) name = String.fromCharCode(key)
  else if (key >= Qt.Key_F1 && key <= Qt.Key_F35) name = "F" + (key - Qt.Key_F1 + 1)
  // Anything else by its place on the keyboard, as Omarchy does for the digits.
  else if (!name && scanCode > 0) name = "code:" + scanCode
  if (!name) return { error: "unusable" }
  if (!free && (TYPED[key] || /[^\x00-\x1f\x7f]/.test(text))) return { error: "needsmod" }
  return { keys: mods.concat([name]).join(" + ") }
}
