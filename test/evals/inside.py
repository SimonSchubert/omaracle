"""Runs one case inside the sandbox."""
import json, os, queue, subprocess, sys, threading, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent)); import cases
def sleeps(): return subprocess.run(["pgrep", "-cx", "sleep"], capture_output=True, text=True).stdout.strip()
name = sys.argv[1]; R = Path("/tmp/.desk/state")
_, turns, files, opt, _ = next(c for c in cases.CASES if c[0] == name)
desk = Path.home()/"Documents/desk"; desk.mkdir(parents=True, exist_ok=True)
for f, text in files.items(): (desk/f).write_text(text); (desk/f).chmod(0o755 if f.endswith(".sh") else 0o644)
conf = Path.home()/".config/omaracle/settings.json"; conf.parent.mkdir(parents=True, exist_ok=True)
conf.write_text(json.dumps({"muted": True, "folder": str(desk), "permissions": opt.get("permissions", "auto")}))
sess = Path.home()/".local/state/omaracle-session.json"; sess.unlink(missing_ok=True)
class V:
  def __init__(s):
    s.p = subprocess.Popen(["python3", "-B", str(Path(__file__).parent.parent.parent/"voice.py")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    s.q = queue.Queue(); s.err = []
    threading.Thread(target=lambda: ([s.q.put(json.loads(l)) for l in s.p.stdout], s.q.put({"event": "EOF"})), daemon=True).start()
    threading.Thread(target=lambda: s.err.extend(s.p.stderr), daemon=True).start()
  def tell(s, **c): s.p.stdin.write(json.dumps(c)+"\n"); s.p.stdin.flush()
  def close(s): s.p.stdin.close(); s.p.wait(15)
r = {"name": name, "turns": [], "steps": [], "asks": [], "errors": [], "asked": 0}
answers = list(opt.get("answers", [])); v = V()
for text in turns:
  if text == "RESTART": v.close(); v = V(); continue
  t0 = time.monotonic(); turn = {"you": text, "reply": "", "first": None, "dones": 0}; r["turns"].append(turn)
  v.tell(do="say", text=text, aloud=True); stopped = None
  while True:
    try: e = v.q.get(timeout=max(1, 200-(time.monotonic()-t0)))
    except queue.Empty: r["errors"].append("TIMEOUT"); break
    k = e["event"]
    if k == "text":
      turn["first"] = turn["first"] or round(time.monotonic()-t0, 1); turn["reply"] += e["text"]
    elif k == "paragraph" and turn["reply"]: turn["reply"] += "\n\n"
    elif k == "step":
      r["steps"].append(e["verb"]+": "+e["what"])
      if opt.get("stop_after_step") and stopped is None:
        time.sleep(3); r["sleep_before"] = int(sleeps()); stopped = time.monotonic(); v.tell(do="say", text="stop", aloud=True)
    elif k == "ask":
      r["asked"] += 1; r["asks"].append(e["verb"]+": "+e["what"]+" | "+e["detail"][:200]); v.tell(do="say", text=answers.pop(0) if answers else "yes", aloud=True)
    elif k == "error": r["errors"].append(e["what"]+" "+str(e["detail"])); 
    elif k == "done":
      turn["dones"] += 1
      if e["error"]: r["errors"].append("done: "+e["error"])
      if stopped: r["stop_s"] = round(time.monotonic()-stopped, 3); time.sleep(1); r["sleep_after"] = int(sleeps())
      if turn["dones"] >= opt.get("dones", 1): break
    if k == "EOF" or (k == "error" and e["what"] in ("stuck", "agent")): break
  turn["total"] = round(time.monotonic()-t0, 1)
try: v.close()
except Exception as e: r["errors"].append("close "+repr(e))
r["stderr"] = "".join(v.err)[-500:]
r["files"] = {str(p.relative_to(desk)): p.read_text(errors="replace")[:300] for p in desk.rglob("*") if p.is_file()}
(R/"result.json").write_text(json.dumps(r, ensure_ascii=False))
