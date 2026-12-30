"""The agents Omaracle can talk with: Claude Code, Codex, Pi, and those that speak ACP, the Agent Client Protocol.

Each runs in the background as one process with JSON lines both ways. `read` turns a message of its own into the events
that voice.py and the orb know, as Omalauncher's AgentLink does.
"""
import json
import os
import re
import shutil
import signal
import subprocess
import threading
import time
from functools import partial
from pathlib import Path

import safe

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
REPORTS = "say that it's running, and say the outcome when it's done."
assert REPORTS in PROMPT
# For agents that can't speak up by themselves once a turn is over.
PROMPT_ASKED = PROMPT.replace(REPORTS, "and say that it's running and that the user can ask how it went.")
REFUSED = "The user said no to this."


def refused(instead):
  return f"The user said no, and said: {instead}" if instead else REFUSED


def base(path):
  return os.path.basename(str(path or "").rstrip("/"))


def first(values, *keys):
  return next((v if isinstance(v, str) else json.dumps(v, ensure_ascii=False) for v in map(values.get, keys) if v), "")


def step_of(name, tool):
  if name == "Bash":
    return "run", str(tool.get("description") or tool.get("command") or "")[:80]
  if name == "Read":
    return "read", base(tool.get("file_path"))
  if name == "Write":
    return "write", base(tool.get("file_path"))
  if name in ("Edit", "NotebookEdit"):
    return "edit", base(tool.get("file_path")) or base(tool.get("notebook_path"))
  if name in ("Glob", "Grep"):
    return "search", str(tool.get("pattern") or "")[:60]
  if name == "WebSearch":
    return "web", str(tool.get("query") or "")[:60]
  if name == "WebFetch":
    return "read", str(tool.get("url") or "").split("://")[-1].split("/")[0]
  if name in ("Task", "Agent"):
    return "subtask", str(tool.get("description") or "")[:60]
  return "tool", name[:60]


class Agent:
  """One agent's process. `done` ends a turn, `turn` begins one, `lost` means that the old conversation is gone."""

  def __init__(self, name, events, permissions, folder, resume=None):
    self.name = name
    self.events = events
    self.permissions = permissions
    self.began = "manual" if permissions == "manual" else "auto"
    self.folder = folder
    self.resume = resume
    self.session = None
    self.asked = {}
    self.tools = set()
    self.errors = []
    self.lock = threading.Lock()
    self.ended = False
    self.process = subprocess.Popen(self.command(permissions, resume), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, encoding="utf-8", errors="replace", cwd=folder,
                                    env={**os.environ, **self.environment(permissions)}, start_new_session=True)
    threading.Thread(target=self._read, daemon=True).start()
    threading.Thread(target=self._read_errors, daemon=True).start()
    self.open()

  def environment(self, permissions):
    return {}

  def _read(self):
    for line in safe.lines(self.process.stdout, safe.LINE):
      try:
        event = json.loads(line)
      except ValueError:
        continue
      if isinstance(event, dict):
        self.events.put(("agent", self, event))
    # Its number stays its own until wait(), so that a signal can't reach another process.
    os.waitid(os.P_PID, self.process.pid, os.WEXITED | os.WNOWAIT)
    self.events.put(("gone", self, None))
    self._signal(signal.SIGTERM)
    time.sleep(1)
    self._signal(signal.SIGKILL)
    with self.lock:
      self.ended = True
      self.process.wait()

  def _read_errors(self):
    for line in safe.lines(self.process.stderr, safe.TEXT):
      line = re.sub(r"\x1b\[[0-9;]*m", "", line).strip()
      if line:
        self.errors = (self.errors + [line[:400]])[-5:]

  def _send(self, message):
    try:
      self.process.stdin.write(json.dumps(message) + "\n")
      self.process.stdin.flush()
    except (OSError, ValueError):
      pass

  def _signal(self, number):
    """To the agent and to what it runs."""
    with self.lock:
      if not self.ended:
        try:
          os.killpg(self.process.pid, number)
        except OSError:
          pass

  def stop(self):
    self._signal(signal.SIGTERM)
    kill = threading.Timer(5, self._signal, (signal.SIGKILL,))
    kill.daemon = True
    kill.start()

  def finish(self):
    """Stops it before this process ends itself."""
    self._signal(signal.SIGTERM)
    end = time.monotonic() + 2
    while not self.ended and time.monotonic() < end:
      time.sleep(0.05)
    self._signal(signal.SIGKILL)

  def question(self, ask, step, detail):
    """Nobody should allow what they can't see, unless they chose to allow everything."""
    if self.permissions == "never":
      self.answer(ask, True)
      return []
    if len(detail) > safe.TEXT:
      self.answer(ask, False, "this is too long to show, do it in smaller steps")
      return []
    return [{"event": "ask", "id": ask, "verb": step[0], "what": step[1], "detail": detail}]

  def permit(self, permissions):
    """To allow everything works at once. Only Claude can change the rest while it runs, the others are started again before the next request."""
    self.permissions = "never" if permissions == "never" else self.began

  def left_running(self):
    """How many programs it started still run, for an agent that doesn't tell."""
    return 0


