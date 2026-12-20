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
import speaker
import voice


def agent():
  it = voice.Claude.__new__(voice.Claude)
  it.asked, it.sent = {}, []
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


class Ears(unittest.TestCase):
  def feed(self, ear, db, seconds):
    for _ in range(int(seconds / 0.032)):
      ear.feed(db, 0.032)

  def test_room_noise_is_not_speech(self):
    ear = voice.Ear()
    self.feed(ear, -50, 5)
    self.assertFalse(ear.heard)

  def test_speech_then_silence(self):
    ear = voice.Ear()
    self.feed(ear, -60, 0.5)
    self.feed(ear, -25, 1)
    self.assertTrue(ear.heard)
    self.assertLess(ear.quiet, 0.1)
    self.assertGreater(ear.level, 0.5)
    self.feed(ear, -60, 1.4)
    self.assertGreaterEqual(ear.quiet, voice.SILENCE_S)

  def test_speaking_at_once(self):
    ear = voice.Ear()
    self.feed(ear, -22, 0.5)
    self.assertTrue(ear.heard)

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
    state = mock.patch.object(voice, "STATE", Path(folder.name) / "state/voice.json")
    state.start()
    self.addCleanup(state.stop)
    self.voice = voice.Voice()
    self.out = []
    self.voice.emit = lambda event, **f: self.out.append((event, f))
    self.voice.agent = mock.Mock(spec=voice.Claude)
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
    voice.STATE.parent.mkdir(parents=True)
    for text in ("{", "[]", "null", '{"voice": 99, "muted": true}'):
      voice.STATE.write_text(text)
      self.assertEqual(voice.Settings()["voice"], 0)
    self.assertTrue(voice.Settings()["muted"])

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
    old, new = self.voice.agent, str(voice.STATE.parent)
    self.put("folder", new)
    old.folder = "/elsewhere"
    with mock.patch.object(voice, "default_agent", return_value="claude"), mock.patch.object(voice, "Claude") as claude:
      self.voice.busy = True
      self.voice.said("and this too")
      old.stop.assert_not_called()
      self.voice.busy = False
      self.voice.said("hello")
      old.stop.assert_called_once()
      claude.assert_called_once_with(self.voice.events, "auto", new)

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

  def test_parts_keep_every_word_and_stay_short(self):
    text = "Well, this goes on and on without a full stop, " * 12
    parts = speaker.parts(text, True)
    self.assertEqual("".join(parts).replace(" ", ""), text.replace(" ", ""))
    self.assertLessEqual(max(map(len, parts)), speaker.MOST)
    self.assertEqual(speaker.parts("... !", True), [])


if __name__ == "__main__":
  unittest.main()
