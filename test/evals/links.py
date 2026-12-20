#!/usr/bin/env python3
"""Talks to installed agents through voice.py with a scripted model on this computer, which needs no login and costs nothing.

  links.py [codex pi opencode kilo]

Checks what Omaracle relies on: replies, steps, questions before a change, a refusal with other words, stop, and going on later.
Every agent gets settings of its own in a temporary folder.
"""
import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

VOICE = Path(__file__).resolve().parent.parent.parent / "voice.py"
KEY = {"opencode": "OPENCODE_CONFIG", "kilo": "KILO_CONFIG"}


class Model(BaseHTTPRequestHandler):
  """Says how many requests of the user it knows; "make x" runs `touch x`; "slow" never ends."""

  def log_message(self, *args):
    pass

  def do_POST(self):
    asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
    new = self.path.endswith("/responses")
    items = asked["input"] if new else asked["messages"]
    def text(item):
      content = item.get("content")
      return content if isinstance(content, str) else " ".join(str(c.get("text", "")) for c in content or [])
    said = [text(i) for i in items if i.get("role") == "user" and "REQUEST" in text(i)]
    last = said[-1].split("REQUEST")[-1].split() if said else ["title"]
    names = [t.get("name") or (t.get("function") or {}).get("name") for t in asked.get("tools") or []]
    shell = next((n for n in ("bash", "exec_command", "shell_command", "shell") if n in names), None)
    final = items[-1].get("type") == "function_call_output" or items[-1].get("role") == "tool"
    self.send_response(200)
    self.send_header("Content-Type", "text/event-stream")
    self.end_headers()
    call = None
    if last[0] == "make" and shell and not final:
      command = f"touch {last[1]}"
      call = {"cmd": command} if shell == "exec_command" else {"command": command, "description": f"Make {last[1]}"}
    words = [f"I know {len(said)} requests."] if last[0] != "slow" else ["word "] * 600
    try:
      (self.stream_responses if new else self.stream_chat)(shell, call, words)
    except OSError:
      pass

  def event(self, data):
    name = f"event: {data['type']}\n" if "type" in data else ""
    self.wfile.write(f"{name}data: {json.dumps(data)}\n\n".encode())
    self.wfile.flush()

  def stream_chat(self, shell, call, words):
    def part(delta, finish=None):
      self.event({"id": "c", "object": "chat.completion.chunk", "created": 1, "model": "m", "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
                  **({"usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}} if finish else {})})
    if call:
      part({"role": "assistant", "tool_calls": [{"index": 0, "id": f"t{time.monotonic_ns()}", "type": "function", "function": {"name": shell, "arguments": json.dumps(call)}}]})
      part({}, "tool_calls")
    else:
      for word in words:
        part({"role": "assistant", "content": word})
        time.sleep(0.1 if len(words) > 1 else 0)
      part({}, "stop")
    self.wfile.write(b"data: [DONE]\n\n")

  def stream_responses(self, shell, call, words):
    ident = f"i{time.monotonic_ns()}"
    self.event({"type": "response.created", "response": {"id": "r"}})
    if call:
      item = {"type": "function_call", "id": ident, "call_id": ident, "name": shell, "arguments": json.dumps(call)}
    else:
      item = {"type": "message", "id": ident, "role": "assistant", "content": []}
      self.event({"type": "response.output_item.added", "output_index": 0, "item": item})
      for word in words:
        self.event({"type": "response.output_text.delta", "item_id": ident, "output_index": 0, "content_index": 0, "delta": word})
        time.sleep(0.1 if len(words) > 1 else 0)
      item = {**item, "content": [{"type": "output_text", "text": "".join(words)}]}
    self.event({"type": "response.output_item.done", "output_index": 0, "item": item})
    self.event({"type": "response.completed", "response": {"id": "r", "usage": {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2}}})


def prepare(name, box, port):
  """The agent's own settings, with the scripted model."""
  url = f"http://127.0.0.1:{port}/v1"
  env = {f"XDG_{k}_HOME": str(box / k.lower()) for k in ("CONFIG", "STATE", "DATA", "CACHE")}
  for path in env.values():
    Path(path).mkdir()
  (box / "bin").mkdir()
  (box / "bin/omarchy-default-agent").write_text(f"#!/bin/sh\necho {name}\n")
  (box / "bin/omarchy-default-agent").chmod(0o755)
  env["PATH"] = f"{box}/bin:{os.environ['PATH']}"
  home = box / "home"
  home.mkdir()
  if name == "codex":
    (home / "config.toml").write_text(f'model = "m"\nmodel_provider = "t"\n[model_providers.t]\nname = "t"\nbase_url = "{url}"\nwire_api = "responses"\n')
    env["CODEX_HOME"] = str(home)
  elif name == "pi":
    (home / "models.json").write_text(json.dumps({"providers": {"t": {"baseUrl": url, "apiKey": "x", "api": "openai-completions", "models": [{"id": "m"}]}}}))
    (home / "settings.json").write_text(json.dumps({"defaultProvider": "t", "defaultModel": "m"}))
    env["PI_CODING_AGENT_DIR"] = str(home)
  else:
    (home / "config.json").write_text(json.dumps({"model": "t/m", "small_model": "t/m", "provider": {"t": {
      "npm": "@ai-sdk/openai-compatible", "name": "t", "options": {"baseURL": url, "apiKey": "x"}, "models": {"m": {"name": "m"}}}}}))
    env[KEY[name]] = str(home / "config.json")
  return env


class Talk:
  def __init__(self, env, work, permissions):
    settings = Path(env["XDG_CONFIG_HOME"]) / "omaracle/settings.json"
    settings.parent.mkdir(exist_ok=True)
    settings.write_text(json.dumps({"folder": str(work), "permissions": permissions, "muted": True}))
    self.events, self.log = queue.Queue(), []
    self.process = subprocess.Popen([sys.executable, "-B", str(VOICE)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env={**os.environ, **env})
    threading.Thread(target=lambda: [self.events.put(json.loads(line)) for line in self.process.stdout], daemon=True).start()

  def tell(self, **command):
    self.process.stdin.write(json.dumps(command) + "\n")
    self.process.stdin.flush()

  def until(self, *kinds):
    """The events up to one of these."""
    seen = []
    while True:
      try:
        event = self.events.get(timeout=90)
      except queue.Empty:
        raise AssertionError(f"no {kinds} after {[e for e in seen if e['event'] != 'level'][-6:]}") from None
      seen.append(event)
      if event["event"] in kinds or event["event"] == "error":
        self.log += seen
        if event["event"] == "error" and "error" not in kinds:
          raise AssertionError(f"error: {event}")
        return seen

  def say(self, words, *kinds):
    self.tell(do="say", text=f"REQUEST {words}")
    return self.until(*kinds or ("done",))

  def close(self):
    self.process.stdin.close()
    self.process.wait(20)


def reply(events):
  return "".join(e["text"] for e in events if e["event"] == "text")


def check(name):
  server = ThreadingHTTPServer(("127.0.0.1", 0), Model)
  server.daemon_threads = True
  threading.Thread(target=server.serve_forever, daemon=True).start()
  with tempfile.TemporaryDirectory(prefix="omaracle-links-", ignore_cleanup_errors=True) as folder:
    box, work, talk = Path(folder), Path(folder) / "work", None
    work.mkdir()
    env = prepare(name, box, server.server_port)
    results = []
    def passed(what, good, seen=""):
      results.append((what, bool(good), "" if good else str(seen)[-900:]))
    try:
      talk = Talk(env, work, "manual")
      seen = talk.say("hello")
      passed("replies", reply(seen) == "I know 1 requests." and not seen[-1]["error"], seen)
      seen = talk.say("make one", "ask", "done")
      passed("asks before a change", seen[-1]["event"] == "ask" and not (work / "one").exists(), seen)
      passed("shows the command", "touch one" in seen[-1].get("detail", ""), seen[-1])
      talk.tell(do="answer", id=seen[-1].get("id"), allow=True)
      talk.until("done")
      passed("does it after a yes", (work / "one").exists(), talk.log[-8:])
      talk.say("make two", "ask", "done")
      seen = talk.say("hello again")
      while talk.log[-1]["event"] != "state" or talk.log[-1]["state"] != "idle":
        seen += talk.until("state")
      passed("takes other words for a no", not (work / "two").exists() and "I know" in reply(seen), seen)
      talk.say("slow", "text")
      began = time.monotonic()
      talk.tell(do="cancel")
      passed("stops", not talk.until("done")[-1]["error"] and time.monotonic() - began < 10, talk.log[-5:])
      talk.close()
      talk = Talk(env, work, "auto")
      seen = talk.say("hello")
      passed("goes on with the conversation", reply(seen).startswith("I know ") and reply(seen) != "I know 1 requests.", seen)
      if name != "codex":
        # Codex has a model of OpenAI's review what it does, which isn't there.
        seen = talk.say("make three", "ask", "done")
        passed("doesn't ask for everything in auto", seen[-1]["event"] == "done" and (work / "three").exists(), seen)
    except (AssertionError, OSError, subprocess.TimeoutExpired) as e:
      passed("finished", False, e)
    finally:
      if talk:
        talk.process.terminate()
        talk.process.wait()
      server.shutdown()
  return name, results


if __name__ == "__main__":
  names = sys.argv[1:] or [n for n in ("codex", "pi", "opencode", "kilo") if shutil.which(n)]
  bad = 0
  with ThreadPoolExecutor(2) as pool:
    for name, results in pool.map(check, names):
      for what, good, why in results:
        bad += not good
        print(f"{name}: {'ok' if good else 'FAILED'}  {what}{'  ' + why if why else ''}", flush=True)
  sys.exit(bool(bad))