class Claude(Agent):
  """Claude Code over stream-json both ways, as the Agent SDK does it."""

  @staticmethod
  def mode(permissions):
    return "manual" if permissions == "manual" else "auto"

  @staticmethod
  def command(permissions, resume=None):
    # `omarchy agent` starts Claude in auto mode too; what auto mode won't decide comes back as a question.
    return ["omarchy-agent-account-exec", "claude", "-p", "--input-format", "stream-json", "--output-format",
            "stream-json", "--verbose", "--include-partial-messages", "--permission-mode", Claude.mode(permissions),
            "--permission-prompt-tool", "stdio", "--disallowedTools", "AskUserQuestion,EnterPlanMode,ExitPlanMode,CronCreate,ScheduleWakeup",
            "--append-system-prompt", PROMPT] + (["--resume", resume] if resume else [])

  def open(self):
    self._send({"type": "control_request", "request_id": "init", "request": {"subtype": "initialize"}})

  def prompt(self, text):
    self._send({"type": "user", "message": {"role": "user", "content": text}})

  def permit(self, permissions):
    self.permissions = permissions
    self._send({"type": "control_request", "request_id": f"mode{time.monotonic_ns()}",
                "request": {"subtype": "set_permission_mode", "mode": self.mode(permissions)}})

  def interrupt(self):
    self._send({"type": "control_request", "request_id": f"stop{time.monotonic_ns()}", "request": {"subtype": "interrupt"}})

  def answer(self, ask, allow, instead=None):
    tool = self.asked.pop(ask, None)
    if tool is None:
      return
    if allow:
      response = {"behavior": "allow", "updatedInput": tool}
    else:
      response = {"behavior": "deny", "message": refused(instead)}
    self._respond({"subtype": "success", "request_id": ask, "response": response})

  def _respond(self, response):
    self._send({"type": "control_response", "response": response})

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
        return [{"event": "text", "text": str(inner["delta"].get("text") or "")[:safe.TEXT]}]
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
      detail = next((str(tool[k]) for k in ("command", "file_path", "url", "pattern") if tool.get(k)), "") or json.dumps(tool, ensure_ascii=False)
      return self.question(ask, step_of(name, tool), detail)
    return []


class Turns(Agent):
  """An agent that takes one request at a time, once it is ready: what comes in between waits."""

  def __init__(self, *args):
    self.ready = False
    self.turning = False
    self.gap = False
    self.waiting = []
    self.calls = {}
    self.sent = 0
    self.before = None
    super().__init__(*args)

  def prompt(self, text):
    self.waiting.append(text)
    self._next()

  def interrupt(self):
    self.waiting.clear()
    if self.turning:
      self._cancel()

  def _next(self):
    if self.ready and not self.turning and self.waiting:
      if self.before is None:
        self.before = self._programs()
      self.turning, self.gap = True, True
      self._turn(self.waiting.pop(0))

  def _begin(self):
    self.ready = True
    if not self.waiting:
      return [{"event": "done", "error": ""}]
    self._next()
    return [{"event": "turn"}]

  def _end(self, error=""):
    self.turning = False
    self.tools.clear()
    self.asked.clear()
    out = [{"event": "done", "error": " ".join(str(error or "").split())[:400]}]
    if self.waiting:
      self._next()
      out.append({"event": "turn"})
    return out

  def _text(self, text):
    if not text:
      return []
    out = [{"event": "paragraph"}] if self.gap else []
    self.gap = False
    return out + [{"event": "text", "text": text[:safe.TEXT]}]

  def _step(self, step):
    self.gap = True
    return [{"event": "step", "verb": step[0], "what": step[1]}]

  def _ask(self, ask, request, step, detail):
    self.asked[ask] = request
    return self.question(ask, step, str(detail))

  def _programs(self):
    """Everything below the agent's process."""
    children = {}
    try:
      for entry in os.scandir("/proc"):
        if not entry.name.isdigit():
          continue
        try:
          with open(f"/proc/{entry.name}/stat", "rb") as file:
            data = file.read()
          end = data.rfind(b")")
          if end < 0:
            continue
          state, parent = data[end + 2:].split(None, 2)[:2]
          if state != b"Z":
            children.setdefault(int(parent), []).append(int(entry.name))
        except (OSError, ValueError):
          continue
    except OSError:
      return set()
    found, look = set(), [self.process.pid]
    while look:
      new = [pid for pid in children.get(look.pop(), ()) if pid not in found]
      found.update(new)
      look += new
    return found

  def left_running(self):
    return len(self._programs() - self.before) if self.before is not None else 0


