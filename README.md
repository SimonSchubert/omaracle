# Omaracle

Hold a key and talk. An ASCII orb on the edge of your [Omarchy](https://omarchy.org) desktop listens, gets it done with
your default agent and answers out loud.

![The orb listens, works and answers](preview.gif)

## Install

```sh
omarchy plugin add https://github.com/SimonSchubert/omaracle --enable
```

Then choose a shortcut: click the new icon in the bar, point at the orb, open "settings", click "choose keys" and press
them. A modifier by itself, such as Right Super, is held to talk and stays a normal modifier. Other keys can be tapped or
held.

It is saved where Omarchy keeps your own keys, `~/.config/hypr/bindings.lua`, so it shows up under Super + K, and you can
just as well write it there yourself, as one of these:

```lua
o.bind_hold("SUPER + Super_R", "Omaracle", "omarchy-shell omaracle hold", nil, "omarchy-shell omaracle release", { ignore_mods = true, non_consuming = true })
o.bind_hold("SUPER + ALT + A", "Omaracle", "omarchy-shell omaracle press", nil, "omarchy-shell omaracle release")
```

The settings refuse keys that already do something and say what. If Superwhisper uses Right Super itself, free it with
`superwhisper shortcuts set hold none`.

### Spoken replies

Optional, and offline once installed:

```sh
~/.config/omarchy/plugins/io.github.simonschubert.omaracle/setup-speech.sh
```

This puts Supertonic 3 in `~/.local/share/omaracle` (about 190 MB): the `sherpa-onnx` Python package from PyPI, in a
virtual environment of its own, and the model from Hugging Face, checked against fixed checksums. Run it again when Omaracle
says that replies can't be read aloud anymore, which happens when a system update brings a new Python version.

### What it needs

- Omarchy 4 (tested with 4.6) with a dictation app chosen under Setup › Defaults › Dictation: Superwhisper, Voxtype or Hex
- Claude Code as the default agent. Any other default agent opens in a terminal with what you said
- `python3` and `pw-record` (PipeWire), which come with Omarchy, and `uv` for the spoken replies

## Use

With one of the shortcuts above:

| | |
|---|---|
| Hold Right Super | listens until you let go, then sends. A tap or a shortcut with it does nothing |
| Tap Super + Alt + A | listens, and sends when you stop talking; held, when you let go |
| Click the orb | talk, or send what you said; right-click cancels |
| Drag the orb | it docks to the left or right edge; dropped on the × it closes and stops what it's doing |
| Point at the orb | what you asked, the last answer, and buttons |
| Click the bar icon | shows the orb and listens; again hides it, and a task goes on. Right-click only shows or hides it |
| Talk while it works | say "stop", or add something |
| Leave it working | something long goes on in the background, and it tells you when it's done |
| Talk when it asks | say yes or no, or what to do instead |

`omarchy-shell omaracle say "<text>"` asks without speaking; `cancel`, `fresh` (new conversation), `mute`, `settings` and
`status` work too.

## Settings

Point at the orb and choose "settings": the shortcut, whether replies are read aloud, whether they also show as text, the voice and
its speed, whether the agent asks only when unsure or before every change, and the folder it starts in. A new folder
starts a new conversation.

They are saved in `~/.config/omaracle/settings.json`. The agent and the dictation app follow Omarchy's defaults.

## What it does with your voice and your computer

- It records only while the orb listens. The recording is a temporary file for the dictation app and is deleted right
  after. Voxtype and Hex transcribe on your computer. Superwhisper uses its cloud if that is its mode, and keeps these in
  its history like any dictation.
- What you said goes to your agent, as if you had typed it there.
- The agent can run commands and change files. Claude runs in auto mode, like `omarchy agent`, and what that won't decide
  it asks you. "Before every change" in the settings has it ask more.
- Omaracle itself sends nothing anywhere. Only `setup-speech.sh` downloads something.

## Remove

Remove the shortcut in the settings, or take its line out of `~/.config/hypr/bindings.lua`. Then:

```sh
omarchy plugin remove io.github.simonschubert.omaracle
rm -rf ~/.local/share/omaracle ~/.config/omaracle ~/.local/state/omaracle-{place,session}.json
```

## How it works

- `voice.py` records with `pw-record`, notices when you stop, has the dictation app turn it into text, and talks with
  Claude Code in the background. Claude ends after 10 minutes without use, but not while something it started still runs.
  If nothing comes from it for a while, Omaracle says so, and ends it only when it doesn't react to "stop" either.
  What you say within the next 12 hours continues the conversation, also after a restart of the shell.
- `speaker.py` reads replies aloud in a process of its own, which ends after 5 minutes of silence. Superwhisper tells the
  language you spoke; with the others replies are read in the system's language.
- `shortcuts.py` changes Omaracle's line in `bindings.lua` and nothing else there. If Hyprland doesn't accept the result, it
  puts the old file back.
- The orb (`OrbArt.js`) is a port of the one in [Omalauncher](https://github.com/SimonSchubert/omalauncher), the Android
  launcher.

Tests: `python3 test/test_voice.py`

`test/evals/run.py` has conversations with the real agent in a sandbox and checks what it did, which costs tokens.
`test/evals/hearing.py` checks whether the end of speech is noticed.

## License

[MIT](LICENSE). The optional downloads have their own: sherpa-onnx is Apache 2.0, and the Supertonic 3 model is under the
license [on its page](https://huggingface.co/Supertone/supertonic-3).
