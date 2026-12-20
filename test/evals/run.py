#!/usr/bin/env python3
"""Talks to the real agent through voice.py and checks what it did. Costs tokens.

  test/evals/run.py [--rounds 3] [--workers 4] [--out results.json] [case...]

Each case runs in a sandbox (bwrap): the disk is read-only, changes in the home folder are thrown away, the desktop can't be
reached, and desk.sh stands in for the commands that would change it. The network is open, which Claude needs. Claude gets a
copy of the login that can't be renewed, since renewing it in the sandbox could end the real one.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import cases

HOME = Path.home()
RUNTIME = f"/run/user/{os.getuid()}"
STAND_INS = """omarchy omarchy-reminder omarchy-theme-set omarchy-theme-current omarchy-restart-shell omarchy-pkg-add omarchy-launch-browser
  omarchy-launch-webapp omarchy-launch-or-focus omarchy-launch-editor omarchy-audio-output-volume omarchy-notification-send hyprctl wl-copy
  wl-paste uwsm-app xdg-open pkexec sudo systemctl systemd-run notify-send wpctl pactl pacman yay adb""".split()
STYLE = {
  "markdown": r"\*\*|`|^#|^\s*[-*•] |^\s*\d+\. |\|.*\|",
  "url": r"https?://|www\.|\w\.(org|com|net)\b",
  "path": r"(?<!\w)[~/][\w.]+/",
  "spelled name": r"\bdot (t ?x ?t|text|p ?y|s ?h|m ?d|p ?d ?f)\b",
  "emoji": "[\U0001F300-\U0001FAFF✅✨]",
  "offer": r"let me know|would you like|want me to|anything else|feel free|happy to|soll ich|möchtest du",
}


def login(folder):
  """A copy of Claude's login without what renews it: where it belongs, the copy, and when it ends."""
  account = subprocess.run(["omarchy-agent-account-home", "claude"], capture_output=True, text=True).stdout.strip()
  real = Path(account or HOME / ".claude") / ".credentials.json"
  if not real.exists():
    return None, None, float("inf")

  def without(value):
    return {k: without(v) for k, v in value.items() if k != "refreshToken"} if isinstance(value, dict) else value
  kept = without(json.loads(real.read_text()))
  copy = folder / "login.json"
  with open(os.open(copy, os.O_WRONLY | os.O_CREAT, 0o600), "w") as file:
    json.dump(kept, file)
  ends = [v["expiresAt"] / 1000 for v in kept.values() if isinstance(v, dict) and "expiresAt" in v]
  return real, copy, min(ends, default=float("inf"))


def sandbox(state, real, copy):
  box = ["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/run", "--dir", RUNTIME, "--chmod", "0700", RUNTIME,
         "--tmpfs", "/tmp", "--ro-bind", HERE / "clients.json", "/tmp/.desk/clients.json", "--bind", state, "/tmp/.desk/state",
         "--overlay-src", HOME, "--tmp-overlay", HOME]
  if Path("/run/systemd/resolve").is_dir():
    box += ["--ro-bind", "/run/systemd/resolve", "/run/systemd/resolve"]
  if copy:
    box += ["--ro-bind", copy, real]
  for name in STAND_INS:
    if os.path.exists(f"/usr/bin/{name}"):
      box += ["--ro-bind", f"/usr/bin/{name}", f"/tmp/.desk/real/{name}", "--ro-bind", HERE / "desk.sh", f"/usr/bin/{name}"]
  # With this limit the kernel doesn't hand crashes in the sandbox to the real system's coredump service.
  return ["prlimit", "--core=1:1", *map(str, box), "--unshare-pid", "--unshare-ipc", "--new-session", "--die-with-parent", "--chdir", str(HOME)]


def environment():
  kept = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "ANTHROPIC", "XDG_CONFIG_HOME", "XDG_STATE_HOME"))
          and k not in ("SSH_AUTH_SOCK", "DISPLAY", "DBUS_SESSION_BUS_ADDRESS")}
  # Connected services are real ones, so they stay out.
  return {**kept, "XDG_RUNTIME_DIR": RUNTIME, "ENABLE_CLAUDEAI_MCP_SERVERS": "false"}


def run(case, number, folder, real, copy, ends):
  name, check = case[0], case[4]
  base = {"name": name, "round": number, "pass": False, "errors": [], "turns": [], "asks": [], "style": []}
  if ends - time.time() < 420:
    return {**base, "skipped": True, "errors": ["the login ends soon; use Claude once, then run this again"]}
  state = folder / f"{name}-{number}"
  state.mkdir()
  try:
    done = subprocess.run([*sandbox(state, real, copy), "python3", "-B", str(HERE / "inside.py"), name],
                          env=environment(), capture_output=True, text=True, timeout=600)
    result = {**base, **json.loads((state / "result.json").read_text())}
  except subprocess.TimeoutExpired:
    return {**base, "errors": ["took longer than 10 minutes"]}
  except (OSError, ValueError):
    return {**base, "errors": ["crashed: " + (done.stderr or done.stdout)[-600:]]}
  log = state / "log"
  result["log"] = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
  result["state"] = {p.name: p.read_text(errors="replace")[:600] for p in state.iterdir() if p.name not in ("log", "result.json")}
  try:
    result["pass"] = bool(check(result))
  except Exception as error:
    result["errors"].append(f"check: {error!r}")
  text = "\n".join(turn["reply"] for turn in result["turns"])
  result["style"] = [kind for kind, pattern in STYLE.items() if re.search(pattern, text, re.M | re.I)]
  return result


def main():
  options = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
  options.add_argument("--rounds", type=int, default=3)
  options.add_argument("--workers", type=int, default=4, help="about 400 MB of memory each")
  options.add_argument("--out", help="where to write everything that was said and done")
  options.add_argument("case", nargs="*", help="only these: " + ", ".join(case[0] for case in cases.CASES))
  options = options.parse_args()
  unknown = set(options.case) - {case[0] for case in cases.CASES}
  if unknown:
    sys.exit("No such case: " + ", ".join(sorted(unknown)))
  if not shutil.which("bwrap"):
    sys.exit("bwrap (bubblewrap) is missing")
  chosen = [case for case in cases.CASES if not options.case or case[0] in options.case]
  with tempfile.TemporaryDirectory(prefix="omaracle-evals-") as folder:
    folder = Path(folder)
    access = login(folder)
    with ThreadPoolExecutor(options.workers) as pool:
      results = list(pool.map(lambda job: run(*job, folder, *access), [(case, i) for i in range(options.rounds) for case in chosen]))
  for case in chosen:
    mine = [r for r in results if r["name"] == case[0]]
    notes = [*dict.fromkeys(note for r in mine for note in [*r["errors"], *("style: " + s for s in r["style"])])]
    print(f"{case[0]:17}", "".join("-" if r.get("skipped") else "P" if r["pass"] else "F" for r in mine), *notes)
  if options.out:
    Path(options.out).write_text(json.dumps(results, ensure_ascii=False, indent=1))
  passed = sum(r["pass"] for r in results)
  print(f"{passed} of {len(results)} passed. Read the replies too (--out): the checks only see part of it.")
  return 0 if passed == len(results) else 1


if __name__ == "__main__":
  sys.exit(main())