class Rpc(Turns):
  """JSON-RPC both ways."""

  HEAD = {}

  def _call(self, method, params, then):
    self.sent += 1
    self.calls[self.sent] = then
    self._send({**self.HEAD, "id": self.sent, "method": method, "params": params})

  def _notify(self, method, params):
    self._send({**self.HEAD, "method": method, "params": params})

  def _reply(self, request, result):
    self._send({**self.HEAD, "id": request, "result": result})

  def read(self, event):
    method, request = event.get("method"), event.get("id")
    if not method:
      then = self.calls.pop(request, None) if isinstance(request, int) else None
      return (then(event.get("result") or {}, event.get("error")) or []) if then else []
    out = self._handle(str(method), request, event.get("params") or {})
    if out is None and request is not None:
      self._send({**self.HEAD, "id": request, "error": {"code": -32601, "message": f"{method} isn't supported"}})
    return out or []

  @staticmethod
  def _why(error):
    data = error.get("data")
    detail = data.get("details") or data.get("message") if isinstance(data, dict) else data if isinstance(data, str) else ""
    return str(detail or error.get("message") or "unknown error")


def acp_step(call):
  raw = call.get("rawInput")
  raw = raw if isinstance(raw, dict) else {}
  kind, title = call.get("kind"), " ".join(str(call.get("title") or "").split())
  path = acp_path(call)
  if kind == "execute" or not kind and raw.get("command"):
    return "run", (first(raw, "description") or title.removeprefix("$ ") or first(raw, "command"))[:80]
  if kind in ("read", "edit", "delete") and path:
    return kind, base(path)
  if kind == "search":
    return "search", (first(raw, "pattern", "query") or title)[:60]
  if kind == "fetch" and raw.get("query"):
    return "web", str(raw["query"])[:60]
  if kind == "fetch" and raw.get("url"):
    return "read", str(raw["url"]).split("://")[-1].split("/")[0]
  return "tool", (title or str(kind or "a tool"))[:60]


def acp_path(call):
  raw = call.get("rawInput")
  named = first(raw, "path", "file_path", "filePath", "target_file") if isinstance(raw, dict) else ""
  parts = [p for key in ("locations", "content") for p in call.get(key) or [] if isinstance(p, dict)]
  return named or next((str(p["path"]) for p in parts if p.get("path")), "")


