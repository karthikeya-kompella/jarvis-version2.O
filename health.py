"""Laptop health: battery, memory, disk, the hungriest apps, and warnings. Standard library only."""
import csv
import ctypes
import io
import shutil
import subprocess
import tempfile
from ctypes import wintypes
from pathlib import Path
from xml.etree import ElementTree

QUIET = subprocess.CREATE_NO_WINDOW
# Never offered for closing: Windows itself, and Jarvis.
PROTECTED = {"system", "system idle process", "registry", "memory compression", "explorer",
             "svchost", "csrss", "wininit", "winlogon", "services", "lsass", "smss", "dwm",
             "fontdrvhost", "sihost", "python", "pythonw", "msmpeng", "searchhost",
             "shellexperiencehost", "startmenuexperiencehost", "runtimebroker", "taskhostw",
             "ctfmon", "conhost", "audiodg", "wmiprvse"}
APP_NAMES = {"edge": "msedge", "vs code": "code", "vscode": "code", "word": "winword",
             "powerpoint": "powerpnt", "file explorer": "explorer", "google chrome": "chrome"}


class _Memory(ctypes.Structure):
    _fields_ = [("length", wintypes.DWORD), ("load", wintypes.DWORD)] + [
        (name, ctypes.c_ulonglong) for name in
        ("total", "free", "page_total", "page_free", "virtual_total", "virtual_free", "extended")]


class _Power(ctypes.Structure):
    _fields_ = [("ac", wintypes.BYTE), ("flag", wintypes.BYTE), ("percent", ctypes.c_ubyte),
                ("saver", wintypes.BYTE), ("life", wintypes.DWORD), ("full", wintypes.DWORD)]


def reading():
    memory = _Memory(ctypes.sizeof(_Memory))
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory))
    power = _Power()
    ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(power))
    disk = shutil.disk_usage("C:\\")
    return {"ram": memory.load, "ram_free": memory.free / 2**30, "charging": power.ac == 1,
            "battery": power.percent if power.percent <= 100 else None,
            "disk": round(100 * disk.used / disk.total), "disk_free": disk.free / 2**30}


def parse_battery(xml):
    """(percent of original capacity, charge cycles) from a powercfg XML report, else None."""
    values = {}
    for node in ElementTree.fromstring(xml).iter():
        name = node.tag.rsplit("}", 1)[-1]
        text = (node.text or "").strip()
        if name in ("DesignCapacity", "FullChargeCapacity", "CycleCount") and text.isdigit():
            values.setdefault(name, int(text))
    if not values.get("DesignCapacity") or not values.get("FullChargeCapacity"):
        return None
    wear = round(100 * values["FullChargeCapacity"] / values["DesignCapacity"])
    return min(wear, 100), values.get("CycleCount", 0)


def battery_wear():
    with tempfile.TemporaryDirectory() as folder:
        report = Path(folder) / "battery.xml"
        subprocess.run(["powercfg", "/batteryreport", "/xml", "/output", str(report)],
                       capture_output=True, timeout=60, creationflags=QUIET, check=True)
        return parse_battery(report.read_bytes())


def parse_tasks(text):
    """{app: (memory in MB, number of processes)} from 'tasklist /fo csv /nh'."""
    apps = {}
    for row in csv.reader(io.StringIO(text)):
        if len(row) < 5:
            continue
        name = row[0].lower().removesuffix(".exe")
        kilobytes = int("".join(c for c in row[4] if c.isdigit()) or 0)
        size, count = apps.get(name, (0, 0))
        apps[name] = size + kilobytes / 1024, count + 1
    return apps


def running():
    done = subprocess.run(["tasklist", "/fo", "csv", "/nh"], capture_output=True, timeout=30,
                          creationflags=QUIET, check=True)
    return parse_tasks(done.stdout.decode("mbcs", "replace"))


def hungriest(apps, count=3):
    usable = [(name, size) for name, (size, _) in apps.items() if name not in PROTECTED]
    return sorted(usable, key=lambda app: -app[1])[:count]


def find_app(wanted, apps):
    """The running app meant by 'close <wanted>', or None. Protected ones are never matched."""
    wanted = APP_NAMES.get(wanted, wanted)
    for name in (wanted, wanted.replace(" ", "")):
        if name in apps and name not in PROTECTED:
            return name
    return None


def close_app(name):
    """Ask the app to close, as clicking X would, so it can still offer to save. Never forced."""
    done = subprocess.run(["taskkill", "/im", name + ".exe"], capture_output=True, timeout=30,
                          creationflags=QUIET)
    return done.returncode == 0


def report(now, wear, apps):
    lines = []
    if now["battery"] is not None:
        state = "charging" if now["charging"] else "on battery"
        lines.append(f"Battery {now['battery']}%, {state}.")
    if wear:
        lines.append(f"Battery health: holds {wear[0]}% of its original capacity "
                     f"after {wear[1]} charge cycles.")
    lines.append(f"Memory {now['ram']}% used, {now['ram_free']:.1f} GB free.")
    lines.append(f"Disk C: {now['disk_free']:.0f} GB free.")
    top = hungriest(apps)
    if top:
        lines.append("Using most memory: "
                     + ", ".join(f"{name} {size / 1024:.1f} GB" for name, size in top) + ".")
        if now["ram"] >= 80:
            lines.append(f"To free some, type: close {top[0][0]}")
    return "\n".join(lines)


class Watch:
    """Turns readings into warnings, without repeating itself too often."""

    def __init__(self):
        self.next = {}
        self.full = 0  # readings in a row with memory nearly full

    def due(self, kind, now, every):
        if now < self.next.get(kind, 0):
            return False
        self.next[kind] = now + every
        return True

    def check(self, r, now):
        found = []
        if r["battery"] is not None:
            if not r["charging"] and r["battery"] <= 20 and self.due("low", now, 600):
                found.append(("low", f"Battery is at {r['battery']} percent. Please plug in."))
            if r["charging"] and r["battery"] >= 90 and self.due("high", now, 3600):
                found.append(("high", f"Battery is at {r['battery']} percent. Unplugging now "
                                      "is kinder to it."))
        self.full = self.full + 1 if r["ram"] >= 92 else 0
        if self.full >= 3 and self.due("ram", now, 1800):
            found.append(("ram", f"Memory is {r['ram']} percent full."))
        if r["disk_free"] < 15 and self.due("disk", now, 6 * 3600):
            found.append(("disk", f"Only {r['disk_free']:.0f} gigabytes free on drive C."))
        return found
