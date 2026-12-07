"""Internet side of the pets: news headlines and short AI dialogue. No extra libraries."""
import json
import logging
import os
import re
import urllib.request
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).parent
NEWS_URL = "https://news.google.com/rss?hl=en-IN&gl=IN&ceid=IN:en"
MODELS = ("google/gemma-4-31b-it:free", "nvidia/nemotron-3-ultra-550b-a55b:free",
          "openrouter/free", "google/gemma-4-26b-a4b-it:free")
STYLE = ("You are two tiny, sweet desktop pets: CAT (playful, cheeky) and PANDA (gentle, calm). "
         "They live on {name}'s laptop. Answer ONLY as 2 to 6 lines, each starting with CAT: or "
         "PANDA:. Each line under 100 characters, plain text, relevant and specific. Never invent "
         "news or facts.")


def key():
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8-sig").splitlines():
            name, sep, value = line.partition("=")
            if sep and name.strip() == "OPENROUTER_API_KEY":
                return value.strip().strip("\"'")
    return ""


def headlines(count=6):
    request = urllib.request.Request(os.environ.get("NEWS_URL", NEWS_URL),
                                     headers={"User-Agent": "Mozilla/5.0 desktop-pets"})
    with urllib.request.urlopen(request, timeout=20) as response:
        tree = ElementTree.fromstring(response.read(2_000_000))
    return [item.findtext("title", "").strip() for item in tree.iter("item")][:count]


def parse(text):
    """'CAT: hi' lines become [('cat', 'hi')]."""
    found = re.findall(r"^\W*(cat|panda)\b\W*?:\s*(.+)$", text or "", re.I | re.M)
    return [(who.lower(), line.strip(" *\"\r")[:140]) for who, line in found][:6]


def talk(name, messages):
    """Return dialogue lines, or None if no free model could answer."""
    secret = key()
    if not secret:
        return None
    body = [{"role": "system", "content": STYLE.format(name=name)}, *messages]
    for model in MODELS:
        try:
            request = urllib.request.Request(
                "https://openrouter.ai/api/v1/chat/completions",
                data=json.dumps({"model": model, "messages": body, "max_tokens": 900}).encode(),
                headers={"Authorization": f"Bearer {secret}", "Content-Type": "application/json"})
            with urllib.request.urlopen(request, timeout=40) as response:
                lines = parse(json.load(response)["choices"][0]["message"]["content"])
            if lines:
                return lines
        except Exception as error:
            logging.warning("model %s failed: %s", model, error)
    return None