class Acp(Rpc):
  """ACP has no system prompt, so the first request of a conversation carries it."""

  HEAD = {"jsonrpc": "2.0"}

  def __init__(self, *args, serve, config=None):
    self.serve = serve
    self.config = config
    self.loading = False
    self.primed = False
    self.shown = {}
    # Only Grok tells about its background work and begins a turn by itself once that is done.
    self.tells = False
    self.due = False
    self.own = False
    self.background = 0
    super().__init__(*args)

  def command(self, permissions, resume=None):
    return self.serve(permissions) if callable(self.serve) else self.serve

  def environment(self, permissions):
    if not self.config:
      return {}
    # OpenCode takes a git snapshot of its folder before each turn, which takes minutes in a big one.
    config = {"snapshot": False}
    if permissions == "manual":
      reads = ("read", "grep", "glob", "list", "lsp", "webfetch", "websearch", "todowrite", "todoread", "skill")
      config["permission"] = {"*": "ask", **dict.fromkeys(reads, "allow")}
    return {self.config: json.dumps(config)}

  def open(self):
    # Forms are offered and then declined: without them Hermes asks its questions as permissions.
    can = {"fs": {"readTextFile": False, "writeTextFile": False}, "terminal": False, "elicitation": {"form": {}}}
    self._call("initialize", {"protocolVersion": 1, "clientCapabilities": can}, self._opened)

  def _opened(self, result, error):
    if error:
      return [{"event": "failed", "error": self._why(error)}]
    if self.resume and (result.get("agentCapabilities") or {}).get("loadSession"):
      self.loading = True
      self._call("session/load", {"sessionId": self.resume, "cwd": self.folder, "mcpServers": []}, self._loaded)
    else:
      self._call("session/new", {"cwd": self.folder, "mcpServers": []}, self._created)

  def _loaded(self, result, error):
    self.loading = False
    if error:
      return [{"event": "lost"}]
    self.session, self.primed = self.resume, True
    return self._begin()

  def _created(self, result, error):
    self.session = result.get("sessionId")
    if not self.session:
      return [{"event": "failed", "error": self._why(error or {})}]
    return self._begin()

  def _turn(self, text):
    if not self.primed:
      text = f"({PROMPT if self.name == 'grok' else PROMPT_ASKED})\n\n{text}"
    self.primed = True
    self._call("session/prompt", {"sessionId": self.session, "prompt": [{"type": "text", "text": text}]}, self._ended)

  def _ended(self, result, error):
    return self._end(self._why(error) if error else "")

  def _end(self, error=""):
    self.own = False
    self.shown.clear()
    return super()._end(error)

  def _cancel(self):
    self._notify("session/cancel", {"sessionId": self.session})

  def answer(self, ask, allow, instead=None):
    if ask not in self.asked:
      return
    request, options = self.asked.pop(ask)
    # Never "always": the user said it to this one question.
    pick = next((o for o in options if o.get("kind") == ("allow_once" if allow else "reject_once")), None)
    self._reply(request, {"outcome": {"outcome": "selected", "optionId": pick.get("optionId")} if pick else {"outcome": "cancelled"}})
    if instead:
      self.prompt(refused(instead))

  def _handle(self, method, request, params):
    update = params.get("update") or {}
    if method == "session/update":
      return [] if self.loading else self._update(update)
    if method == "session/request_permission" and request is not None:
      call = self._known(params.get("toolCall") or {})
      raw = call.get("rawInput") if isinstance(call.get("rawInput"), dict) else {}
      detail = first(raw, "command") or acp_path(call) or first(raw, "url", "pattern") or str(call.get("title") or "")
      return self._ask(f"p{request}", (request, params.get("options") or []), acp_step(call), detail)
    if method == "elicitation/create" and request is not None:
      self._reply(request, {"action": "decline"})
      return []
    if method == "_x.ai/session_notification" and not self.loading:
      return self._grok(update)
    return None

  def _known(self, call):
    """What is known about a tool call, as later messages about it leave things out."""
    ident = call.get("toolCallId")
    known = {**self.shown.get(ident, {}), **{k: v for k, v in call.items() if v not in (None, "", [], {})}}
    self.shown[ident] = known
    return known

  def _update(self, update):
    kind, out = update.get("sessionUpdate"), []
    if kind in ("agent_message_chunk", "tool_call") and not self.turning:
      if not self.due:
        return []
      self.due, self.own, self.turning, self.gap = False, True, True, True
      out.append({"event": "turn"})
    if kind == "agent_message_chunk":
      text = str((update.get("content") or {}).get("text") or "")
      # Copilot's note about a file it was allowed to change.
      return out + ([] if re.fullmatch(r"Info: /\S+\s*", text) else self._text(text))
    if kind in ("tool_call", "tool_call_update"):
      ident = update.get("toolCallId")
      was = acp_step(self.shown[ident]) if ident in self.shown else None
      if kind == "tool_call_update" and was is None:
        return out
      step = acp_step(self._known(update))
      if update.get("status") in ("completed", "failed"):
        self.tools.discard(ident)
      elif self.turning:
        self.tools.add(ident)
      if was is None or update.get("kind") and step != was:
        out += self._step(step)
    return out

  def _grok(self, update):
    kind = update.get("sessionUpdate")
    if kind == "background_tasks":
      running = sum(t.get("status") == "running" for t in update.get("tasks") or [])
      self.tells, self.due, self.background = True, self.due or running < self.background, running
      return [{"event": "tasks", "running": running}]
    if kind == "turn_completed" and self.own:
      return self._end()
    return []

  def left_running(self):
    return self.background if self.tells else super().left_running()


