import json
import math
import queue
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).parent.parent))
import shortcuts
import speaker
import voice


def agent():
  it = voice.Claude.__new__(voice.Claude)
  it.asked, it.tools, it.sent, it.resume, it.session = {}, set(), [], None, None
  it._send = it.sent.append
  return it


class Verdict(unittest.TestCase):
  def test_yes_no_and_neither(self):
    for said in ("Yes.", "Yeah, go ahead", "ja", "Okay!"):
      self.assertIs(voice.verdict(said), True, said)
    for said in ("No.", "stop", "Nein.", "never mind"):
      self.assertIs(voice.verdict(said), False, said)
    for said in ("No, put it in Downloads", "yesterday's notes", "jagged", "open the browser"):
      self.assertIsNone(voice.verdict(said), said)

  def test_a_yes_with_anything_else_is_none(self):
    for said in ("Okay, cancel.", "ok wait", "ok no", "Yes, but not the second file.", "sure but use the trash instead",
                 "ja aber nicht alle", "yes what does it delete", "do it later", ""):
      self.assertIsNone(voice.verdict(said), said)
    for said in ("No, thank you.", "Don’t do it!", "please stop", "no no no", "hör auf"):
      self.assertIs(voice.verdict(said), False, said)
    for said in ("Yes please.", "okay danke", "please do"):
      self.assertIs(voice.verdict(said), True, said)


class Ears(unittest.TestCase):
  def feed(self, ear, db, seconds, swing=0):
    for i in range(int(seconds / 0.032)):
      ear.feed(db + swing * math.sin(i), 0.032)

  def test_room_noise_is_not_speech(self):
    ear = voice.Ear()
    self.feed(ear, -50, 5)
    self.assertFalse(ear.heard)

  def test_speech_then_silence(self):
    ear = voice.Ear()
    self.feed(ear, -60, 0.5)
    self.feed(ear, -25, 1, 5)
    self.assertTrue(ear.heard)
    self.assertLess(ear.quiet, 0.1)
    self.assertGreater(ear.level, 0.5)
    self.feed(ear, -60, voice.SILENCE_S + 0.1)
    self.assertGreaterEqual(ear.quiet, voice.SILENCE_S)

  def test_speaking_at_once(self):
    ear = voice.Ear()
    self.feed(ear, -22, 0.5, 5)
    self.assertTrue(ear.heard)

  def test_a_fan_starting_is_not_speech(self):
    ear = voice.Ear()
    self.feed(ear, -65, 0.5)
    for i in range(100):
      ear.feed(-65 + i * 0.3, 0.032)
    self.feed(ear, -35, 3, 0.3)
    self.assertFalse(ear.heard)

  def test_a_drum_does_not_keep_it_listening(self):
    ear = voice.Ear()
    self.feed(ear, -20, 1, 5)
    for _ in range(6):
      self.feed(ear, -22, 0.07, 5)
      self.feed(ear, -45, 0.45, 4)
    self.assertGreaterEqual(ear.quiet, voice.SILENCE_S)

  def test_the_end_is_noticed_over_music(self):
    ear = voice.Ear()
    self.feed(ear, -42, 0.5, 4)
    self.feed(ear, -20, 1, 5)
    self.feed(ear, -42, voice.SILENCE_S + ear.UNSURE_S + 0.1, 4)
    self.assertTrue(ear.heard)
    self.assertGreaterEqual(ear.quiet, voice.SILENCE_S)

  def test_loudness(self):
    tone = voice.array.array("h", [int(16384 * math.sin(i / 5)) for i in range(512)])
    self.assertAlmostEqual(voice.loudness(tone.tobytes()), -9, delta=0.5)


