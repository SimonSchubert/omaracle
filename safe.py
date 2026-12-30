"""Files, pipes and commands with limits: nothing here waits forever, fills the memory or leaves a file that others can read."""
import json
import os
import selectors
import signal
import stat
import subprocess
import tempfile
import time

MOST = 1024 * 1024
# A line from an agent can hold a whole picture. What it and the user say is shorter.
LINE = 32 * 1024 * 1024
TEXT = 20000


def read(path, most=MOST):
  """The text of an ordinary file that isn't longer than that."""
  with open(os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC), "rb") as file:
    if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
      raise ValueError(f"{path} is not a file")
    data = file.read(most + 1)
  if len(data) > most:
    raise ValueError(f"{path} is too long")
  return data.decode()


def read_object(path):
  try:
    found = json.loads(read(path, 64 * 1024))
  except RecursionError:
    found = None
  if not isinstance(found, dict):
    raise ValueError(f"{path} holds no object")
  return found


def write(path, text, mode=0o600):
  """Replaces a file in one go, so that it is never half written."""
  path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
  handle, new = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
  try:
    with open(handle, "w") as file:
      os.fchmod(file.fileno(), mode)
      file.write(text)
      file.flush()
      os.fsync(file.fileno())
    os.replace(new, path)
  except BaseException:
    os.unlink(new)
    raise


def lines(pipe, most):
  """The lines of a pipe, without those that are longer than that."""
  cut = False
  while line := pipe.readline(most):
    ends = line.endswith("\n")
    if not cut and (ends or len(line) < most):
      yield line
    cut = not ends


class Stopped(RuntimeError):
  pass


def run(command, seconds, most=MOST, stop=None):
  """Like subprocess.run, but ends the command when it takes longer, prints more or stop (an Event) is set."""
  process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
  end = time.monotonic() + seconds
  printed = {process.stdout: bytearray(), process.stderr: bytearray()}
  try:
    with process.stdout, process.stderr, selectors.DefaultSelector() as pipes:
      for pipe in printed:
        pipes.register(pipe, selectors.EVENT_READ)
      while pipes.get_map():
        ready = pipes.select(max(0, min(end - time.monotonic(), 0.05 if stop else 3600)))
        if stop and stop.is_set():
          raise Stopped(f"{command[0]} was stopped")
        if time.monotonic() >= end:
          raise RuntimeError(f"{command[0]} took too long")
        for key, _ in ready:
          chunk = os.read(key.fd, 65536)
          if not chunk:
            pipes.unregister(key.fileobj)
          printed[key.fileobj] += chunk
          if len(printed[key.fileobj]) > most:
            raise RuntimeError(f"{command[0]} printed too much")
    while process.poll() is None:
      if stop and stop.is_set():
        raise Stopped(f"{command[0]} was stopped")
      rem = end - time.monotonic()
      if rem <= 0:
        raise RuntimeError(f"{command[0]} took too long")
      try:
        process.wait(min(0.02, rem) if stop else rem)
      except subprocess.TimeoutExpired:
        pass
  except BaseException:
    # Not waited for yet, so the number can't belong to another process.
    if process.returncode is None:
      os.killpg(process.pid, signal.SIGKILL)
      process.wait()
    raise
  return subprocess.CompletedProcess(command, process.returncode, *(bytes(b).decode(errors="replace") for b in printed.values()))
