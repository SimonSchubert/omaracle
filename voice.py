#!/usr/bin/env python3
"""The voice agent behind the bubble: microphone -> the default dictation app -> the default agent.

Reads one JSON command per line on stdin and writes one JSON event per line on stdout.
"""
import array
import json
import math
import os
import queue
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import wave
from collections import deque
from pathlib import Path

RATE = 16000
CHUNK = 512
HOLD_S = 0.4
SILENCE_S = 1.8
NO_SPEECH_S = 8
LONGEST_S = 300
IDLE_STOP_S = 600
RESUME_S = 12 * 3600
# How long Claude may say nothing: while it thinks, while a tool runs (a command of its own gets up to 10 minutes), after a stop.
SILENT_S = 180
SILENT_TOOL_S = 900
STOP_S = 15
SPEECH = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "omaracle"
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "omaracle/settings.json"
SESSION = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "omaracle-session.json"
RUNTIME = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}")

PROMPT = (
  "You are talking with the user through a voice interface on their Omarchy desktop (Arch Linux with Hyprland): what "
  "they say reaches you as speech-to-text, which can mishear words, and your replies show in a small card and are read aloud. Talk "
  "like a person in a conversation: one to three short sentences, longer only when asked. Answer, then stop: no "
  "preamble, no repeating their question, no offers of further help. Answer in the language the user speaks. Never "
  "use markdown, lists, headings, code blocks, tables, emoji or URLs; say numbers and symbols the way you'd "
  "say them out loud, but write file names as they are, like notes.txt, and name a folder instead of its whole path. For a task with tools, say once in a few words what "
  "you're going to do, then work without talking about each step, and at the end say the outcome in a sentence or "
  "two. Names are what speech-to-text gets wrong most: take what they most likely meant and go ahead, and ask only "
  "when it could be quite different things. Act on the running desktop: the `omarchy` command (`omarchy commands`) "
  "and `hyprctl` control it. Start a program so that it outlives you, with `uwsm-app -- <program>`. Run what takes "
  "longer than a minute in the background, say that it's running, and say the outcome when it's done. For reminders use "
  "`omarchy reminder`. For administrator rights use `pkexec`, which asks the user for the password in a window; `sudo` "
  "can't ask here. You run inside the Omarchy shell, so restarting it ends you: when that's needed, do everything else "
  "first, then run `systemd-run --user --on-active=15 omarchy-restart-shell` and say that it restarts in a moment. "
  "Links, code, addresses and long lists can't be read aloud: open them when the user wants to see them, otherwise copy "
  "them with `wl-copy`, and say which you did. When the user "
  "turns down something you asked to do, don't do it another way: say what you'd do instead or ask."
)

def _only(phrases, fillers):
  """Matches when there is nothing else in it: "yes, but not that one" is no yes."""
  return re.compile(rf"(?:(?:{fillers}) )*(?:(?:{phrases})(?: (?:{fillers}))*(?: |$))+", re.I)


FILLERS = "please|thanks|thank you|bitte|danke|dank dir|por favor|gracias|merci|s'il te plaît|s'il vous plaît|grazie|obrigado|obrigada"
YES = _only(
  "yes|yeah|yep|yup|sure|ok|okay|allow(?: it)?|approved?|go ahead|go for it|do it|do that|please do|fine|alright|all right|absolutely|of course|"
  "sounds good|that's fine|ja|jep|klar|na klar|genau|gerne?|passt|mach das|mach es|mach|mach mal|erlauben|in ordnung|"
  "si|sí|vale|claro|oui|d'accord|sim|pode|certo|va bene", FILLERS)
NO = _only(
  "no|nope|nah|deny|don't|do not|don't do (?:it|that)|do not do (?:it|that)|stop|stop (?:it|that)|cancel|cancel (?:it|that)|never mind|nevermind|"
  "nein|nee|nicht|stopp|hör auf|abbrechen|abbruch|lass (?:es|das)|lieber nicht|non|não|annulla|annule|para|cancela", FILLERS)


def verdict(said):
  """True for a plain yes, False for a plain no, None for anything else."""
  words = " ".join(re.sub(r"[^\w']+", " ", said.replace("’", "'")).split())
  if NO.fullmatch(words):
    return False
  return True if YES.fullmatch(words) else None


def loudness(chunk):
  samples = array.array("h", chunk)
  if not samples:
    return -90.0
  rms = math.sqrt(sum(s * s for s in samples) / len(samples))
  return 20 * math.log10(max(rms, 1) / 32768)


SENTENCE = re.compile(r"[.!?:;](\s|$)|\n")


