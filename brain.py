"""What Jarvis understands: commands, reminders, opening apps, Claude and the local AI."""
import json
import os
import re
import shutil
import subprocess
import time
import urllib.parse
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).parent
BUILDS = ROOT.parent / "jarvis-builds"
OLLAMA = "http://127.0.0.1:11434/api/chat"
LOCAL_MODEL = os.environ.get("JARVIS_LOCAL_MODEL", "gemma3:1b")
CLAUDE_MODEL = os.environ.get("JARVIS_CLAUDE_MODEL", "sonnet")
SITES = {
    "youtube": "https://www.youtube.com", "google": "https://www.google.com",
    "gmail": "https://mail.google.com", "github": "https://github.com",
    "chatgpt": "https://chatgpt.com", "claude": "https://claude.ai",
    "instagram": "https://www.instagram.com", "linkedin": "https://www.linkedin.com",
    "whatsapp": "https://web.whatsapp.com", "netflix": "https://www.netflix.com",
    "spotify": "https://open.spotify.com", "maps": "https://maps.google.com",
}
ALIASES = {"vs code": "visual studio code", "vscode": "visual studio code",
           "files": "file explorer", "explorer": "file explorer", "browser": "google chrome",
           "chrome": "google chrome"}
HELP = ("play music | play arijit singh | pause | next song | volume up | what's playing\n"
        "open youtube | open vs code | play lofi on youtube | search python loops\n"
        "remind me to study in 30 minutes | timer 10 minutes | reminders\n"
        "health | close chrome | clean up | startup apps\n"
        "build a calculator app | news | mute | stop listening | bye\n"
        "Say \"Hey Jarvis, open YouTube\". Or just ask me anything.")
UNITS = {"s": 1, "m": 60, "h": 3600}
AMOUNT = r"(\d+)\s*(seconds?|secs?|s|minutes?|mins?|m|hours?|hrs?|h)\b"
CLOCK = r"(\d{1,2})(?:[:.](\d{2}))?\s*([ap]\.?m\.?)?"
THING = r"(?:app|application|website|web page|webpage|site|game|script|program|tool|bot|project)"
WORDS = {
    "help": ("", "help", "commands", "what can you do"),
    "close": ("close", "exit", "bye", "hide", "goodbye", "go away"),
    "time": ("time", "date", "what time is it", "what is the time", "what's the time",
             "what is the date", "what's the date", "what day is it"),
    "news": ("news", "headlines", "tell me the news", "read the news"),
    "health": ("health", "laptop health", "check my laptop", "how is my laptop", "status",
               "system status", "battery", "battery status", "battery health", "ram", "memory",
               "why is my laptop slow", "speed up", "free memory", "free up memory"),
    "cleanup": ("clean up", "cleanup", "clean my laptop", "storage", "free space",
                "free up space"),
    "startup": ("startup apps", "startup programs"),
    "reminders": ("reminders", "my reminders", "show reminders", "list reminders"),
    "cancel": ("cancel reminders", "clear reminders", "delete reminders", "cancel all reminders"),
    "mute": ("mute", "be quiet", "stop talking", "shut up"),
    "unmute": ("unmute", "speak", "talk to me"),
    "deaf": ("stop listening", "don't listen", "microphone off", "mic off"),
    "hear": ("start listening", "listen", "microphone on", "mic on"),
    "pause": ("pause", "pause music", "pause the music", "stop music", "stop the music",
              "pause spotify", "stop spotify"),
    "next": ("next", "next song", "skip", "skip song", "skip this song", "next track"),
    "previous": ("previous", "previous song", "last song", "go back", "previous track"),
    "louder": ("volume up", "louder", "increase volume", "turn it up", "turn up the volume"),
    "softer": ("volume down", "softer", "decrease volume", "turn it down",
               "turn down the volume"),
    "playing": ("what's playing", "what is playing", "which song is this", "what song is this"),
}


def clock_time(hour, minute, half, now):
    """The next moment the clock shows this time, or None if it is not a real time."""
    hour, minute = int(hour), int(minute or 0)
    half = (half or "").replace(".", "")
    if minute > 59 or (hour > 12 if half else hour > 23) or (half and hour == 0):
        return None
    if half:
        hours = [hour % 12 + (12 if half == "pm" else 0)]
    else:  # "at 5" means whichever 5 o'clock comes first
        hours = [hour, hour + 12] if 0 < hour < 12 else [hour]
    today = datetime.fromtimestamp(now)
    options = [today.replace(hour=h, minute=minute, second=0, microsecond=0) for h in hours]
    options += [moment + timedelta(days=1) for moment in options]
    return min(m for m in options if m > today).timestamp()


