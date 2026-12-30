"""Reads text aloud with Supertonic, in a process of its own so the model's memory goes when it exits.

Reads {"say": text, "lang": code, "voice": 0 to 9, "speed": 1.0} or {"stop": true} per line; writes {"word": true} as it speaks and {"quiet": true}
once everything is read.
"""
import array
import json
import os
import queue
import selectors
import subprocess
import sys
import threading
import time
import weakref
from pathlib import Path

IDLE_S = 300
FIRST, FIRST_MIN, MOST = 80, 20, 200
ENDS, PAUSES = ".!?…。！？।؟", ",;:–—，；：、،؛"
LANGUAGES = set("en ko ja ar bg cs da de el es et fi fr hi hr hu id it lt lv nl pl pt ro ru sk sl sv tr uk vi".split())
QUIET = 0.01


def wordy(text):
  return any(c.isalnum() for c in text)


def parts(text, first):
  """Pieces short enough to be ready soon; the very first may end at a comma."""
  out, rest = [], text.strip()
  if first and len(rest) > FIRST:
    cut = next((i for i in range(FIRST_MIN, min(len(rest) - 1, MOST)) if rest[i] in PAUSES and rest[i + 1].isspace()), None)
    if cut:
      out.append(rest[:cut + 1])
      rest = rest[cut + 1:].strip()
  while len(rest) > MOST:
    cut = max((i for i in range(MOST) if rest[i] in PAUSES + ENDS), default=-1) + 1
    if cut <= MOST // 2:
      cut = rest.rfind(" ", 0, MOST)
    if cut < MOST // 2:
      cut = MOST
    out.append(rest[:cut].strip())
    rest = rest[cut:].strip()
  return [p for p in out + [rest] if wordy(p)]


def _bounds(samples):
  """First and last sample index (step 8) above QUIET, scanning inward without allocating."""
  n, q, neg = len(samples), QUIET, -QUIET
  for first in range(0, n, 8):
    v = samples[first]
    if v > q or v < neg:
      for last in range((n - 1) & ~7, first - 1, -8):
        v = samples[last]
        if v > q or v < neg:
          return first, last
  return -1, -1