class ClaudeEvents(unittest.TestCase):
  def test_text_only_from_the_main_agent(self):
    delta = {"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "hi"}}}
    self.assertEqual(agent().read(delta), [{"event": "text", "text": "hi"}])
    self.assertEqual(agent().read({**delta, "parent_tool_use_id": "t"}), [])

  def test_ask_then_yes_returns_the_input(self):
    it, tool = agent(), {"command": "rm x", "description": "Remove x"}
    ask = it.read({"type": "control_request", "request_id": "r", "request": {"subtype": "can_use_tool", "tool_name": "Bash", "input": tool}})
    self.assertEqual(ask, [{"event": "ask", "id": "r", "verb": "run", "what": "Remove x", "detail": "rm x"}])
    it.answer("r", True)
    self.assertEqual(it.sent[-1]["response"]["response"], {"behavior": "allow", "updatedInput": tool})
    it.answer("r", True)
    self.assertEqual(len(it.sent), 1)

  def test_refusal_carries_what_was_said(self):
    it = agent()
    it.asked["r"] = {}
    it.answer("r", False, "use trash instead")
    self.assertIn("use trash instead", it.sent[-1]["response"]["response"]["message"])

  def test_failed_result(self):
    self.assertEqual(agent().read({"type": "result", "is_error": True, "result": "no login"}), [{"event": "done", "error": "no login"}])


class Conversation(unittest.TestCase):
  def setUp(self):
    folder = tempfile.TemporaryDirectory()
    self.addCleanup(folder.cleanup)
    state = mock.patch.object(voice, "CONFIG", Path(folder.name) / "state/settings.json")
    state.start()
    self.addCleanup(state.stop)
    session = mock.patch.object(voice, "SESSION", Path(folder.name) / "state/session.json")
    session.start()
    self.addCleanup(session.stop)
    self.voice = voice.Voice()
    self.out = []
    self.voice.emit = lambda event, **f: self.out.append((event, f))
    self.voice.agent = mock.Mock(spec=voice.Claude, session=None, folder="/")
    self.voice.mouth = mock.Mock(spec=voice.Mouth, busy=False)

  def test_words_that_are_no_answer_refuse_and_are_passed_on(self):
    self.voice.busy, self.voice.asks = True, ["r"]
    self.voice.said("put it in Downloads")
    self.voice.agent.answer.assert_called_once_with("r", False, "put it in Downloads")

  def test_stop_interrupts_a_task(self):
    self.voice.busy = True
    self.voice.said("Stop.")
    self.voice.agent.interrupt.assert_called_once()
    self.voice.agent.prompt.assert_not_called()

  def test_other_agents_open_in_the_terminal(self):
    with mock.patch.object(voice, "default_agent", return_value="codex"), mock.patch.object(voice.subprocess, "Popen") as popen:
      self.voice.said("--help; rm x")
    self.assertEqual(popen.call_args[0][0], ["omarchy-agent-prompt", "--help; rm x"])
    self.assertIn(("terminal", {"agent": "codex"}), self.out)

  def test_a_tap_listens_until_silence_and_a_hold_until_release(self):
    self.voice.listen = lambda: self.voice.become("listening")
    self.voice.finish = mock.Mock()
    with mock.patch.object(voice.time, "monotonic", side_effect=[10, 10.1, 20, 21]):
      self.voice.on_command({"do": "press"})
      self.voice.on_command({"do": "release"})
      self.voice.finish.assert_not_called()
      self.voice.become("idle")
      self.voice.on_command({"do": "press"})
      self.voice.on_command({"do": "release"})
    self.voice.finish.assert_called_once()

  def test_a_modifier_sends_after_a_hold_and_does_nothing_after_a_tap(self):
    self.voice.listen = lambda: self.voice.become("listening")
    self.voice.finish, self.voice.drop_recording = mock.Mock(), mock.Mock()
    with mock.patch.object(voice.time, "monotonic", side_effect=[10, 10.1, 20, 21]):
      self.voice.on_command({"do": "press", "modifier": True})
      self.voice.on_command({"do": "release"})
      self.voice.finish.assert_not_called()
      self.voice.drop_recording.assert_called_once()
      self.assertEqual(self.voice.state, "idle")
      self.voice.on_command({"do": "press", "modifier": True})
      self.voice.on_command({"do": "release"})
    self.voice.finish.assert_called_once()

  def test_closing_the_bubble_stops_everything_but_keeps_the_conversation(self):
    agent, self.voice.busy, self.voice.asks, self.voice.state = self.voice.agent, True, ["r"], "asking"
    self.voice.on_command({"do": "end"})
    agent.answer.assert_called_once_with("r", False, None)
    agent.interrupt.assert_called_once()
    agent.stop.assert_not_called()
    self.assertIs(self.voice.agent, agent)

  def test_a_dropped_recording_is_never_sent(self):
    self.voice.state, self.voice.recorder, take = "listening", mock.Mock(), self.voice.take
    self.voice.on_command({"do": "cancel"})
    self.voice.on_recorded(take, b"\0" * 100, True)
    self.assertEqual(self.voice.state, "idle")
    self.voice.agent.prompt.assert_not_called()

  def reply(self, *events):
    self.voice.busy, self.voice.state = True, "working"
    self.voice.agent.read = lambda event: [dict(event)]
    for event in events:
      self.voice.on_agent(self.voice.agent, event)

  def test_only_replies_to_spoken_words_are_read_aloud(self):
    self.reply({"event": "text", "text": "Hi."}, {"event": "done", "error": ""})
    self.voice.mouth.feed.assert_not_called()
    self.voice.aloud = True
    self.reply({"event": "text", "text": "Hi."}, {"event": "done", "error": ""})
    self.voice.mouth.feed.assert_called_once()
    self.voice.mouth.flush.assert_called_once()
    self.voice.on_command({"do": "mute"})
    self.reply({"event": "text", "text": "Hi."})
    self.voice.mouth.feed.assert_called_once()

  def test_a_question_read_aloud_shows_as_speaking(self):
    self.voice.aloud, self.voice.asks, self.voice.mouth.busy = True, ["r"], True
    self.voice.on_command({"do": "speak", "text": "May I?", "lang": "en"})
    self.voice.mouth.say.assert_called_once_with("May I?", "en")
    self.assertIn(("speaking", {}), self.out)

  def test_talking_silences_the_reply(self):
    self.voice.mouth.busy = True
    self.voice.agent = None
    with mock.patch.object(voice, "default_dictation", return_value="superwhisper"), \
         mock.patch.object(voice.shutil, "which", return_value="/usr/bin/superwhisper"), \
         mock.patch.object(voice, "whisper", side_effect=OSError), mock.patch.object(voice.subprocess, "Popen", side_effect=OSError):
      self.voice.on_command({"do": "press"})
    self.voice.mouth.hush.assert_called_once()

  ID = "69e29f46-ef53-45b8-844c-59c6da64ad22"

  def events(self, *events):
    """Claude's own events, read by a real Claude without its process."""
    it = agent()
    it.resume, it.session, it.folder, it.stop, it.interrupt = None, None, "/work", mock.Mock(), mock.Mock()
    self.voice.agent = it
    for event in events:
      self.voice.on_agent(it, event)
    return it

  TURN = {"type": "system", "subtype": "init", "session_id": ID}
  TASK = {"type": "system", "subtype": "background_tasks_changed", "tasks": [{"task_id": "a"}]}
  DONE = {"type": "result", "subtype": "success"}

  def test_a_turn_of_its_own_counts_as_work_and_can_be_stopped(self):
    it = self.events(self.TURN, self.TASK, self.DONE)
    self.assertEqual((self.voice.state, self.voice.running), ("idle", 1))
    self.voice.on_agent(it, {**self.TASK, "tasks": []})
    self.voice.on_agent(it, self.TURN)
    self.assertEqual((self.voice.state, self.voice.running), ("working", 0))
    self.voice.said("stop")
    it.interrupt.assert_called_once()

  def idle(self):
    waits = [voice.queue.Empty(), ("quit",)]
    self.voice.tell_settings = lambda: None
    self.voice._commands = lambda: None
    self.voice.used = voice.time.monotonic() - voice.IDLE_STOP_S - 1
    with mock.patch.object(self.voice.events, "get", side_effect=waits):
      self.voice.run()

  def test_idle_waits_for_the_background(self):
    self.events(self.TURN, self.TASK, self.DONE)
    self.idle()
    self.assertNotIn("forgotten", [event for event, _ in self.out])
    self.events(self.TURN, {**self.TASK, "tasks": []}, self.DONE)
    self.idle()
    self.assertIn(("forgotten", {"idle": True}), self.out)
    self.assertEqual(voice.Session.last("/work"), self.ID)

  def test_dropping_the_orb_ends_the_background_but_not_the_conversation(self):
    it = self.events(self.TURN, self.TASK, self.DONE)
    self.voice.on_command({"do": "end"})
    it.stop.assert_called_once()
    self.assertEqual(voice.Session.last("/work"), self.ID)

  def test_a_conversation_goes_on_until_a_new_one_or_too_late(self):
    self.events(self.TURN, self.DONE)
    self.assertIsNone(voice.Session.last("/other"))
    with mock.patch.object(voice.time, "time", return_value=voice.time.time() + voice.RESUME_S + 1):
      self.assertIsNone(voice.Session.last("/work"))
    self.voice.on_command({"do": "new"})
    self.assertIsNone(voice.Session.last("/work"))
    for broken in ("{", "[]", "null", '{"id": "--x", "folder": "/work", "used": 0}'):
      voice.SESSION.write_text(broken)
      self.assertIsNone(voice.Session.last("/work"))

  def test_a_lost_conversation_starts_a_new_one_with_the_same_words(self):
    voice.Session.keep(self.ID, "/work")
    it = self.events()
    it.resume, self.voice.busy, self.voice.prompted = self.ID, True, "hello"
    with mock.patch.object(voice, "Claude") as claude:
      self.voice.on_agent(it, {"type": "result", "subtype": "error_during_execution", "is_error": True})
    claude.assert_called_once_with(self.voice.events, "auto", "/work", None)
    claude.return_value.prompt.assert_called_once_with("hello")
    self.assertEqual(self.voice.state, "working")
    self.assertNotIn("done", [event for event, _ in self.out])

  def put(self, key, value):
    self.voice.on_command({"do": "set", "key": key, "value": value, "sample": "Hi.", "lang": "en"})

  def test_settings_are_saved_and_only_sensible_ones(self):
    self.put("voice", 7)
    self.put("speed", 1.25)
    for key, wrong in (("voice", 10), ("voice", True), ("speed", "fast"), ("permissions", "bypassPermissions"), ("folder", "Work"), ("nope", 1)):
      self.put(key, wrong)
    saved = voice.Settings()
    self.assertEqual((saved["voice"], saved["speed"], saved["permissions"]), (7, 1.25, "auto"))
    self.assertNotIn("nope", saved.values)

  def test_a_broken_settings_file_falls_back(self):
    voice.CONFIG.parent.mkdir(parents=True)
    for text in ("{", "[]", "null", '{"voice": 99, "muted": true}'):
      voice.CONFIG.write_text(text)
      self.assertEqual(voice.Settings()["voice"], 0)
    self.assertTrue(voice.Settings()["muted"])

  def test_what_another_version_saved_stays(self):
    real = voice.CONFIG.parent / "dotfile"
    real.parent.mkdir(parents=True)
    real.write_text('{"voice": 3, "text": "newer", "newkey": "x"}')
    voice.CONFIG.symlink_to(real)
    self.voice.settings = voice.Settings()
    self.assertEqual(self.voice.settings["text"], "always")
    self.put("speed", 1.5)
    self.assertTrue(voice.CONFIG.is_symlink())
    self.assertEqual(json.loads(real.read_text()), {"voice": 3, "text": "newer", "newkey": "x", "speed": 1.5})

  def errors(self):
    return [f["what"] for event, f in self.out if event == "error"]

  def later(self, seconds):
    with mock.patch.object(voice.time, "monotonic", return_value=voice.time.monotonic() + seconds):
      self.voice.watch()

  def test_silence_is_said_once_and_ends_nothing(self):
    it = self.events(self.TURN)
    self.later(voice.SILENT_S - 1)
    self.assertEqual(self.errors(), [])
    self.later(voice.SILENT_S + 1)
    self.later(voice.SILENT_S + 2)
    self.assertEqual(self.errors(), ["silent"])
    it.stop.assert_not_called()

  def test_a_running_tool_may_take_longer(self):
    it = self.events(self.TURN, {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t", "name": "Bash", "input": {}}]}})
    self.later(voice.SILENT_S + 1)
    self.assertEqual(self.errors(), [])
    self.voice.on_agent(it, {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t"}]}})
    self.later(voice.SILENT_S + 1)
    self.assertEqual(self.errors(), ["silent"])

  def test_a_question_waits_for_the_user(self):
    self.events(self.TURN)
    self.voice.asks = ["r"]
    self.later(voice.SILENT_TOOL_S + 1)
    self.assertEqual(self.errors(), [])

  def test_an_agent_that_ignores_stop_is_ended_but_not_the_conversation(self):
    it = self.events(self.TURN)
    self.voice.said("stop")
    self.later(voice.STOP_S + 1)
    it.stop.assert_called_once()
    self.assertEqual((self.errors(), self.voice.state), (["stuck"], "idle"))
    self.assertEqual(voice.Session.last("/work"), self.ID)

  def test_an_agent_that_stops_is_left_running(self):
    it = self.events(self.TURN)
    self.voice.said("stop")
    self.voice.on_agent(it, self.DONE)
    self.voice.on_agent(it, self.TURN)
    self.later(voice.STOP_S + 1)
    it.stop.assert_not_called()

  def test_a_voice_that_fails_is_said_once_and_the_text_shows(self):
    self.voice.aloud = True
    self.voice.mouth.process = None
    self.voice.on_mouth(None, {"gone": True, "failed": True})
    self.reply({"event": "text", "text": "Hi."}, {"event": "done", "error": ""}, {"event": "done", "error": ""})
    self.assertIn(("text", {"text": "Hi.", "aloud": False}), self.out)
    self.assertEqual(self.errors(), ["speech"])
    self.voice.on_command({"do": "settings"})
    self.voice.mouth.start.assert_called_once()
    self.assertTrue(self.voice.speaks())

  def test_picking_a_voice_plays_a_sample(self):
    self.put("voice", 3)
    self.voice.mouth.say.assert_called_once_with("Hi.", "en")

  def test_always_reads_typed_requests_and_never_mutes(self):
    self.put("aloud", "always")
    self.assertTrue(self.voice.speaks())
    self.put("aloud", "never")
    self.assertFalse(self.voice.speaks())
    self.voice.on_command({"do": "mute"})
    self.assertTrue(self.voice.speaks())

  def test_text_says_whether_it_is_read_aloud(self):
    for aloud, installed, expected in ((False, True, False), (True, False, False), (True, True, True)):
      self.out.clear()
      self.voice.aloud, self.voice.mouth.installed.return_value = aloud, installed
      self.reply({"event": "text", "text": "Hi."})
      self.assertIn(("text", {"text": "Hi.", "aloud": expected}), self.out)

  def test_permissions_reach_a_running_agent(self):
    self.put("permissions", "manual")
    self.voice.agent.permit.assert_called_once_with("manual")

  def test_a_new_folder_starts_a_new_agent_once_the_old_one_is_done(self):
    old, new = self.voice.agent, str(voice.CONFIG.parent)
    self.put("folder", new)
    old.folder = "/elsewhere"
    with mock.patch.object(voice, "default_agent", return_value="claude"), mock.patch.object(voice, "Claude") as claude:
      self.voice.busy = True
      self.voice.said("and this too")
      old.stop.assert_not_called()
      self.voice.busy = False
      self.voice.said("hello")
      old.stop.assert_called_once()
      claude.assert_called_once_with(self.voice.events, "auto", new, None)

  def test_dictation_that_cannot_be_used_says_why(self):
    for name, installed, what in (("", True, "nodictation"), ("voxtype", False, "missing"), ("other", True, "otherdictation")):
      self.out.clear()
      with mock.patch.object(voice, "default_dictation", return_value=name), \
           mock.patch.object(voice.shutil, "which", return_value="/x" if installed else None):
        self.voice.on_command({"do": "press"})
      self.assertEqual(self.out, [("error", {"what": what, "detail": name})])
      self.assertEqual(self.voice.state, "idle")


class Dictation(unittest.TestCase):
  def heard(self, backend, code=0, out="", err=""):
    with mock.patch.object(voice.subprocess, "run", return_value=mock.Mock(returncode=code, stdout=out, stderr=err)):
      return backend("x.wav")[0]

  def test_voxtype_prints_about_the_file_first(self):
    head = 'Loading audio file: "x.wav"\nAudio format: 16000 Hz, 1 channel(s), Int\nProcessing 32000 samples (2.00s)...\n\n'
    self.assertEqual(self.heard(voice.voxtype, out=head + "Open the\nbrowser.\n"), "Open the browser.")
    for nothing in ("", "\n", "[BLANK_AUDIO]\n", " (wind) [music]\n"):
      self.assertEqual(self.heard(voice.voxtype, out=head + nothing), "")

  def test_hex_fails_when_there_is_no_speech(self):
    self.assertEqual(self.heard(voice.hex_, 4, "", "hex: no speech was heard in the file; nothing to print\n"), "")

  def test_failures_say_why(self):
    with self.assertRaisesRegex(RuntimeError, "^Error: Model not found"):
      self.heard(voice.voxtype, 1, "Loading\n", "INFO Using local\nError: Model not found\n  - a\n")
    with self.assertRaisesRegex(RuntimeError, "^hex: `x` isn't downloaded"):
      self.heard(voice.hex_, 1, "", "hex: `x` isn't downloaded\n")


class Shortcuts(unittest.TestCase):
  HOLD = ('o.bind_hold("SUPER + Super_R", "Omaracle", "omarchy-shell omaracle hold", '
          'nil, "omarchy-shell omaracle release", { ignore_mods = true, non_consuming = true })\n')
  PRESS = ('o.bind_hold("SUPER + ALT + A", "Omaracle", "omarchy-shell omaracle press", '
           'nil, "omarchy-shell omaracle release")\n')

  def setUp(self):
    folder = tempfile.TemporaryDirectory()
    self.addCleanup(folder.cleanup)
    self.file = Path(folder.name) / "bindings.lua"
    self.file.write_text("-- mine\n" + self.PRESS)
    self.errors = ""
    patches = mock.patch.multiple(shortcuts, BINDINGS=self.file, hyprctl=self.hyprctl)
    patches.start()
    self.addCleanup(patches.stop)

  def hyprctl(self, *args):
    if args == ("configerrors",):
      return self.errors if "F9" in self.file.read_text() else ""
    if args != ("-j", "binds"):
      return ""
    binds = [{"modmask": 64, "key": "K", "keycode": 0, "description": "Keybindings"},
             {"modmask": 64, "key": "", "keycode": 10, "description": "Switch to workspace 1"},
             {"modmask": 65, "key": "comma", "keycode": 0, "description": "Dismiss"}]
    for line in self.file.read_text().splitlines():
      found = shortcuts.LINE.match(line)
      if found:
        mask, key = shortcuts.split(found[3])
        code = int(key[5:]) if key.startswith("code:") else 0
        binds.append({"modmask": mask, "key": "" if code else key, "keycode": code, "description": shortcuts.NAME})
        binds.append({**binds[-1], "release": True, "description": ""})
    return json.dumps([{"submap": "", "release": False, **bind} for bind in binds])

  def test_lines_are_added_as_the_readme_writes_them(self):
    self.assertEqual(shortcuts.changed("", "SUPER + Super_R"), self.HOLD)
    self.assertEqual(shortcuts.changed("", "SUPER + ALT + A"), self.PRESS)
    readme = (Path(__file__).parent.parent / "README.md").read_text()
    self.assertIn(self.HOLD, readme)
    self.assertIn(self.PRESS, readme)

  def test_only_the_keys_change(self):
    text = "-- mine\n" + self.HOLD.replace("\"Omaracle\"", "\"Talk\"") + "o.bind('F1', 'x', 'y')\n"
    self.assertEqual(shortcuts.changed(text, "CTRL + Control_R"), text.replace("SUPER + Super_R", "CTRL + Control_R"))
    self.assertEqual(shortcuts.changed(text, ""), "-- mine\no.bind('F1', 'x', 'y')\n")

  def test_one_shortcut_is_left(self):
    for text in (self.HOLD + self.PRESS, self.PRESS + self.HOLD, self.HOLD, self.PRESS):
      self.assertEqual(shortcuts.changed(text + "-- end\n", "SUPER + Super_R"), self.HOLD + "-- end\n")
      self.assertEqual(shortcuts.changed(text + "-- end\n", "SUPER + ALT + A"), self.PRESS + "-- end\n")

  def test_all_keys_written_by_hand_are_shown(self):
    self.file.write_text(self.HOLD + self.PRESS)
    self.assertEqual(shortcuts.show(), {"keys": "Right Super, Super + Alt + A"})

  def test_lines_of_another_shape_are_left_alone(self):
    with self.assertRaises(shortcuts.Refused):
      shortcuts.changed('o.bind("F9", "x", "omarchy-shell omaracle press")\n', "F10")
    self.assertIn("F10", shortcuts.changed("-- " + self.PRESS, "F10"))

  def test_keys_in_use_are_refused_by_name(self):
    before = self.file.read_text()
    for keys, what in (("SUPER + K", "Keybindings"), ("SUPER + code:10", "Switch to workspace 1"),
                       ("SUPER + SHIFT + code:59", "Dismiss")):
      with self.assertRaises(shortcuts.Refused) as refused:
        shortcuts.change(keys)
      self.assertEqual(refused.exception.detail, what)
    self.assertEqual(self.file.read_text(), before)

  def test_nothing_but_keys_gets_into_the_file(self):
    for keys in ('F9", os.exit())--', "SUPER + ", "F9\n"):
      with self.assertRaises(shortcuts.Refused):
        shortcuts.change(keys)

  def test_a_link_stays_a_link(self):
    real = self.file.rename(self.file.with_name("dotfile"))
    self.file.symlink_to(real)
    shortcuts.change("SUPER + F8")
    self.assertTrue(self.file.is_symlink())
    self.assertIn("SUPER + F8", real.read_text())

  def test_an_error_brings_the_old_keys_back(self):
    before, self.errors = self.file.read_text(), "bindings.lua:2: bad"
    with self.assertRaises(shortcuts.Refused):
      shortcuts.change("F9")
    self.assertEqual(self.file.read_text(), before)

  def test_labels(self):
    for keys, shown in (("SUPER + Super_R", "Right Super"), ("CTRL + Control_L", "Left Ctrl"), ("ALT + SUPER + a", "Super + Alt + A"),
                        ("SUPER + code:19", "Super + 0"), ("F9", "F9")):
      self.assertEqual(shortcuts.label(keys), shown)


class Speech(unittest.TestCase):
  def test_sentences_are_handed_over_as_they_end(self):
    mouth, said = voice.Mouth(None, {}), []
    mouth.say = lambda text, lang: said.append(text.strip())
    for delta in ("One is", " done. Two", " costs 3.5 euros", ". "):
      mouth.feed(delta, "en")
    mouth.feed("Three", "en")
    self.assertEqual(said, ["One is done.", "Two costs 3.5 euros."])
    mouth.flush("en")
    self.assertEqual(said[-1], "Three")

  def test_markup_is_not_read(self):
    self.assertEqual(voice.spoken("**See** [the docs](https://a.b) or https://x.y/z\n```\ncode\n```"), "See the docs or a link")

  def test_file_names_are_always_said_the_same_way(self):
    for text, said in (("I left old.txt where it is.", "I left old dot T X T where it is."),
                       ("Saved as `shopping_list.txt`.", "Saved as shopping list dot T X T."),
                       ("It's in ~/Documents/desk/notes.md.", "It's in notes dot M D."),
                       ("Look in ~/.config/hypr.", "Look in hypr."),
                       ("Edit src/main.py and my_file_v2.tar.gz", "Edit main dot P Y and my file v2 dot tar dot G Z"),
                       ("settings.json and ~/.bashrc", "settings dot json and dot bashrc"),
                       ("It took 3.5 seconds, e.g. twice, and/or 24/7...and more.", "It took 3.5 seconds, e.g. twice, and/or 24/7...and more.")):
      self.assertEqual(voice.spoken(text), said)
    self.assertEqual(voice.spoken("Die Datei alt.txt ist weg.", "de"), "Die Datei alt Punkt T X T ist weg.")

  def test_parts_keep_every_word_and_stay_short(self):
    text = "Well, this goes on and on without a full stop, " * 12
    parts = speaker.parts(text, True)
    self.assertEqual("".join(parts).replace(" ", ""), text.replace(" ", ""))
    self.assertLessEqual(max(map(len, parts)), speaker.MOST)
    self.assertEqual(speaker.parts("... !", True), [])


if __name__ == "__main__":
  unittest.main()