def reminder(text, now):
    """(due, message) from 'remind me ...' or 'timer ...', else None."""
    timer = re.fullmatch(rf"(?:set )?(?:a )?timer (?:for )?{AMOUNT}", text)
    if timer:
        seconds = int(timer[1]) * UNITS[timer[2][0]]
        return now + seconds, f"Your {timer[1]} {timer[2]} timer is done"
    asked = re.match(r"(?:remind me|set (?:a )?reminder)\b\s*(.*)", text)
    if not asked:
        return None
    rest = asked[1]
    after = re.search(rf"\b(?:in|after) {AMOUNT}", rest)
    at = re.search(rf"\bat {CLOCK}(?!\w)", rest)
    if after:
        due, found = now + int(after[1]) * UNITS[after[2][0]], after
    elif at:
        due, found = clock_time(at[1], at[2], at[3], now), at
    else:
        return None
    if due is None:
        return None
    message = (rest[:found.start()] + rest[found.end():]).strip(" ,.")
    message = re.sub(r"^(?:to|about|that|for) ", "", message)
    return due, message or "Time's up"


NUMBERS = {word: n for n, word in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen".split())}
TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60}


def digits(text):
    """Speech gives 'thirty five minutes'; commands want '35 minutes'."""
    text = re.sub(r"\bhalf an hour\b", "30 minutes", text)
    text = re.sub(r"\ban? (hour|minute)\b", r"1 \1", text)

    def swap(match):
        tens, unit = TENS.get(match[1], 0), NUMBERS.get(match[2] or match[1], 0)
        return str(tens + unit if match[2] else tens or unit)
    names = "|".join([*TENS, *NUMBERS])
    return re.sub(rf"\b({names})(?:[ -]({'|'.join(NUMBERS)}))?\b", swap, text)


def understand(text, now=None):
    """Turn what was typed into (command, value). Anything unknown is ('chat', text)."""
    now = now or time.time()
    said = " ".join(text.split())
    low = said.lower().rstrip("?!. ")
    low = re.sub(r"^(?:hey |ok |okay )?jarvis\b[, ]*", "", low)
    low = re.sub(r"^(?:please |can you |could you )+", "", low)
    for command, phrases in WORDS.items():
        if low in phrases:
            return command, None
    due = reminder(digits(low), now)
    if due:
        return "remind", due
    if re.match(r"(?:remind me|set (?:a )?(?:reminder|timer)|timer)\b", low):
        return "say", "Say it like: remind me to study in 30 minutes, or at 6:30 pm."
    if (re.match(r"(?:build|develop)\b.", low)
            or re.match(rf"(?:create|make|code|write)\b.*\b{THING}\b", low)):
        return "build", said
    music = re.fullmatch(r"(?:open spotify and )?(?:play|start|resume) (?:some |my )?"
                         r"(?:music|songs?|spotify)(?: on spotify)?|play", low)
    if music or low in ("open spotify and play", "resume", "continue music"):
        return "music", None
    youtube = re.fullmatch(r"play (.+?) on youtube", low)
    if youtube:
        return "url", ("https://www.youtube.com/results?search_query="
                       + urllib.parse.quote_plus(youtube[1]))
    play = re.fullmatch(r"(?:open spotify and )?play (.+?)(?: on spotify)?(?: songs?)?", low)
    if play:
        return "spotify", play[1]
    search = re.fullmatch(r"(?:search(?: for)?|google) (.+)", low)
    if search:
        return "url", "https://www.google.com/search?q=" + urllib.parse.quote_plus(search[1])
    opening = re.fullmatch(r"(?:open|launch|start) (?:the |my )?(.+?)(?: app)?", low)
    if opening:
        return "open", opening[1]
    quitting = re.fullmatch(r"(?:close|quit|kill) (?:the |my )?(.+?)(?: app)?", low)
    if quitting:
        return "quit", quitting[1]
    return "chat", said


def start_apps():
    """{name: app id} for everything in the Start menu."""
    script = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
              "Get-StartApps | ConvertTo-Json -Compress")
    for _ in range(3):  # PowerShell sometimes prints nothing when the laptop is busy
        output = subprocess.run(["powershell", "-NoProfile", "-Command", script],
                                capture_output=True, timeout=60,
                                creationflags=subprocess.CREATE_NO_WINDOW).stdout.strip()
        if output:
            break
        time.sleep(5)
    return {app["Name"].lower(): app["AppID"] for app in json.loads(output.decode("utf-8-sig"))
            if "uninstall" not in app["Name"].lower()}


