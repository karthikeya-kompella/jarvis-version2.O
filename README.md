# Jarvis

Starts at sign-in with a boot screen and a spoken greeting, then waits in the background
(about 300 MB with the microphone on). Start by hand: `run-jarvis.bat`.

**Voice:** say "Hey Jarvis, play music", or "Hey Jarvis" and then your command. `ears.py` runs
Whisper (`base.en`, in `models/`) on the laptop; nothing you say leaves it, and speech that doesn't
start with "Jarvis" is ignored and not logged. "Jarvis, stop listening" turns the microphone off.
`voice-test.bat` checks the microphone. **Ctrl+Alt+J** opens the screen; **Esc** closes it.
Needs free memory: if the listener crashes, `ears.log` says why.

Type `help` to see commands: open apps and sites, play/search, reminders and timers, `health`,
`close <app>` (asks first), `clean up`, `startup apps`, `news`, `mute`, and `build ...`, which
opens Claude Code in a new folder under `Desktop\jarvis-builds`. Anything else is answered by
Claude (after `claude` is signed in once) or else by the local Ollama model `gemma3:1b`.
It warns about low battery, full memory and low disk space.

# Cat and panda

First time on a new laptop: `setup.bat`, then `enable-startup.bat`. To start by hand: `run.bat`.

- Click: pet them. Double-click: chat. Drag: move (also moves their corner). Right-click: menu.
- While you work they sit in a corner. After 3 idle minutes they roam and make sounds; after 15 they nap.
- Movie: they watch with popcorn.

Online: Google News (India) headlines; your chat, app type, battery and headlines go to
OpenRouter free models, which may log them. Window titles stay on the laptop.
