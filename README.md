# Jarvis 2.0 — Voice Assistant + Desktop Pets

A Windows desktop assistant that starts at sign-in, listens for
**"Hey Jarvis"** with an on-device speech model, and controls apps, music,
reminders and laptop health — plus a cat and a panda that live on your
desktop and react to what you're doing.

---

## Features

### Jarvis
- **Private voice control** — Whisper (`base.en`) runs on the laptop; speech
  that doesn't start with "Jarvis" is ignored and never logged
- **Boot screen + dashboard** (PyQt6) with a spoken greeting; **Ctrl+Alt+J**
  opens it from anywhere, **Esc** closes it
- **Apps and web** — open apps and sites, search, play on YouTube
- **Spotify** — play, pause, next, volume, "what's playing", search an artist
- **Reminders and timers** — "remind me to study in 30 minutes", "timer 10 minutes"
- **Laptop health** — battery wear, memory, disk, hungriest apps; warns on low
  battery, full memory and low disk
- **Close apps safely** — asks first, and closes like clicking ✕ so you can still save
- **News** headlines (Google News India)
- **`build ...`** — opens Claude Code in a new folder to start a project
- **Anything else** is answered by Claude (if signed in) or a local Ollama model (`gemma3:1b`)

### Cat and panda
- Sit in a screen corner while you work; after 3 idle minutes they roam and
  jump between windows, after 15 they nap
- React to the app in front (coding, music, chat, movies — they watch with popcorn)
- Click to pet, double-click to chat, drag to move, right-click for the menu
- Short AI dialogue and headline chat through free OpenRouter models

## Tech Stack

| Purpose | Technology |
|---|---|
| UI | PyQt6 (frameless windows, animations, global hotkey) |
| Speech-to-text | faster-whisper (`base.en`), sounddevice, NumPy |
| AI | Claude Code CLI, Ollama (`gemma3:1b`), OpenRouter free models |
| System | Win32 APIs via ctypes, `tasklist`, `powercfg`, media keys |
| Language | Python 3.11 |

## Architecture

```
jarvis.py ──► hud.py   (boot screen, dashboard, Ctrl+Alt+J, toasts)
                │
                ├── ears.py    separate process: microphone → Whisper → "Jarvis ..." filter
                ├── brain.py   text → (command, value); reminders; Claude / Ollama fallback
                ├── music.py   Spotify + media keys
                └── health.py  battery, memory, disk, processes, warnings

pets.py ──► cat.py, panda.py   animated pets and speech bubbles
              ├── world.py     where they can stand (windows, desktop icons), sounds
              └── net.py       news headlines + OpenRouter dialogue
```

The microphone listener runs as **its own process** so a crash or heavy
model load in speech recognition can't freeze the UI.

## Getting Started

Windows 10/11, Python 3.11.

```bat
git clone https://github.com/karthikeya-kompella/jarvis-version2.O.git
cd jarvis-version2.O
setup.bat            :: creates .venv, installs requirements, creates .env
```

Add your OpenRouter key to `.env` (only needed for the pets' dialogue), then:

| Script | Does |
|---|---|
| `run-jarvis.bat` | Start Jarvis |
| `run.bat` | Start the cat and panda |
| `enable-startup.bat` | Start the pets automatically at sign-in |
| `voice-test.bat` | Record 5 seconds and show what Jarvis heard (nothing saved) |

Optional: install [Ollama](https://ollama.com) and `ollama pull gemma3:1b` for
offline answers; sign in to `claude` once for Claude answers.

Jarvis uses about 300 MB with the microphone on. If the listener stops,
`ears.log` says why.

## Commands

Type `help` or say "Hey Jarvis, ..." followed by:

```
play music | play arijit singh | pause | next song | volume up | what's playing
open youtube | open vs code | play lofi on youtube | search python loops
remind me to study in 30 minutes | timer 10 minutes | reminders
health | close chrome | clean up | startup apps
build a calculator app | news | mute | stop listening | bye
```

## Privacy

- Voice is transcribed on the laptop; nothing you say is uploaded.
- Window titles are used only to pick the pets' reactions and never leave the laptop.
- Pet chat, app type, battery level and headlines go to OpenRouter free models,
  which may log them.

## Author

**Karthikeya Kompella** — [GitHub](https://github.com/karthikeya-kompella) ·
[LinkedIn](https://www.linkedin.com/in/karthikeyakompella/)