def find_target(name, apps):
    """('app', id) or ('url', address) for 'open <name>', else None."""
    wanted = ALIASES.get(name, name)
    if wanted in apps:
        return "app", apps[wanted]
    if wanted in SITES:
        return "url", SITES[wanted]
    whole = re.compile(rf"(?<!\w){re.escape(wanted)}(?!\w)")
    close = sorted((found for found in apps if whole.search(found)), key=len)
    if close:
        return "app", apps[close[0]]
    if re.fullmatch(r"[\w-]+(\.[\w-]+)*\.(com|in|org|net|io|ai|dev|edu)(/\S*)?", name):
        return "url", "https://" + name
    return None


def launch(target):
    kind, value = target
    if kind == "url":
        os.startfile(value)
    else:
        subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + value])


def project_folder(request, root=BUILDS):
    """A new, empty folder named after the request."""
    words = re.findall(r"[a-z0-9]+", request.lower())
    skip = {"build", "create", "make", "code", "write", "develop", "me", "a", "an", "the", "please"}
    slug = "-".join([w for w in words if w not in skip][:5])[:40] or "project"
    folder, number = Path(root) / slug, 2
    while folder.exists():
        folder, number = Path(root) / f"{slug}-{number}", number + 1
    folder.mkdir(parents=True)
    return folder


def build_with_claude(request):
    """Open Claude Code in its own window. It asks the user before it changes anything."""
    claude = shutil.which("claude")
    if not claude:
        return None
    folder = project_folder(request)
    subprocess.Popen([claude, f"I asked my desktop assistant for this: {request}"], cwd=folder,
                     creationflags=subprocess.CREATE_NEW_CONSOLE)
    return folder


def persona(name):
    return (f"You are Jarvis, a warm, witty and capable assistant on {name}'s Windows laptop. "
            "Your reply is shown and read aloud, so use plain text with no markdown, usually in "
            f"under four sentences. It is {datetime.now():%A %d %B %Y, %H:%M}. In this chat you "
            "cannot browse or touch the laptop. To make something, tell them to type "
            "'build ...'; to check the laptop, 'health'.")


def ask_claude(history, name):
    """Reply from Claude with every tool switched off. Raises if Claude Code is not signed in."""
    claude = shutil.which("claude")
    if not claude:
        raise RuntimeError("Claude Code is not installed")
    talk = "\n".join(f"{'Jarvis' if m['role'] == 'assistant' else name}: {m['content']}"
                     for m in history)
    done = subprocess.run(
        [claude, "-p", "--safe-mode", "--tools", "", "--strict-mcp-config",
         "--no-session-persistence", "--model", CLAUDE_MODEL, "--system-prompt", persona(name)],
        input=talk, capture_output=True, encoding="utf-8", errors="replace", timeout=90,
        cwd=ROOT, creationflags=subprocess.CREATE_NO_WINDOW)
    if done.returncode or not done.stdout.strip():
        raise RuntimeError((done.stdout or done.stderr).strip()[:200] or "no answer")
    return done.stdout.strip()


def ask_local(history, name):
    """Reply from the AI running on this laptop. Nothing leaves the machine."""
    body = {"model": LOCAL_MODEL, "stream": False, "keep_alive": "2m",
            "messages": [{"role": "system", "content": persona(name)}, *history],
            "options": {"num_ctx": 2048, "num_predict": 200}}
    for attempt in (1, 2):  # the first try can fail while the model is still loading
        request = urllib.request.Request(OLLAMA, data=json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                return json.load(response)["message"]["content"].strip()
        except urllib.error.HTTPError:
            if attempt == 2:
                raise
            time.sleep(3)


def answer(history, name):
    """(reply, who answered). Claude first, the local AI if Claude is unavailable."""
    try:
        return ask_claude(history, name), "Claude"
    except (OSError, RuntimeError, subprocess.SubprocessError):
        return ask_local(history, name), "local AI"


class Reminders:
    """Saved to a file so they survive a restart."""

    def __init__(self, path=ROOT / "reminders.json"):
        self.path = Path(path)
        try:
            self.items = [(float(due), str(text)) for due, text in
                          json.loads(self.path.read_text(encoding="utf-8"))]
        except (OSError, ValueError, TypeError):
            self.items = []

    def save(self):
        self.path.write_text(json.dumps(self.items), encoding="utf-8")

    def add(self, due, text):
        self.items = sorted([*self.items, (due, text)])
        self.save()

    def clear(self):
        self.items = []
        self.save()

    def pop_due(self, now):
        due = [item for item in self.items if item[0] <= now]
        if due:
            self.items = [item for item in self.items if item[0] > now]
            self.save()
        return [text for _, text in due]
