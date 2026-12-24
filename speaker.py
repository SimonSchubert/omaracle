"""Reads text aloud with Supertonic, in a process of its own so the model's memory goes when it exits.

Reads {"say": text, "lang": code, "voice": 0 to 9, "speed": 1.0} or {"stop": true} per line; writes {"word": true} as it speaks and {"quiet": true}
once everything is read.
"""
import array
import json
import os
import queue
import subprocess
import sys
import threading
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


def trim(samples, rate, sentence):
  """Without the half second of silence Supertonic puts around a text."""
  loud = [i for i in range(0, len(samples), 8) if abs(samples[i]) > QUIET]
  if not loud:
    return samples[:0]
  return samples[max(0, loud[0] - rate * 40 // 1000):loud[-1] + rate * (300 if sentence else 150) // 1000]


def faster(samples, rate, speed):
  """The same voice, only faster. Supertonic leaves out words when it's asked to hurry."""
  done = subprocess.run(["ffmpeg", "-v", "error", "-f", "f32le", "-ar", str(rate), "-ac", "1", "-i", "-", "-af", f"atempo={speed}", "-f", "f32le", "-"],
                        input=samples.tobytes(), stdout=subprocess.PIPE, check=True, timeout=30).stdout
  return array.array("f", done)


class Speaker:
  def __init__(self, model):
    self.model = Path(model)
    self.tts = None
    # Sound is large and made faster than it plays.
    self.texts, self.pieces = queue.Queue(), queue.Queue(4)
    self.generation = 0
    self.player = None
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

  def make(self, text, lang, voice, speed):
    config = self.generation_config()
    config.sid, config.speed, config.num_steps = voice, min(speed, 1), 5
    config.extra = {"lang": lang if lang in LANGUAGES else "en"}
    audio = self.tts.generate(text, config)
    samples = array.array("f", audio.samples)
    if speed > 1:
      try:
        samples = faster(samples, audio.sample_rate, speed)
      except (OSError, subprocess.SubprocessError) as e:
        print(f"speaker: not faster: {e!r}", file=sys.stderr, flush=True)
    # Last, so that the silence it leaves is as long at every speed: the sound card may drop the end of what has none.
    return trim(samples, audio.sample_rate, text.rstrip()[-1:] in ENDS), audio.sample_rate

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
        self.pieces.put((*self.make(*text), generation))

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
        for at in range(0, len(samples), rate // 4):
          if generation != self.generation:
            break
          player.stdin.write(samples[at:at + rate // 4].tobytes())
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


if __name__ == "__main__":
  Speaker(sys.argv[1]).run()
