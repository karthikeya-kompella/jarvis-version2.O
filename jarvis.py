"""Start Jarvis: the boot screen at sign-in, then it waits in the background for Ctrl+Alt+J.
Run with --quiet to skip the boot screen."""
import logging
import sys
from pathlib import Path

from PyQt6.QtCore import QDir, QLockFile, QTimer
from PyQt6.QtWidgets import QApplication

ROOT = Path(__file__).parent

if __name__ == "__main__":
    logging.basicConfig(filename=ROOT / "jarvis.log", level=logging.WARNING)
    sys.excepthook = lambda *error: logging.error("crash", exc_info=error)
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    only_one = QLockFile(QDir.temp().filePath("jarvis-hud.lock"))
    if not only_one.tryLock(100):
        sys.exit(0)  # already running; Ctrl+Alt+J opens it
    from hud import Jarvis
    jarvis = Jarvis()
    if "--quiet" not in sys.argv:
        QTimer.singleShot(4000, lambda: jarvis.show(boot=True))  # let the desktop finish loading
    sys.exit(app.exec())