class Codex(Rpc):
  """`codex app-server`, which the extensions for editors use."""

  def __init__(self, *args):
    self.turn = None
    self.stopping = False
    self.item = None
    self.acts = {}
    self.files = {}
    super().__init__(*args)

  def command(self, permissions, resume=None):
    return ["omarchy-agent-account-exec", "codex", "app-server"]

  def open(self):
    info = {"name": "omaracle", "title": "Omaracle", "version": "1"}
    self._call("initialize", {"clientInfo": info}, self._opened)

  def _opened(self, result, error):
    if error:
      return [{"event": "failed", "error": self._why(error)}]
    self._notify("initialized", {})
    # "auto" is what `omarchy agent` starts it with, --approve-for-me.
    asks = {"approvalPolicy": "untrusted", "approvalsReviewer": "user"} if self.permissions == "manual" else \
      {"approvalPolicy": "on-request", "approvalsReviewer": "auto_review"}
    params = {"cwd": self.folder, "sandbox": "workspace-write", "developerInstructions": PROMPT_ASKED, **asks}
    if self.resume:
      self._call("thread/resume", {**params, "threadId": self.resume}, self._started)
    else:
      self._call("thread/start", params, self._started)

  def _started(self, result, error):
    self.session = (result.get("thread") or {}).get("id")
    if self.session:
      return self._begin()
    return [{"event": "lost"}] if self.resume else [{"event": "failed", "error": self._why(error or {})}]

  def _turn(self, text):
    self.turn, self.stopping, self.item = None, False, None
    self.acts.clear()
    self.files.clear()
    self._call("turn/start", {"threadId": self.session, "input": [{"type": "text", "text": text}]}, self._turned)

  def _turned(self, result, error):
    if error:
      return self._end(self._why(error))
    self._running((result.get("turn") or {}).get("id"))

  def _running(self, turn):
    if self.turning and turn and not self.turn:
      self.turn = turn
      if self.stopping:
        self._cancel()

  def _cancel(self):
    self.stopping = True
    if self.turn:
      self._call("turn/interrupt", {"threadId": self.session, "turnId": self.turn}, lambda result, error: None)

  def answer(self, ask, allow, instead=None):
    if ask not in self.asked:
      return
    # "cancel" ends the turn too, so that what the user said comes next.
    self._reply(self.asked.pop(ask), {"decision": "accept" if allow else "cancel" if instead else "decline"})
    if instead:
      self.prompt(refused(instead))

  def _handle(self, method, request, params):
    item = params.get("item") or {}
    if method == "turn/started":
      self._running((params.get("turn") or {}).get("id"))
    elif method == "item/agentMessage/delta":
      self.gap = self.gap or self.item != params.get("itemId")
      self.item = params.get("itemId")
      return self._text(str(params.get("delta") or ""))
    elif method == "item/started":
      step = self.step(item)
      if step:
        self.acts[item.get("id")] = step
        self.files[item.get("id")] = "\n".join(f"{self.how(c)} {c.get('path')}" for c in item.get("changes") or [])
        self.tools.add(item.get("id"))
        return self._step(step)
    elif method == "item/completed":
      self.tools.discard(item.get("id"))
    elif method == "turn/completed":
      turn = params.get("turn") or {}
      failed = turn.get("status") == "failed"
      return self._end((turn.get("error") or {}).get("message") or "failed" if failed else "") if self.turning else []
    elif method == "item/commandExecution/requestApproval":
      command = self.unwrap(params.get("command"))
      detail = "\n".join(filter(None, (command, str(params.get("reason") or ""))))
      return self._ask(f"c{request}", request, self.acts.get(params.get("itemId")) or ("run", command[:80]), detail)
    elif method == "item/fileChange/requestApproval":
      return self._ask(f"f{request}", request, self.acts.get(params.get("itemId")) or ("edit", base(params.get("grantRoot"))),
                       "\n".join(filter(None, (self.files.get(params.get("itemId")), str(params.get("grantRoot") or ""), str(params.get("reason") or "")))))
    else:
      return None
    return []

  @staticmethod
  def unwrap(command):
    """`/bin/bash -lc 'ls -la'` is `ls -la`."""
    command = " ".join(command) if isinstance(command, list) else str(command or "").strip()
    found = re.match(r"(?:\S*/)?(?:ba|z)?sh -l?c (.+)$", command, re.S)
    inner = found[1].strip() if found else command
    return inner[1:-1] if found and len(inner) > 1 and inner[0] == inner[-1] and inner[0] in "'\"" else inner

  @staticmethod
  def how(change):
    kind = change.get("kind")
    return {"add": "write", "delete": "delete"}.get(kind.get("type") if isinstance(kind, dict) else kind, "edit")

  def step(self, item):
    kind = item.get("type")
    if kind == "commandExecution":
      actions = item.get("commandActions") or []
      action = actions[0] if len(actions) == 1 else {}
      if action.get("type") == "read":
        return "read", base(action.get("name") or action.get("path"))
      if action.get("type") == "search" and action.get("query"):
        return "search", str(action["query"])[:60]
      return "run", self.unwrap(item.get("command"))[:80]
    if kind == "fileChange":
      changes = item.get("changes") or [{}]
      more = f" +{len(changes) - 1}" if len(changes) > 1 else ""
      return self.how(changes[0]), base(changes[0].get("path")) + more
    if kind == "webSearch":
      return "web", str(item.get("query") or "")[:60]
    if kind == "imageView":
      return "read", base(item.get("path"))
    if kind in ("mcpToolCall", "dynamicToolCall"):
      return "tool", str(item.get("tool") or "")[:60]
    return None


