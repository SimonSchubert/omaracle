# Omaracle

Hold a key and talk. An ASCII orb on the edge of your [Omarchy](https://omarchy.org) desktop listens, gets it done with
your default agent and answers out loud.

![The orb listens, works and answers](preview.gif)

## Install

```sh
omarchy plugin add https://github.com/SimonSchubert/omaracle --enable
```

Then bind a key in `~/.config/hypr/bindings.lua`. The first line is hold to talk on Right Super, which stays a normal
modifier; the second can be tapped or held:

```lua
o.bind_hold("SUPER + Super_R", "Omaracle (push-to-talk)", "omarchy-shell omaracle hold", "Omaracle (push-to-talk, release)", "omarchy-shell omaracle release", { ignore_mods = true, non_consuming = true })
o.bind_hold("SUPER + ALT + A", "Omaracle", "omarchy-shell omaracle press", "Omaracle (release)", "omarchy-shell omaracle release")
```

If Superwhisper uses Right Super itself, free it with `superwhisper shortcuts set hold none`.

### Spoken replies

Optional, and offline once installed:

```sh
~/.config/omarchy/plugins/io.github.simonschubert.omaracle/setup-speech.sh
```

This puts Supertonic 3 in `~/.local/share/omaracle` (about 190 MB): the `sherpa-onnx` Python package from PyPI, in a
virtual environment of its own, and the model from Hugging Face, checked against fixed checksums.

### What it needs

- Omarchy 4 with a dictation app chosen under Setup › Defaults › Dictation: Superwhisper, Voxtype or Hex
- Claude Code as the default agent. Any other default agent opens in a terminal with what you said
- `python3` and `pw-record` (PipeWire), which come with Omarchy, and `uv` for the spoken replies

## Use

| | |
|---|---|
| Hold Right Super | listens until you let go, then sends. A tap or a shortcut with it does nothing |
| Tap Super + Alt + A | listens, and sends when you stop talking; held, when you let go |
| Click the orb | talk, or send what you said; right-click cancels |
| Drag the orb | it docks to the left or right edge; dropped on the × it closes and stops what it's doing |
| Point at the orb | what you asked, the last answer, and buttons |
| Click the bar icon | shows the orb and listens; again hides it, and a task goes on. Right-click only shows or hides it |
| Talk while it works | say "stop", or add something |
| Talk when it asks | say yes or no, or what to do instead |

`omarchy-shell omaracle say "<text>"` asks without speaking; `cancel`, `fresh` (new conversation), `mute`, `settings` and
`status` work too.

## Settings

Point at the orb and choose "settings": whether replies are read aloud, whether they also show as text, the voice and its
speed, whether the agent asks only when unsure or before every change, and the folder it starts in. A new folder starts a
new conversation.

The agent and the dictation app follow Omarchy's defaults.

## What it does with your voice and your computer

- It records only while the orb listens. The recording is a temporary file for the dictation app and is deleted right
  after. Voxtype and Hex transcribe on your computer. Superwhisper uses its cloud if that is its mode, and keeps these in
  its history like any dictation.
- What you said goes to your agent, as if you had typed it there.
- The agent can run commands and change files. Claude runs in auto mode, like `omarchy agent`, and what that won't decide
  it asks you. "Before every change" in the settings has it ask more.
- Omaracle itself sends nothing anywhere. Only `setup-speech.sh` downloads something.

## Remove

```sh
omarchy plugin remove io.github.simonschubert.omaracle
rm -rf ~/.local/share/omaracle ~/.local/state/omaracle.json ~/.local/state/omaracle-place.json
```

and take the lines out of `~/.config/hypr/bindings.lua`.

## How it works

- `voice.py` records with `pw-record`, notices when you stop, has the dictation app turn it into text, and talks with
  Claude Code in the background. A conversation ends after 10 minutes without use.
- `speaker.py` reads replies aloud in a process of its own, which ends after 5 minutes of silence. Superwhisper tells the
  language you spoke; with the others replies are read in the system's language.
- The orb (`OrbArt.js`) is a port of the one in [Omalauncher](https://github.com/SimonSchubert/omalauncher), the Android
  launcher.

Tests: `python3 test/test_voice.py`

## License

[MIT](LICENSE). The optional downloads have their own: sherpa-onnx is Apache 2.0, and the Supertonic 3 model is under the
license [on its page](https://huggingface.co/Supertone/supertonic-3).
