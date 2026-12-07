"""Jarvis's ears, run by hud.py as its own process. Everything stays on this laptop.

Whenever someone speaks, Whisper turns it into text; only speech that starts with "Jarvis"
("Hey Jarvis, ...") is acted on, and nothing else that is said is passed on.
Prints one line per event:  kind|number|text
    ready|1|           model loaded, microphone open
    wake|0.83|         heard "Jarvis"
    listening|1|       recording a command
    said|0.71|text     the command (number: Whisper's confidence, 0 to 1)
    nothing|0|         no speech came after all
    overheard|0|       speech without "Jarvis", ignored
    levels|0|text      microphone loudness, every 30 seconds
Reads commands from Jarvis, one per line:
    listen             record one utterance without the wake word (e.g. a yes/no answer)
    active 1|0         screen is open: take every utterance as a command
    hold 1|0           Jarvis is talking: ignore the microphone
Quits when Jarvis closes its end of the pipe.
Test with a recording:  python ears.py --file speech.wav
"""
import collections
import faulthandler
import math
import os
import queue
import re
import sys
import threading
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).parent
RATE, FRAME = 16000, 1280  # 80 ms frames
GAIN = float(os.environ.get("JARVIS_MIC_GAIN", 1.5))  # extra boost; Windows mic level is 100%
HINT = ("Hey Jarvis, open YouTube. Hey Jarvis, play music. Jarvis, health. Jarvis, close Chrome. "
        "Jarvis, remind me to study in 30 minutes. Jarvis, set a timer for 10 minutes.")
# Whisper's spellings of "Jarvis", with up to two words before it ("hey", "okay", "hello").
WAKE_WORD = re.compile(r"^\W*(?:\w+\W+){0,2}?(?:jarvis|jarvi|jervis|jarves|jarvas|javis|jarviz|"
                       r"harvis|charvis|jaris)\b\W*(.*)$", re.I | re.S)


def louder(frame):
    return np.clip(frame.astype(np.float32) * GAIN, -32768, 32767).astype(np.int16)


def say(kind, number=1.0, text=""):
    print(f"{kind}|{number:.2f}|{text}", flush=True)