class Pi(Turns):
  """Pi's RPC mode. A conversation is the file that it is kept in."""

  def __init__(self, *args, overlay=()):
    self.overlay = list(overlay)
    self.gated = False
    self.error = ""
    super().__init__(*args)

  def command(self, permissions, resume=None):
    gate = ["--extension", str(Path(__file__).parent / "pi-ask.ts")] if permissions == "manual" else []
    return ["pi", "--mode", "rpc", "--append-system-prompt", PROMPT_ASKED] + gate + self.overlay

  def _call(self, command, then):
    self.sent += 1
    self.calls[f"v{self.sent}"] = then
    self._send({**command, "id": f"v{self.sent}"})

  def open(self):
    if self.resume:
      self._call({"type": "switch_session", "sessionPath": self.resume}, self._switched)
    else:
      self._call({"type": "get_state"}, self._state)

  def _switched(self, response):
    if not response.get("success") or (response.get("data") or {}).get("cancelled"):
      return [{"event": "lost"}]
    self._call({"type": "get_state"}, self._state)

  def _state(self, response):
    state = response.get("data") or {}
    if self.resume and not state.get("messageCount"):
      return [{"event": "lost"}]
    if self.permissions == "manual" and not self.gated:
      return [{"event": "failed", "error": "pi-ask.ts didn't load, so Pi can't ask before a change"}]
    self.session = state.get("sessionFile")
    return self._begin()

  def _turn(self, text):
    self.error = ""
    self._call({"type": "prompt", "message": text}, self._prompted)

  def _prompted(self, response):
    if not response.get("success"):
      return self._end(str(response.get("error") or "unknown error").split("\n\n")[0])
    if (response.get("data") or {}).get("disposition") == "handled":
      return self._end()

  def _cancel(self):
    self._call({"type": "abort"}, lambda response: None)

  def answer(self, ask, allow, instead=None):
    if self.asked.pop(ask, None) is not None:
      self._send({"type": "extension_ui_response", "id": ask, "value": "yes" if allow else refused(instead)})

  def read(self, event):
    kind = event.get("type")
    if kind == "response":
      then = self.calls.pop(event.get("id"), None)
      return (then(event) or []) if then else []
    if kind == "message_update":
      part = event.get("assistantMessageEvent") or {}
      if part.get("type") == "text_start":
        self.gap = True
      elif part.get("type") == "text_delta":
        return self._text(str(part.get("delta") or ""))
    elif kind == "message_end":
      message = event.get("message") or {}
      if message.get("role") == "assistant":
        self.error = str(message.get("errorMessage") or "error") if message.get("stopReason") == "error" else ""
    elif kind == "tool_execution_start":
      self.tools.add(event.get("toolCallId"))
      return self._step(self.step(str(event.get("toolName")), event.get("args") or {}))
    elif kind == "tool_execution_end":
      self.tools.discard(event.get("toolCallId"))
    elif kind == "agent_settled" and self.turning:
      return self._end("" if event.get("aborted") else self.error)
    elif kind == "extension_ui_request":
      return self._dialog(event)
    return []

  def _dialog(self, event):
    if event.get("method") == "setStatus" and event.get("statusKey") == "omaracle":
      self.gated = True
    elif event.get("method") == "input" and event.get("title") == "omaracle":
      request = json.loads(event.get("placeholder") or "{}")
      tool, given = str(request.get("tool")), request.get("input") or {}
      detail = first(given, "command", "path", "url") or json.dumps(given, ensure_ascii=False)
      return self._ask(event.get("id"), True, self.step(tool, given), detail)
    elif event.get("method") in ("select", "confirm", "input", "editor"):
      # Another extension's dialog, which would wait forever.
      self._send({"type": "extension_ui_response", "id": event.get("id"), "cancelled": True})
    return []

  @staticmethod
  def step(tool, given):
    if tool == "bash":
      return "run", first(given, "command")[:80]
    if tool in ("read", "write", "edit"):
      return tool, base(given.get("path"))
    if tool == "ls":
      return "read", base(given.get("path") or ".")
    if tool in ("grep", "find"):
      return "search", first(given, "pattern")[:60]
    return "tool", tool[:60]


