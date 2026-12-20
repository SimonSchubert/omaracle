"""Whether Omaracle notices speech and its end, with made-up voices and noise. Plays and records nothing.

  ~/.local/share/omaracle/venv/bin/python test/evals/hearing.py
"""
import array, math, random, subprocess, sys
from pathlib import Path
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).parent.parent.parent)); import speaker, voice
sp = speaker.Speaker(voice.SPEECH/"supertonic-3-tts-int8"); sp.load()
random.seed(7); RATE = 16000
def synth(t, lang, v):
  s, rate = sp.make(t, lang, v, 1.0)
  raw = subprocess.run(["ffmpeg","-v","error","-f","f32le","-ar",str(rate),"-ac","1","-i","-","-ar","16000","-f","f32le","-"], input=s.tobytes(), capture_output=True, check=True).stdout
  a = array.array("f", raw); rms = math.sqrt(sum(x*x for x in a)/len(a)); return [x/rms for x in a]
amp = lambda db: 10**(db/20)
def noise(n, db): g, a = random.gauss, amp(db); return [g(0, a) for _ in range(n)]
def listen(sig):
  pcm = array.array("h", [max(-32768, min(32767, int(x*32768))) for x in sig]); ear = voice.Ear()
  for i in range(0, len(pcm)-512, 512):
    ear.feed(voice.loudness(pcm[i:i+512].tobytes()), 512/RATE); t = (i+512)/RATE
    if ear.heard and ear.quiet >= voice.SILENCE_S: return "sent", t
    if not ear.heard and t >= voice.NO_SPEECH_S: return "unheard", t
  return ("open" if ear.heard else "unheard"), len(pcm)/RATE
TX = [("Open the browser and find a good pasta recipe for tonight.", "en"), ("Erinnere mich in zwanzig Minuten an die Pizza.", "de"), ("Stop.", "en"), ("What time is it?", "en")]
clips = [(t, synth(t, l, v)) for t, l in TX for v in (0, 3, 5, 8)]
def trial(clip, sdb, ndb, lead=0.3, tail=4.0):
  a = amp(sdb); sig = noise(int(lead*RATE), ndb)+[x*a for x in clip]+[0.0]*int(tail*RATE); n = noise(len(sig), ndb)
  sig = [x+(y if i >= lead*RATE else 0) for i, (x, y) in enumerate(zip(sig, n))]; end = lead+len(clip)/RATE
  what, t = listen(sig)
  return "ok" if what == "sent" and t > end-0.1 else "cut" if what == "sent" else what
print("rows: speech level; columns: room noise; ok of", len(clips), "then failures")
for sdb in (-20, -30, -38, -45):
  print(sdb, end="  ")
  for ndb in (-75, -60, -50, -42):
    if ndb > sdb-6: print(f"{ndb}: -", end="   "); continue
    rs = [trial(c, sdb, ndb) for _, c in clips]; print(f"{ndb}:", rs.count("ok"), {k: rs.count(k) for k in set(rs)-{"ok"}} or "", end="   ")
  print(flush=True)
print("speaking at once (no lead), -25/-60:", [trial(c, -25, -60, lead=0.0) for _, c in clips].count("ok"), "/", len(clips))
print("pause in the middle of a request, by length:")
pairs = [(synth("Remind me to call", "en", v), synth("my brother tomorrow morning.", "en", v)) for v in (0, 3, 5, 8)]
for p in (0.6, 1.0, 1.4, 1.6, 2.0):
  print(" ", p, "s:", [trial(a+[0.0]*int(p*RATE)+b, -25, -60) for a, b in pairs].count("ok"), "/ 4 kept whole")
def tune(n):
  chords = ((220, 277, 330), (196, 247, 294), (175, 220, 262), (196, 247, 330))
  out = []
  for i in range(n):
    beat, hat = i % (RATE//2) / RATE, i % (RATE//4) / RATE
    out.append(0.25*sum(math.sin(2*math.pi*f*i/RATE) for f in chords[i//(2*RATE) % 4]) + 2*math.exp(-beat*18)*math.sin(2*math.pi*60*beat) + 0.5*math.exp(-hat*60)*random.gauss(0, 1))
  return out
def starting(n): return [random.gauss(0, 1)*amp(-30+30*min(1, max(0, (i/RATE-1)/3))) for i in range(n)]
def news(n):
  said = synth("And now the weather for the weekend, with heavy rain in the north and some sun by the coast.", "en", 7)
  return [said[i % len(said)] for i in range(n)]
print("the end noticed with something else to hear, 20 and 12 dB quieter than the speaker:")
for name, make in (("music", tune), ("a fan starting", starting), ("a television", news)):
  other = make(14*RATE); rms = math.sqrt(sum(x*x for x in other)/len(other)); row = []
  for behind in (20, 12):
    rs = []
    for _, clip in clips:
      sig = [0.0]*int(0.4*RATE)+[x*amp(-22) for x in clip]+[0.0]*(6*RATE); end = 0.4+len(clip)/RATE
      what, t = listen([x+other[i % len(other)]/rms*amp(-22-behind)+random.gauss(0, amp(-68)) for i, x in enumerate(sig)])
      rs.append("ok" if what == "sent" and t > end-0.1 else "cut" if what == "sent" else what)
    row.append(f"{rs.count('ok')} / {len(rs)}" + "".join(f", {k} {rs.count(k)}" for k in ("cut", "open", "unheard") if k in rs))
  print(f"  {name}:", " | ".join(row), flush=True)
def steps():
  s = noise(8*RATE+2000, -62)
  for k in range(0, len(s), 4000):
    for j in range(80): s[k+j] += random.gauss(0, amp(-22))
  return s
def fan():
  s = noise(8*RATE+2000, 0); n = len(s); return [x*amp(-65+25*min(1, i/(n*.4))) for i, x in enumerate(s)]
def music():
  return [amp(-32)*math.sin(2*math.pi*220*i/RATE)*(0.55+0.45*math.sin(2*math.pi*2*i/RATE)) for i in range(8*RATE+2000)]
print("should be ignored:", {n: listen(f())[0] for n, f in (("silence -80", lambda: noise(8*RATE+2000, -80)), ("loud room -45", lambda: noise(8*RATE+2000, -45)), ("typing", steps), ("fan starting", fan), ("music", music))})