class Ears:
    def __init__(self):
        from faster_whisper import WhisperModel
        self.whisper = WhisperModel("base.en", device="cpu", compute_type="int8", cpu_threads=2,
                                    download_root=str(ROOT / "models"))
        self.frames = queue.Queue()
        self.hold = self.active = self.want = False
        self.noise = 200.0  # running estimate of background loudness

    # ---- turning sound into text ----
    def text(self, audio):
        """(text, confidence) for int16 audio."""
        segments, _ = self.whisper.transcribe(
            audio.astype(np.float32) / 32768, language="en", beam_size=5, vad_filter=True,
            initial_prompt=HINT, condition_on_previous_text=False)
        segments = [s for s in segments if s.no_speech_prob < 0.6]
        words = " ".join(s.text.strip() for s in segments).strip()
        if not words:
            return "", 0.0
        confidence = math.exp(sum(s.avg_logprob for s in segments) / len(segments))
        return words, confidence

    def loud(self, frame):
        return float(np.sqrt(np.mean(frame.astype(np.float32) ** 2)))

    def speech(self):
        """Loudness above which a frame counts as someone talking."""
        return max(self.noise * 3, 250)

    def record(self, first=(), wait=5.0, started=False, longest=12):
        """Frames from now until the speaker pauses. Empty if nobody starts talking in time."""
        got, quiet, began = list(first), 0, time.time()
        while True:
            frame = self.frames.get()
            if self.hold:
                return []
            got.append(frame)
            if self.loud(frame) > self.speech():
                started, quiet = True, 0
            elif started:
                quiet += 1
            if started and quiet >= 10:  # 0.8 s of silence
                return got
            if not started and time.time() - began > wait:
                return []
            if len(got) > longest * RATE / FRAME:
                return got

    def overheard(self, audio):
        """Someone spoke while Jarvis was waiting: act only if it starts with 'Jarvis'."""
        words, confidence = self.text(audio)
        found = WAKE_WORD.match(words)
        if not found:
            return say("overheard", 0)  # what was said is not passed on
        say("wake", confidence)
        command = found[1].strip()
        if len(command) >= 2:
            say("said", confidence, command.replace("|", " "))
        else:
            self.utterance()

    def utterance(self, first=(), wait=5.0, started=False):
        say("listening")
        audio = self.record(first, wait, started)
        if not audio:
            return say("nothing", 0)
        words, confidence = self.text(np.concatenate(audio))
        if words:
            say("said", confidence, words.replace("|", " "))
        else:
            say("nothing", 0)

    # ---- the main loop ----
    def run(self):
        import sounddevice
        with sounddevice.InputStream(samplerate=RATE, channels=1, dtype="int16", blocksize=FRAME,
                                     callback=lambda data, *_: self.frames.put(louder(data[:, 0]))):
            say("ready")
            recent = collections.deque(maxlen=6)  # the half second before speech starts
            peak, report = 0.0, time.time() + 30
            while True:
                frame = self.frames.get()
                if time.time() > report:  # numbers only, never audio
                    say("levels", 0, f"loudest {peak:.0f}, background {self.noise:.0f}")
                    peak, report = 0.0, time.time() + 30
                if self.hold:
                    recent.clear()
                    continue
                level = self.loud(frame)
                peak = max(peak, level)
                recent.append(frame)
                if self.want:
                    self.want = False
                    self.utterance(list(recent))
                elif level > self.speech():
                    first = list(recent)
                    recent.clear()
                    if self.active:  # screen open: everything said is a command
                        self.utterance(first, wait=0, started=True)
                    else:
                        audio = self.record(first, wait=0, started=True, longest=6)
                        if audio:
                            self.overheard(np.concatenate(audio))
                else:
                    self.noise = 0.98 * self.noise + 0.02 * level

    def commands(self):
        """Orders from Jarvis on stdin. When Jarvis goes away, so do we."""
        for line in sys.stdin:
            order, _, value = line.strip().partition(" ")
            if order == "listen":
                self.want = True
            elif order in ("active", "hold"):
                setattr(self, order, value == "1")
                if order == "hold" and value == "1":  # drop sound Jarvis just made
                    while not self.frames.empty():
                        self.frames.get_nowait()
        os._exit(0)


def verdict(words):
    found = WAKE_WORD.match(words)
    if not found:
        return "ignored (no 'Jarvis')"
    return f"wake, command: '{found[1].strip()}'" if found[1].strip() else "wake, then listen"


def test(path):
    """Run a .wav file (16 kHz mono) through Whisper and the wake-word check."""
    import wave
    ears = Ears()
    with wave.open(path) as sound:
        audio = np.frombuffer(sound.readframes(sound.getnframes()), dtype=np.int16)
    started = time.time()
    words, confidence = ears.text(audio)
    print(f"said {confidence:.2f} '{words}' -> {verdict(words)} | {time.time() - started:.1f}s")


def check_microphone(seconds=5):
    """Record a few seconds from the microphone and show what Jarvis makes of it. Nothing saved."""
    import sounddevice
    print("Loading...", flush=True)
    ears = Ears()
    for left in (3, 2, 1):
        print(f"Starting in {left}...", flush=True)
        time.sleep(1)
    print(f'>>> SPEAK NOW: "Hey Jarvis, what time is it"   ({seconds} seconds)', flush=True)
    raw = sounddevice.rec(seconds * RATE, samplerate=RATE, channels=1, dtype="int16")[:, 0]
    sounddevice.wait()
    audio = louder(raw)
    frames = [audio[i:i + FRAME] for i in range(0, len(audio) - FRAME, FRAME)]
    levels = sorted(ears.loud(f) for f in frames)
    words, confidence = ears.text(audio)
    print(f"\nMicrophone: {sounddevice.query_devices(kind='input')['name']}")
    print(f"Loudness: quietest {levels[0]:.0f}, loudest {levels[-1]:.0f} "
          "(speech should be over 500)")
    print(f'Whisper heard: "{words}" (confidence {confidence:.2f})')
    print(f"Jarvis would: {verdict(words)}")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--file"]:
        test(sys.argv[2])
    elif sys.argv[1:2] == ["--check"]:
        check_microphone()
    else:
        faulthandler.enable()  # native crashes go to ears.log
        ears = Ears()
        threading.Thread(target=ears.commands, daemon=True).start()
        ears.run()