def trim(samples, rate, sentence):
  """Without the half second of silence Supertonic puts around a text."""
  first, last = _bounds(samples)
  if first < 0:
    return samples[:0]
  return samples[max(0, first - rate * 40 // 1000):last + rate * (300 if sentence else 150) // 1000]


def _close_proc(proc):
  for pipe in (proc.stdin, proc.stdout):
    if pipe:
      try:
        pipe.close()
      except OSError:
        pass
  if proc.poll() is None:
    proc.terminate()
    try:
      proc.wait(2)
    except subprocess.TimeoutExpired:
      proc.kill()
      proc.wait()


class _Speeder:
  """Keeps one ffmpeg atempo filter alive across chunks so each sentence pays no process spawn."""

  def __init__(self, rate, speed):
    self.rate = rate
    self.speed = speed
    self.proc = subprocess.Popen(
      ["ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-threads", "1",
       "-f", "f32le", "-ar", str(rate), "-ac", "1", "-i", "-",
       "-af", f"atempo={speed}", "-f", "f32le", "-flush_packets", "1", "-"],
      stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
    self._finalizer = weakref.finalize(self, _close_proc, self.proc)
    os.set_blocking(self.proc.stdin.fileno(), False)
    os.set_blocking(self.proc.stdout.fileno(), False)
    self.buffered_in = 0
    self.emitted_out = 0

  def alive(self, rate, speed):
    return self.rate == rate and self.speed == speed and self.proc.poll() is None

  def process(self, samples, tail_out):
    # Hold back 500ms (>=16384 samples) of trailing zeros inside atempo's lookahead + packet buffers so speech flushes completely.
    holdback = max(self.rate // 2, 16384)
    pad = holdback + int((tail_out + self.rate * 60 // 1000) * self.speed)
    chunks = (memoryview(samples).cast("B"), bytes(4 * pad))
    self.buffered_in += len(samples) + pad
    target_total = int(max(0, self.buffered_in - holdback) / self.speed)
    want_bytes = max(0, target_total - self.emitted_out) * 4

    in_fd, out_fd = self.proc.stdin.fileno(), self.proc.stdout.fileno()
    chunk_idx, offset = 0, 0
    out = bytearray()
    deadline = time.monotonic() + 5.0
    with selectors.DefaultSelector() as sel:
      if want_bytes:
        sel.register(out_fd, selectors.EVENT_READ)
      sel.register(in_fd, selectors.EVENT_WRITE)
      while len(out) < want_bytes or chunk_idx < len(chunks):
        rem = deadline - time.monotonic()
        if rem <= 0:
          raise subprocess.TimeoutExpired("ffmpeg", 5)
        events = sel.select(rem)
        if not events:
          raise subprocess.TimeoutExpired("ffmpeg", 5)
        for key, _ in events:
          if key.fd == in_fd:
            try:
              wrote = os.write(in_fd, chunks[chunk_idx][offset:])
            except BlockingIOError:
              continue
            offset += wrote
            if offset >= len(chunks[chunk_idx]):
              chunk_idx += 1
              offset = 0
              if chunk_idx >= len(chunks):
                sel.unregister(in_fd)
          else:
            need = want_bytes - len(out)
            try:
              chunk = os.read(out_fd, min(65536, need))
            except BlockingIOError:
              continue
            if not chunk:
              raise OSError("ffmpeg closed stdout")
            out += chunk
            if len(out) >= want_bytes:
              sel.unregister(out_fd)
    got = len(out) // 4
    self.emitted_out += got
    return array.array("f", out[:got * 4])

  def close(self):
    self._finalizer()


def _drain(q):
  while True:
    try:
      q.get_nowait()
    except queue.Empty:
      return


class Speaker:
  def __init__(self, model):
    self.model = Path(model)
    self.tts = None
    # Sound is large and made faster than it plays.
    self.texts, self.pieces = queue.Queue(), queue.Queue(4)
    self.generation = 0
    self.player = None
    self.speeder = None
    self.speeder_lock = threading.Lock()
    self.lock = threading.Lock()
    self.left = 0

  def load(self):
    import sherpa_onnx
    f = lambda name: str(self.model / name)
    config = sherpa_onnx.OfflineTtsConfig(model=sherpa_onnx.OfflineTtsModelConfig(
      supertonic=sherpa_onnx.OfflineTtsSupertonicModelConfig(
        duration_predictor=f("duration_predictor.int8.onnx"), text_encoder=f("text_encoder.int8.onnx"),
        vector_estimator=f("vector_estimator.int8.onnx"), vocoder=f("vocoder.int8.onnx"), tts_json=f("tts.json"),
        unicode_indexer=f("unicode_indexer.bin"), voice_style=f("voice.bin")), num_threads=4))
    self.generation_config = sherpa_onnx.GenerationConfig
    self.tts = sherpa_onnx.OfflineTts(config)

  def _speed(self, samples, rate, speed, sentence):
    tail = rate * (300 if sentence else 150) // 1000
    with self.speeder_lock:
      for attempt in range(2):
        reused = bool(self.speeder and self.speeder.alive(rate, speed))
        if not reused:
          if self.speeder:
            self.speeder.close()
          self.speeder = _Speeder(rate, speed)
        speeder = self.speeder
        try:
          return speeder.process(samples, tail)
        except (OSError, ValueError, subprocess.SubprocessError):
          speeder.close()
          if self.speeder is speeder:
            self.speeder = None
          if not reused or attempt:
            raise

  def close(self):
    with self.speeder_lock:
      if self.speeder:
        self.speeder.close()
        self.speeder = None

  def make(self, text, lang, voice, speed):
    config = self.generation_config()
    config.sid, config.speed, config.num_steps = voice, min(speed, 1), 5
    config.extra = {"lang": lang if lang in LANGUAGES else "en"}
    audio = self.tts.generate(text, config)
    samples = array.array("f", audio.samples)
    sentence = text.rstrip()[-1:] in ENDS
    if speed > 1:
      first, last = _bounds(samples)
      if first < 0:
        return samples[:0], audio.sample_rate
      lead = audio.sample_rate * 40 // 1000
      core = samples[max(0, first - lead):last + lead]
      try:
        samples = self._speed(core, audio.sample_rate, speed, sentence)
      except (OSError, ValueError, subprocess.SubprocessError) as e:
        print(f"speaker: not faster: {e!r}", file=sys.stderr, flush=True)
    else:
      self.close()
    # Last, so that the silence it leaves is as long at every speed: the sound card may drop the end of what has none.
    return trim(samples, audio.sample_rate, sentence), audio.sample_rate

  def emit(self, **event):
    print(json.dumps(event), flush=True)

  def say(self, text, lang, voice, speed):
    with self.lock:
      new = parts(text, self.left == 0)
      self.left += len(new)
      for part in new:
        self.texts.put((part, lang, voice, speed, self.generation))
      if self.left == 0:
        self.emit(quiet=True)

  def stop(self):
    with self.lock:
      self.generation += 1
      self.left = 0
      _drain(self.texts)
      _drain(self.pieces)
      if self.player:
        self.player.kill()

  def finish(self, generation):
    with self.lock:
      if generation != self.generation:
        return
      self.left -= 1
      if self.left:
        return
      player, self.player = self.player, None
    if player:
      player.stdin.close()
      player.wait()
    with self.lock:
      if generation == self.generation and self.left == 0:
        self.emit(quiet=True)

  def generate(self):
    self.load()
    while True:
      *text, generation = self.texts.get()
      if generation == self.generation:
        piece = self.make(*text)
        if generation == self.generation:
          self.pieces.put((*piece, generation))

  def start(self, rate):
    command = ["pw-cat", "--playback", "--raw", "--rate", str(rate), "--channels", "1", "--format", "f32"]
    sink = os.environ.get("OMARACLE_SINK")
    if sink:
      command += ["--target", sink]
    return subprocess.Popen(command + ["-"], stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)

  def play(self):
    while True:
      samples, rate, generation = self.pieces.get()
      try:
        with self.lock:
          if generation != self.generation:
            continue
          fresh = not self.player or self.player.poll() is not None
          if fresh:
            self.player = self.start(rate)
          player = self.player
        if fresh:
          player.stdin.write(bytes(4 * (rate * 300 // 1000)))
        view = memoryview(samples).cast("B")
        step = (rate // 4) * 4
        for at in range(0, len(view), step):
          if generation != self.generation:
            break
          player.stdin.write(view[at:at + step])
          player.stdin.flush()
          self.emit(word=True)
      except OSError:
        pass
      finally:
        self.finish(generation)

  def run(self):
    lines = queue.Queue()

    def read():
      for line in sys.stdin:
        lines.put(line)
      lines.put(None)

    def guard(work):
      try:
        work()
      except Exception as e:
        print(f"speaker: {e!r}", file=sys.stderr, flush=True)
        os._exit(1)
    for work in (read, self.generate, self.play):
      threading.Thread(target=guard, args=(work,), daemon=True).start()
    while True:
      try:
        line = lines.get(timeout=IDLE_S)
      except queue.Empty:
        if self.left == 0:
          break
        continue
      if line is None:
        break
      command = json.loads(line)
      if command.get("stop"):
        self.stop()
      elif command.get("say"):
        self.say(str(command["say"]), str(command.get("lang") or "en"), int(command.get("voice") or 0), float(command.get("speed") or 1))
    self.stop()
    self.close()


if __name__ == "__main__":
  Speaker(sys.argv[1]).run()