DOT = {"de": "Punkt", "es": "punto", "fr": "point", "it": "punto", "nl": "punt", "pl": "kropka", "pt": "ponto"}
# How files end: what is said as a word, and what is spelled.
WORDS = "bin conf desktop doc jar json log lua service tar toml yaml zip"
LETTERS = "css csv docx flac gif gz html ini jpeg jpg js kt md mkv mov mp3 mp4 odt ogg pdf png pptx py qml rs sh sql svg ts txt wav webm webp xlsx xml yml"
ENDING = "|".join(sorted((WORDS + " " + LETTERS).split(), key=len, reverse=True))
FOLDERS = re.compile(r"(?<![\w/:.~])(?:(?:~|\.{1,2})?(?:/[\w.+@-]+)+/?|(?:[\w.+@-]+/)+[\w.+@-]+\.(?:" + ENDING + r")\b)", re.I)
FILE = re.compile(r"(?<![\w.])(\.?\w[\w.+-]*)\.(" + ENDING + r")(?!\w)", re.I)
HIDDEN = re.compile(r"(?<![^\s(\"'“„])\.(?=[a-z])", re.I)


def names(text, lang):
  """File names the way one says them, always the same, and of a path only its last part."""
  dot = f" {DOT.get(lang, 'dot')} "

  def last(match):
    path = match[0].rstrip("/.")
    return path.rsplit("/", 1)[-1] + "." * (len(match[0].rstrip("/")) - len(path))

  def file(match):
    ending = match[2] if match[2].lower() in WORDS.split() else " ".join(match[2].upper())
    return match[1].replace(".", dot) + dot + ending
  text = HIDDEN.sub(dot, FILE.sub(file, FOLDERS.sub(last, text)))
  return re.sub(r"(?<=\w)_+(?=\w)", " ", text)


def spoken(text, lang="en"):
  """What's left of a reply for the ear, as in Omalauncher's VoiceSession."""
  for pattern, instead in ((r"```.*?```", " "), (r"\[([^\]]*)\]\([^)]*\)", r"\1"), (r"https?://\S+", "a link")):
    text = re.sub(pattern, instead, text, flags=re.S)
  return " ".join(re.sub(r"[*_#`>|~]", "", names(text.replace("`", ""), lang)).split())


