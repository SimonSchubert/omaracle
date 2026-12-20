#!/usr/bin/env python3
"""Shows and changes Omaracle's shortcut where Omarchy keeps the user's own: an o.bind_hold line in ~/.config/hypr/bindings.lua.

  shortcuts.py show
  shortcuts.py set "SUPER + ALT + A"
  shortcuts.py off

A modifier by itself is held to talk; other keys can be tapped too. Prints one JSON object.
"""
import json
import os
import re
import stat
import sys
import time
from pathlib import Path

import safe

BINDINGS = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "hypr/bindings.lua"
MODIFIERS = {"SHIFT": 1, "CTRL": 4, "ALT": 8, "SUPER": 64}
LONE = {"Super": "SUPER", "Control": "CTRL", "Alt": "ALT", "Shift": "SHIFT"}
# The release has no description, which keeps it out of Omarchy's list of keybindings.
NAME = "Omaracle"
# A modifier has to keep working as one.
LONE_OPTIONS = ", { ignore_mods = true, non_consuming = true }"
# Omarchy binds these by keycode, so that Shift doesn't change which key it is.
CODES = {**{10 + i: str((i + 1) % 10) for i in range(10)}, 20: "minus", 21: "equal", 59: "comma", 60: "period", 61: "slash"}
KEYS = re.compile(r"(?:(?:SUPER|CTRL|ALT|SHIFT) \+ )*(?:code:\d{1,3}|\w+)")
LINE = re.compile(r"""^(\s*o\.bind_hold\(\s*)(["'])([^"']+)\2(.*omaracle (hold|press)\b.*)$""")


class Refused(Exception):
  def __init__(self, why, detail=""):
    self.why, self.detail = why, detail


def split(keys):
  *mods, key = [part.strip() for part in keys.split("+")]
  return sum(MODIFIERS.get({"CONTROL": "CTRL"}.get(m.upper(), m.upper()), 0) for m in set(mods)), key


def lone(keys):
  """The modifier a key is by itself, as Super for Super_R."""
  found = re.fullmatch(r"(Super|Control|Alt|Shift)_[LR]", split(keys)[1], re.I)
  return found and found[1].capitalize()


def label(keys):
  mask, key = split(keys)
  kind = lone(keys)
  if kind:
    key = ("Right " if key[-1] in "Rr" else "Left ") + {"Control": "Ctrl"}.get(kind, kind)
    mask &= ~MODIFIERS[LONE[kind]]
  elif key.lower().startswith("code:"):
    key = CODES.get(int(key[5:]), "key " + key[5:]).capitalize()
  elif len(key) == 1:
    key = key.upper()
  return " + ".join([m.capitalize() for m in ("SUPER", "CTRL", "ALT", "SHIFT") if mask & MODIFIERS[m]] + [key])


def same(bind, keys):
  mask, key = split(keys)
  if bind["submap"] or bind["modmask"] != mask:
    return False
  code = int(key[5:]) if key.lower().startswith("code:") else 0
  if bind["keycode"]:
    return bind["keycode"] == code or CODES.get(bind["keycode"]) == key.lower()
  return bind["key"].lower() == (CODES.get(code) or key).lower()


def find(lines):
  """The indexes of the lines that bind it. Written by hand, there can be several."""
  mine = [i for i, line in enumerate(lines)
          if re.search(r"omaracle (hold|press)\b", line) and not line.lstrip().startswith("--")]
  if not all(LINE.match(lines[i]) for i in mine):
    raise Refused("byhand")
  return mine


def changed(text, keys):
  """The file with one line for these keys, or with no keys none."""
  lines = text.splitlines()
  mine = find(lines)
  if keys:
    kind = "hold" if lone(keys) else "press"
    line = (f'o.bind_hold("{keys}", "{NAME}", "omarchy-shell omaracle {kind}", '
            f'nil, "omarchy-shell omaracle release"{LONE_OPTIONS if lone(keys) else ""})')
    at = len(lines)
    for i in mine:
      start, quote, before, rest, was = LINE.match(lines[i]).groups()
      if was == kind and bool(lone(before)) == bool(lone(keys)):
        line, at = start + quote + keys + quote + rest, i
        break
    else:
      at = mine[0] if mine else at
    lines[at:at + 1] = [line]
    mine = [i for i in mine if i != at]
  return "\n".join(line for i, line in enumerate(lines) if i not in mine) + "\n"


def taken(binds, keys, line):
  """What else the keys do."""
  for bind in binds:
    if bind["release"] and not bind["description"]:
      continue
    if same(bind, keys) and f'"{bind["description"]}"' not in line.replace("'", '"'):
      return bind["description"] or "?"
  return None


def hyprctl(*args):
  return safe.run(["hyprctl", *args], 10).stdout


def live():
  try:
    return json.loads(hyprctl("-j", "binds"))
  except ValueError:
    raise Refused("failed", "hyprctl")


def write(text, before):
  """Replaces the file if it still says what it did before."""
  # It may be a link into the user's dotfiles.
  path = BINDINGS.resolve()
  if safe.read(path) != before:
    raise Refused("failed", "bindings.lua was changed at the same time")
  safe.write(path, text, stat.S_IMODE(path.stat().st_mode))
  hyprctl("reload")


def change(keys):
  if keys and not KEYS.fullmatch(keys):
    raise Refused("unusable")
  before = safe.read(BINDINGS)
  after = changed(before, keys)
  if after == before:
    return
  if keys:
    lines = before.splitlines()
    other = taken(live(), keys, "\n".join(lines[i] for i in find(lines)))
    if other:
      raise Refused("taken", other)
  errors = hyprctl("configerrors").strip()
  try:
    write(after, before)
    deadline = time.monotonic() + 3
    while True:
      new_errors = hyprctl("configerrors").strip()
      bound = not keys or any(same(bind, keys) for bind in live())
      if bound and new_errors in ("", errors):
        return
      if time.monotonic() > deadline or new_errors not in ("", errors):
        raise Refused("failed", new_errors.splitlines()[0][:200] if new_errors not in ("", errors) else "")
      time.sleep(0.1)
  except (OSError, RuntimeError, Refused):
    if safe.read(BINDINGS) == after:
      write(before, after)
    raise


def show():
  lines = safe.read(BINDINGS).splitlines()
  try:
    return {"keys": ", ".join(label(LINE.match(lines[i])[3]) for i in find(lines))}
  except Refused:
    return {"keys": None}


def main(args):
  result = {}
  try:
    if len(args) == 2 and args[0] == "set":
      change(args[1])
    elif args == ["off"]:
      change("")
    elif args != ["show"]:
      sys.exit(__doc__)
  except Refused as refused:
    result = {"error": refused.why, "detail": refused.detail}
  except (OSError, ValueError, RuntimeError) as error:
    result = {"error": "failed", "detail": str(error)}
  try:
    result.update(show())
  except (OSError, ValueError) as error:
    result = {"error": "failed", "detail": str(error)}
  print(json.dumps(result, ensure_ascii=False))
  return 1 if "error" in result else 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