def local_model():
  """What has Pi use the local model, or None when it has to be started first, which `omarchy agent` does in a terminal."""
  def out(*command):
    return safe.run(["omarchy-models", *command], 10).stdout
  try:
    pinned = safe.read(Path.home() / ".config/omarchy/defaults/local-model").strip()
  except (OSError, ValueError):
    pinned = ""
  try:
    overlay = out("overlay", "pi", *([pinned] if pinned else [])).splitlines()
    if len(overlay) != 3:
      return None
    if "/" not in pinned:
      status = json.loads(out("status", "--json"))
      model = status["models"][pinned or status["last"]]
      if (model["unit"], model["sub_state"]) != ("active", "running"):
        return None
  except (OSError, ValueError, KeyError, TypeError, RuntimeError):
    return None
  return ["--extension", overlay[0], "--provider", overlay[1], "--model", overlay[2]]


def grok(permissions):
  grok = ["omarchy-agent-account-exec", "grok", "--permission-mode"]
  if permissions != "manual":
    return [*grok, "auto", "agent", "stdio"]
  # Rules in ~/.grok and ~/.claude can allow everything whatever the mode is. A hook that asks goes before them.
  return [*grok, "default", "agent", "--plugin-dir", str(Path(__file__).parent / "grok-ask"), "stdio"]


# The names are those of `omarchy default agent`. The rest of its list has no way to be talked with in the background.
AGENTS = {
  "claude": Claude,
  "codex": Codex,
  "grok": partial(Acp, serve=grok),
  "pi": Pi,
  "local": Pi,
  "opencode": partial(Acp, serve=["opencode", "acp"], config="OPENCODE_CONFIG_CONTENT"),
  "kilo": partial(Acp, serve=["kilo", "acp"], config="KILO_CONFIG_CONTENT"),
  "copilot": partial(Acp, serve=["copilot", "--acp"]),
  "cursor-agent": partial(Acp, serve=["cursor-agent", "acp"]),
  "kimi": partial(Acp, serve=["kimi", "acp"]),
  "qwen": partial(Acp, serve=["qwen", "--acp"]),
  "omp": partial(Acp, serve=["omp", "acp"]),
  "mcode": partial(Acp, serve=["mcode", "acp"]),
  "devin": partial(Acp, serve=["devin", "acp"]),
  "agy": partial(Acp, serve=["agy", "acp"]),
  "hermes": partial(Acp, serve=["hermes-acp"]),
}
# These ask before every change when they are told to. The others have rules of their own.
ASKS = ("claude", "codex", "grok", "pi", "local", "opencode", "kilo")
# These can't tell what is safe: unless told to ask, they just do things.
ACTS = ("pi", "local", "opencode", "kilo")
PROGRAMS = {"local": "pi", "hermes": "hermes-acp"}


def permitted(name, permissions):
  """What the setting means for this agent: one that can't be unsure asks before every change, until the user chose "never"."""
  return "manual" if permissions == "auto" and name in ACTS else permissions


def trouble(name):
  """Why an agent can't be talked with here, or nothing."""
  if name not in AGENTS:
    return "cantask"
  return "" if shutil.which(PROGRAMS.get(name, name)) else "missing"


def start(name, *args):
  """The agent, or None when its local model isn't running."""
  more = {}
  if name == "local":
    more["overlay"] = local_model()
    if more["overlay"] is None:
      return None
  return AGENTS[name](name, *args, **more)