class Mouth:
  """Hands a reply to speaker.py sentence by sentence as it streams in."""

  def __init__(self, events, settings):
    self.events = events
    self.settings = settings
    self.process = None
    self.buffer = ""
    self.busy = False

  @staticmethod
  def installed():
    return (SPEECH / "venv/bin/python").exists() and (SPEECH / "supertonic-3-tts-int8/voice.bin").exists()

  def feed(self, text, lang):
    self.buffer += text
    while (match := SENTENCE.search(self.buffer)) and (match.end() < len(self.buffer) or self.buffer.endswith("\n")):
      self.say(self.buffer[:match.end()], lang)
      self.buffer = self.buffer[match.end():]

  def flush(self, lang):
    text, self.buffer = self.buffer, ""
    self.say(text, lang)

  def start(self):
    if self.process is None and self.installed():
      self.process = subprocess.Popen(
        [str(SPEECH / "venv/bin/python"), "-B", str(Path(__file__).parent / "speaker.py"), str(SPEECH / "supertonic-3-tts-int8")],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
      threading.Thread(target=self._read, args=(self.process,), daemon=True).start()

  def _read(self, process):
    for line in process.stdout:
      self.events.put(("mouth", process, json.loads(line)))
    self.events.put(("mouth", process, {"gone": True, "failed": process.wait() > 0}))

  def _send(self, message):
    try:
      self.process.stdin.write(json.dumps(message) + "\n")
      self.process.stdin.flush()
      return True
    except (OSError, ValueError):
      self.process = None
      return False

  def say(self, text, lang):
    text = spoken(text, lang)
    if not any(c.isalnum() for c in text):
      return
    for _ in range(2):
      self.start()
      if self.process is None:
        return
      if self._send({"say": text, "lang": lang, "voice": self.settings["voice"], "speed": self.settings["speed"]}):
        self.busy = True
        return

  def hush(self):
    self.buffer = ""
    self.busy = False
    if self.process:
      self._send({"stop": True})

  def close(self):
    if self.process:
      self.process.terminate()


class Ear:
  """Tells speech from the room's own noise, and when the speaker has stopped."""

  # Speech goes up and down all the time, a fan or a held chord doesn't: the least change from chunk to chunk, in dB.
  LIVELY = 1.6
  # What is this many dB quieter than the speaker is background. The speaker may get quieter too, by this many dB a second.
  BEHIND = 12
  FADE = 2
  # Soft words can look like background, so with something to hear the end takes this much longer.
  UNSURE_S = 0.7
  # A drum is over sooner than this. Much more, and someone getting quieter is cut off.
  WORD_S = 0.09

  def __init__(self):
    self.floor = None
    self.last = None
    self.moves = deque(maxlen=12)
    self.voice = -90.0
    self.run = 0.0
    self.heard = False
    self.silent = 0.0
    self.unspoken = 0.0
    self.quiet = 0.0
    self.level = 0.0

  def feed(self, db, seconds):
    if self.floor is None:
      self.floor = min(db, -45.0)
    if self.last is not None:
      self.moves.append(min(abs(db - self.last), 12))
    self.last = db
    rising = db > self.floor
    self.floor += (db - self.floor) * (0.01 if rising else 0.3)
    self.floor = max(-75.0, min(self.floor, -35.0))
    sound = db > self.floor + 10 and db > -55
    lively = len(self.moves) > 1 and sum(self.moves) / len(self.moves) >= self.LIVELY
    speech = sound and lively and db > self.voice - self.BEHIND
    self.voice -= self.FADE * seconds
    if speech:
      self.voice = db if self.voice < -80 else max(self.voice, self.voice + (db - self.voice) * 0.35)
    self.run = self.run + seconds if speech else 0.0
    if self.run >= 0.1:
      self.heard = True
    self.silent = 0.0 if sound else self.silent + seconds
    self.unspoken = 0.0 if self.run >= self.WORD_S else self.unspoken + seconds
    self.quiet = max(self.silent, self.unspoken - self.UNSURE_S)
    target = max(0.0, min(1.0, (db - self.floor - 4) / 32))
    self.level += (target - self.level) * (0.6 if target > self.level else 0.25)
    return self.level


def whisper(command, **params):
  with socket.socket(socket.AF_UNIX) as s:
    s.settimeout(5)
    s.connect(str(RUNTIME / "superwhisper/control.sock"))
    s.sendall((json.dumps({"version": 1, "command": command, **params}) + "\n").encode())
    reply = json.loads(s.makefile().readline())
  if reply.get("error"):
    raise RuntimeError(str(reply["error"]))
  return reply


def superwhisper(path):
  """Superwhisper's text for a recording, without it pasting anything, and the language; "" when it heard no words."""
  done = subprocess.run(["superwhisper", "transcribe", str(path)], capture_output=True, text=True, timeout=30)
  try:
    job = json.loads(done.stdout)["session_id"]
  except (ValueError, KeyError, TypeError):
    raise RuntimeError((done.stderr or done.stdout).strip()[:300] or "superwhisper gave no answer")
  end, settled = time.monotonic() + 90, None
  while time.monotonic() < end:
    status = whisper("status")
    last = status.get("last") or {}
    if last.get("session_id") == job:
      return str(last.get("text") or "").strip(), str(last.get("language") or "")
    finished = status.get("phase") not in ("transcribing", "processing", "warming") and (status.get("session_id") or 0) >= job
    if not finished:
      settled = None
    elif settled is None:
      settled = time.monotonic()
    elif time.monotonic() - settled > 1:
      return "", ""
    time.sleep(0.03)
  raise RuntimeError("superwhisper took too long")


NO_WORDS = re.compile(r"\s*(?:[\[(][^\])]*[\])]\s*)*")


HEX_NO_SPEECH = 4


def printed(command, nothing=None):
  done = subprocess.run(command, capture_output=True, text=True, timeout=120)
  if done.returncode and done.returncode == nothing:
    return ""
  if done.returncode:
    lines = [line for line in (done.stderr or done.stdout).splitlines() if line.strip()]
    raise RuntimeError(next((line for line in lines if line.startswith(("Error:", "hex:"))), " ".join(lines[-2:]))[:300])
  return done.stdout


def voxtype(path):
  """Voxtype prints three lines about the file before the text."""
  lines = printed(["voxtype", "--quiet", "transcribe", str(path)]).splitlines()
  start = next((i + 1 for i, line in enumerate(lines) if line.startswith("Processing ")), 0)
  text = " ".join(" ".join(lines[start:]).split())
  return "" if NO_WORDS.fullmatch(text) else text, ""


def hex_(path):
  return " ".join(printed(["hex", "transcribe", str(path)], nothing=HEX_NO_SPEECH).split()), ""


DICTATION = {"superwhisper": superwhisper, "voxtype": voxtype, "hex": hex_}


def step_of(name, tool):
  def base(key):
    return os.path.basename(str(tool.get(key) or "").rstrip("/"))
  if name == "Bash":
    return "run", str(tool.get("description") or tool.get("command") or "")[:80]
  if name == "Read":
    return "read", base("file_path")
  if name == "Write":
    return "write", base("file_path")
  if name in ("Edit", "NotebookEdit"):
    return "edit", base("file_path") or base("notebook_path")
  if name in ("Glob", "Grep"):
    return "search", str(tool.get("pattern") or "")[:60]
  if name == "WebSearch":
    return "web", str(tool.get("query") or "")[:60]
  if name == "WebFetch":
    return "read", str(tool.get("url") or "").split("://")[-1].split("/")[0]
  if name in ("Task", "Agent"):
    return "subtask", str(tool.get("description") or "")[:60]
  return "tool", name[:60]


class Claude:
  """Claude Code over stream-json both ways, as in Omalauncher's ClaudeLink."""

  def __init__(self, events, permissions, folder, resume=None):
    self.events = events
    self.folder = folder
    self.resume = resume
    self.session = None
    self.asked = {}
    self.tools = set()
    self.process = subprocess.Popen(self.command(permissions, resume), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, text=True, cwd=folder, start_new_session=True)
    self.errors = []
    threading.Thread(target=self._read, daemon=True).start()
    threading.Thread(target=self._read_errors, daemon=True).start()
    self._send({"type": "control_request", "request_id": "init", "request": {"subtype": "initialize"}})

  @staticmethod
  def command(permissions, resume=None):
    # `omarchy agent` starts Claude in auto mode too; what auto mode won't decide comes back as a question.
    return ["omarchy-agent-account-exec", "claude", "-p", "--input-format", "stream-json", "--output-format",
            "stream-json", "--verbose", "--include-partial-messages", "--permission-mode", permissions,
            "--permission-prompt-tool", "stdio", "--disallowedTools", "AskUserQuestion,EnterPlanMode,ExitPlanMode,CronCreate,ScheduleWakeup",
            "--append-system-prompt", PROMPT] + (["--resume", resume] if resume else [])

  def _read(self):
    for line in self.process.stdout:
      try:
        event = json.loads(line)
      except ValueError:
        continue
      if isinstance(event, dict):
        self.events.put(("agent", self, event))
    self.process.wait()
    self.events.put(("gone", self, None))

  def _read_errors(self):
    for line in self.process.stderr:
      self.errors = (self.errors + [line.strip()])[-5:]

  def _send(self, message):
    try:
      self.process.stdin.write(json.dumps(message) + "\n")
      self.process.stdin.flush()
    except (OSError, ValueError):
      pass

  def prompt(self, text):
    self._send({"type": "user", "message": {"role": "user", "content": text}})

  def permit(self, permissions):
    self._send({"type": "control_request", "request_id": f"mode{time.monotonic_ns()}",
                "request": {"subtype": "set_permission_mode", "mode": permissions}})

  def interrupt(self):
    self._send({"type": "control_request", "request_id": f"stop{time.monotonic_ns()}", "request": {"subtype": "interrupt"}})

  def answer(self, ask, allow, instead=None):
    tool = self.asked.pop(ask, None)
    if tool is None:
      return
    if allow:
      response = {"behavior": "allow", "updatedInput": tool}
    else:
      response = {"behavior": "deny", "message": f"The user said no, and said: {instead}" if instead else "The user said no to this."}
    self._respond({"subtype": "success", "request_id": ask, "response": response})

  def _respond(self, response):
    self._send({"type": "control_response", "response": response})

  def stop(self):
    try:
      os.killpg(self.process.pid, signal.SIGTERM)
    except OSError:
      pass

  def read(self, event):
    """The overlay's events for one of Claude's."""
    kind, sub = event.get("type"), event.get("parent_tool_use_id") is not None
    if kind == "system":
      if event.get("subtype") == "init":
        self.session = str(event.get("session_id") or "")
        return [{"event": "turn"}]
      if event.get("subtype") == "background_tasks_changed":
        return [{"event": "tasks", "running": len(event.get("tasks") or [])}]
    elif kind == "stream_event" and not sub:
      inner = event.get("event") or {}
      if inner.get("type") == "content_block_delta" and (inner.get("delta") or {}).get("type") == "text_delta":
        return [{"event": "text", "text": inner["delta"].get("text", "")}]
      if inner.get("type") == "content_block_start" and (inner.get("content_block") or {}).get("type") == "text":
        return [{"event": "paragraph"}]
    elif kind == "assistant":
      out = []
      for block in (event.get("message") or {}).get("content") or []:
        if isinstance(block, dict) and block.get("type") == "tool_use":
          verb, what = step_of(str(block.get("name")), block.get("input") or {})
          out.append({"event": "step", "verb": verb, "what": what})
          self.tools.add(block.get("id"))
      return out
    elif kind == "user":
      content = (event.get("message") or {}).get("content")
      for block in content if isinstance(content, list) else ():
        if isinstance(block, dict) and block.get("type") == "tool_result":
          self.tools.discard(block.get("tool_use_id"))
    elif kind == "result":
      self.tools.clear()
      if self.resume and not self.session:
        return [{"event": "lost"}]
      failed = event.get("is_error") and event.get("subtype") != "error_during_execution"
      return [{"event": "done", "error": str(event.get("result") or event.get("subtype"))[:400] if failed else ""}]
    elif kind == "control_cancel_request":
      ask = event.get("request_id")
      if self.asked.pop(ask, None) is not None:
        return [{"event": "unask", "id": ask}]
    elif kind == "control_request":
      ask, request = event.get("request_id"), event.get("request") or {}
      if request.get("subtype") != "can_use_tool":
        self._respond({"subtype": "error", "request_id": ask, "error": "not supported"})
        return []
      name, tool = str(request.get("tool_name")), request.get("input") or {}
      self.asked[ask] = tool
      verb, what = step_of(name, tool)
      detail = next((str(tool[k]) for k in ("command", "file_path", "url", "pattern") if tool.get(k)), "")
      return [{"event": "ask", "id": ask, "verb": verb, "what": what, "detail": detail[:2000]}]
    return []


class Settings:
  ALLOWED = {
    "aloud": lambda v: v in ("always", "spoken"),
    "text": lambda v: v in ("always", "unspoken"),
    "voice": lambda v: type(v) is int and 0 <= v < 10,
    "speed": lambda v: type(v) in (int, float) and 0.5 <= v <= 2,
    "permissions": lambda v: v in ("auto", "manual"),
    "folder": lambda v: isinstance(v, str) and os.path.isabs(v),
    "muted": lambda v: type(v) is bool,
  }

  def __init__(self):
    work = Path.home() / "Work"
    self.values = {"aloud": "spoken", "text": "always", "voice": 0, "speed": 1, "permissions": "auto", "muted": False,
                   "folder": str(work if work.is_dir() else Path.home())}
    for key, value in self.saved().items():
      if key in self.ALLOWED and self.ALLOWED[key](value):
        self.values[key] = value

  @staticmethod
  def saved():
    try:
      saved = json.loads(CONFIG.read_text())
    except (OSError, ValueError):
      return {}
    return saved if isinstance(saved, dict) else {}

  def __getitem__(self, key):
    return self.values[key]

  def put(self, **changes):
    if not all(key in self.ALLOWED and self.ALLOWED[key](value) for key, value in changes.items()):
      return False
    self.values.update(changes)
    # What another version saved stays, and the file may be a link into the user's dotfiles.
    path = CONFIG.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    new = path.with_suffix(".new")
    new.write_text(json.dumps({**self.saved(), **changes}, ensure_ascii=False, indent=2) + "\n")
    new.replace(path)
    return True

  def folder(self):
    return self["folder"] if os.path.isdir(self["folder"]) else str(Path.home())


class Session:
  """The last conversation, to go on with after a break or a restart of the shell."""

  @staticmethod
  def last(folder):
    try:
      saved = json.loads(SESSION.read_text())
      if saved["folder"] == folder and 0 <= time.time() - saved["used"] < RESUME_S:
        return str(uuid.UUID(saved["id"]))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
      pass
    return None

  @staticmethod
  def keep(session, folder):
    SESSION.parent.mkdir(parents=True, exist_ok=True)
    SESSION.write_text(json.dumps({"id": session, "folder": folder, "used": time.time()}))

  @staticmethod
  def drop():
    SESSION.unlink(missing_ok=True)


def default_dictation():
  return subprocess.run(["omarchy-default-dictation"], capture_output=True, text=True).stdout.strip()


def default_agent():
  return subprocess.run(["omarchy-default-agent"], capture_output=True, text=True).stdout.strip()


class Voice:
  def __init__(self):
    self.events = queue.Queue()
    self.agent = None
    self.busy = False
    self.running = 0
    self.prompted = ""
    self.asks = []
    self.state = "idle"
    self.recorder = None
    self.take = 0
    self.settings = Settings()
    self.mouth = Mouth(self.events, self.settings)
    self.speechless = False
    self.told_speechless = False
    self.aloud = False
    self.lang = (os.environ.get("LANG") or "en")[:2]
    self.dictation = ""
    self.held = False
    self.modifier = False
    self.pressed = 0.0
    self.used = self.heard = time.monotonic()
    self.told_silent = False
    self.stopping = None

  def emit(self, event, **fields):
    print(json.dumps({"event": event, **fields}, ensure_ascii=False), flush=True)

  def settle(self):
    self.become("asking" if self.asks else "working" if self.busy else "idle")

  def become(self, state):
    if state != self.state:
      self.state = state
      self.emit("state", state=state)

  def run(self):
    self.tell_settings()
    threading.Thread(target=self._commands, daemon=True).start()
    while True:
      self.watch()
      try:
        kind, *rest = self.events.get(timeout=5 if self.busy else 30)
      except queue.Empty:
        if self.agent and not self.busy and not self.running and self.state == "idle" and time.monotonic() - self.used > IDLE_STOP_S:
          self.forget(idle=True)
        continue
      self.used = time.monotonic()
      if kind == "quit":
        break
      getattr(self, "on_" + kind)(*rest)
    self.drop_recording()
    self.mouth.close()
    if self.agent:
      self.agent.stop()

  def watch(self):
    """Says so when Claude has gone quiet, and ends it only when it ignores a stop too."""
    if not self.busy or not self.agent or self.asks:
      return
    now = time.monotonic()
    if self.stopping is not None and now - self.stopping > STOP_S:
      self.leave()
      self.emit("error", what="stuck", detail="")
      if self.state not in ("listening", "transcribing"):
        self.settle()
    elif not self.told_silent and now - self.heard > (SILENT_TOOL_S if self.agent.tools else SILENT_S):
      self.told_silent = True
      self.emit("error", what="silent", detail="")

  def stirred(self):
    self.heard, self.told_silent = time.monotonic(), False

  def tell_settings(self):
    self.emit("settings", installed=self.mouth.installed() and not self.speechless, speechless=self.speechless, **self.settings.values)

  def speaks(self):
    return self.mouth.installed() and not self.speechless and not self.settings["muted"] and (self.aloud or self.settings["aloud"] == "always")

  def say(self, text, lang):
    self.mouth.say(text, lang)
    if self.mouth.busy:
      self.emit("speaking")

  def change(self, key, value, sample, lang):
    if key == "aloud":
      done = self.settings.put(muted=True) if value == "never" else self.settings.put(aloud=value, muted=False)
    else:
      done = self.settings.put(**{key: value})
    self.tell_settings()
    if not done:
      return
    if self.settings["muted"] and key == "aloud":
      self.hush()
    elif key == "permissions" and self.agent:
      self.agent.permit(value)
    elif key in ("voice", "speed") and sample and self.state not in ("listening", "transcribing"):
      self.hush()
      self.say(sample, lang)

  def hush(self):
    was = self.mouth.busy
    self.mouth.hush()
    if was:
      self.emit("quiet")

  def on_mouth(self, process, event):
    if event.get("failed") and not self.speechless:
      self.speechless = True
      self.tell_settings()
    if process is not self.mouth.process:
      return
    if event.get("word") and self.mouth.busy:
      self.emit("word")
    elif event.get("quiet") or event.get("gone"):
      if event.get("gone"):
        self.mouth.process = None
      if self.mouth.busy:
        self.mouth.busy = False
        self.emit("quiet")

  def _commands(self):
    for line in sys.stdin:
      try:
        command = json.loads(line)
      except ValueError:
        continue
      if isinstance(command, dict):
        self.events.put(("command", command))
    self.events.put(("quit",))

  def on_command(self, command):
    do = command.get("do")
    if do == "press":
      self.held, self.pressed, self.modifier = True, time.monotonic(), command.get("modifier") is True
      if self.state == "listening":
        self.finish()
      elif self.state != "transcribing":
        self.listen()
    elif do == "release":
      long = self.held and time.monotonic() - self.pressed >= HOLD_S
      self.held = False
      if long and self.state == "listening":
        self.finish()
      elif self.modifier and self.state == "listening":
        self.drop_recording()
        self.settle()
    elif do == "finish" and self.state == "listening":
      self.finish()
    elif do == "cancel":
      if self.state == "listening":
        self.drop_recording()
        self.settle()
      elif self.state == "transcribing":
        self.take += 1
        self.settle()
      elif self.mouth.busy and not self.busy:
        self.hush()
      elif self.busy:
        self.interrupt()
    elif do == "end":
      self.drop_recording()
      self.take += 1
      if self.busy:
        self.interrupt()
      if self.running:
        self.leave()
      self.hush()
      self.settle()
    elif do == "hush":
      self.hush()
    elif do == "mute":
      self.settings.put(muted=not self.settings["muted"])
      if self.settings["muted"]:
        self.hush()
      self.tell_settings()
    elif do == "settings":
      if self.speechless:
        # It may have been installed again since. If not, it fails at once.
        self.speechless = False
        self.mouth.start()
      self.tell_settings()
    elif do == "set":
      self.change(str(command.get("key")), command.get("value"), str(command.get("sample") or ""), str(command.get("lang") or self.lang)[:2])
    elif do == "speak":
      if self.speaks() and self.asks:
        self.mouth.flush(self.lang)
        self.say(str(command.get("text") or ""), str(command.get("lang") or self.lang)[:2])
    elif do == "say" and str(command.get("text") or "").strip():
      self.aloud = command.get("aloud") is True
      self.said(str(command["text"]).strip())
    elif do == "answer":
      self.answer(str(command.get("id")), command.get("allow") is True)
    elif do == "new":
      self.drop_recording()
      self.take += 1
      self.forget()
      self.settle()

  def leave(self):
    """Ends the agent and what it runs, but not the conversation."""
    if self.agent:
      self.agent.stop()
    self.agent, self.busy, self.running, self.asks, self.stopping = None, False, 0, [], None

  def forget(self, idle=False):
    self.leave()
    if not idle:
      Session.drop()
    self.hush()
    self.emit("forgotten", idle=idle)

  # ---- listening

  def listen(self):
    self.take += 1
    self.hush()
    self.dictation = default_dictation()
    if self.dictation not in DICTATION or not shutil.which(self.dictation):
      what = "nodictation" if not self.dictation else "missing" if self.dictation in DICTATION else "otherdictation"
      self.emit("error", what=what, detail=self.dictation)
      self.settle()
      return
    self.speechless = False
    if not self.settings["muted"]:
      self.mouth.start()
    command = ["pw-record", "--rate", str(RATE), "--channels", "1", "--format", "s16", "--raw"]
    if self.dictation == "superwhisper":
      try:
        device = whisper("audio_get").get("effectiveDevice")
        if device:
          command += ["--target", str(device)]
      except (OSError, ValueError, RuntimeError):
        pass
    device = os.environ.get("OMARACLE_SOURCE")
    if device:
      command[command.index("--target") + 1 if "--target" in command else len(command):] = \
        [device] if "--target" in command else ["--target", device]
    try:
      self.recorder = subprocess.Popen(command + ["-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except OSError as e:
      self.emit("error", what="microphone", detail=str(e))
      return
    threading.Thread(target=self._record, args=(self.recorder, self.take), daemon=True).start()
    self.become("listening")

  def _record(self, recorder, take):
    ear, sound, started = Ear(), bytearray(), time.monotonic()
    while True:
      chunk = recorder.stdout.read(CHUNK * 2)
      if len(chunk) < CHUNK * 2:
        break
      sound += chunk
      level = ear.feed(loudness(chunk), CHUNK / RATE)
      self.events.put(("level", take, level))
      seconds = len(sound) / 2 / RATE
      if not self.held and (ear.heard and ear.quiet >= SILENCE_S or not ear.heard and seconds >= NO_SPEECH_S) or seconds >= LONGEST_S:
        recorder.terminate()
        break
    recorder.wait()
    if not sound and time.monotonic() - started < 2:
      self.events.put(("recorded", take, None, False))
    else:
      self.events.put(("recorded", take, bytes(sound), ear.heard))

  def on_level(self, take, level):
    if take == self.take and self.state == "listening":
      self.emit("level", level=round(level, 3))

  def finish(self):
    if self.recorder:
      self.recorder.terminate()

  def drop_recording(self):
    if self.recorder:
      self.take += 1
      self.recorder.terminate()
      self.recorder = None

  def on_recorded(self, take, sound, heard):
    if take != self.take:
      return
    self.recorder = None
    if sound is None:
      self.emit("error", what="microphone", detail="")
      self.settle()
    elif not heard:
      self.emit("unheard")
      self.settle()
    else:
      self.become("transcribing")
      threading.Thread(target=self._transcribe, args=(take, sound, DICTATION[self.dictation]), daemon=True).start()

  def _transcribe(self, take, sound, transcribe):
    handle, path = tempfile.mkstemp(prefix="omaracle-", suffix=".wav", dir=RUNTIME)
    try:
      with os.fdopen(handle, "wb") as file, wave.open(file, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes(sound)
      self.events.put(("transcribed", take, *transcribe(path), None))
    except Exception as e:
      self.events.put(("transcribed", take, "", "", str(e)))
    finally:
      os.unlink(path)

  def on_transcribed(self, take, text, lang, error):
    if take != self.take:
      return
    if error:
      self.emit("error", what="dictation", detail=error)
      self.settle()
    elif not text:
      self.emit("unheard")
      self.settle()
    else:
      self.aloud, self.lang = True, lang[:2] or self.lang
      self.said(text)

  # ---- the agent

  def said(self, text):
    answer = verdict(text)
    if self.asks:
      ask = self.asks[0]
      if answer is not None:
        self.answer(ask, answer)
      else:
        self.emit("you", text=text)
        self.answer(ask, False, text)
      return
    if self.busy and answer is False:
      self.interrupt()
      self.settle()
      return
    self.emit("you", text=text)
    agent = default_agent()
    if agent != "claude":
      self.hand_over(agent, text)
      return
    folder = self.settings.folder()
    if self.agent and not self.busy and self.agent.folder != folder:
      self.leave()
    self.prompted = text
    if self.agent or self.start(folder, Session.last(folder)):
      self.busy = True
      self.stirred()
      self.agent.prompt(text)
    self.settle()

  def start(self, folder, resume=None):
    try:
      self.agent = Claude(self.events, self.settings["permissions"], folder, resume)
      return True
    except OSError as e:
      self.emit("error", what="agent", detail=str(e))
      return False

  def hand_over(self, agent, text):
    if not agent:
      self.emit("error", what="noagent", detail="")
    else:
      subprocess.Popen(["omarchy-agent-prompt", text], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, start_new_session=True)
      self.emit("terminal", agent=agent)
    self.settle()

  def interrupt(self):
    self.hush()
    for ask in list(self.asks):
      self.answer(ask, False)
    if self.agent:
      if self.busy and self.stopping is None:
        self.stopping = time.monotonic()
      self.agent.interrupt()

  def answer(self, ask, allow, instead=None):
    if ask not in self.asks:
      return
    self.asks.remove(ask)
    self.stirred()
    self.agent.answer(ask, allow, instead)
    self.emit("unask", id=ask)
    self.settle()

  def on_agent(self, agent, event):
    if agent is not self.agent:
      return
    self.stirred()
    for out in agent.read(event):
      if out["event"] == "lost":
        self.leave()
        Session.drop()
        if self.start(agent.folder):
          self.busy = True
          self.agent.prompt(self.prompted)
        self.settle()
        return
      if out["event"] == "tasks":
        self.running = out["running"]
        continue
      if out["event"] == "turn":
        # Also one that Claude starts by itself, when something in the background is done.
        self.busy = True
        Session.keep(agent.session, agent.folder)
        if self.state not in ("listening", "transcribing"):
          self.settle()
        continue
      if out["event"] == "ask":
        self.asks.append(out["id"])
      elif out["event"] == "unask" and out["id"] in self.asks:
        self.asks.remove(out["id"])
      elif out["event"] == "done":
        self.busy = False
        self.asks = []
        self.stopping = None
        if agent.session:
          Session.keep(agent.session, agent.folder)
      if self.speaks() and self.state not in ("listening", "transcribing"):
        if out["event"] == "text":
          self.mouth.feed(out["text"], self.lang)
        elif out["event"] in ("paragraph", "step", "done"):
          self.mouth.flush(self.lang)
        if self.mouth.busy:
          self.emit("speaking")
      if out["event"] == "text":
        out["aloud"] = self.speaks()
      event = out.pop("event")
      self.emit(event, **out)
      if event == "done" and self.speechless and not self.told_speechless:
        self.told_speechless = True
        self.emit("error", what="speech", detail="")
      if self.state not in ("listening", "transcribing"):
        self.settle()

  def on_gone(self, agent, _):
    if agent is not self.agent:
      return
    detail = " ".join(agent.errors)[-400:]
    was_busy = self.busy
    self.agent, self.busy, self.running, self.asks, self.stopping = None, False, 0, [], None
    if was_busy:
      self.emit("error", what="agent", detail=detail)
    if self.state not in ("listening", "transcribing"):
      self.settle()


if __name__ == "__main__":
  signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
  missing = [p for p in ("pw-record",) if not shutil.which(p)]
  voice = Voice()
  for program in missing:
    voice.emit("error", what="missing", detail=program)
  voice.run()
