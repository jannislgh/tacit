import json
import threading

from app.paths import SETTINGS, HISTORY

DEFAULTS = {
    "onboarding_done": False,
    "camera": "FaceTime",
    # Tastenkuerzel: rechte Wahltaste halten = sprechen, kurz tippen = freihaendig an/aus
    "hotkey": "right_option",
    # Kamera nur waehrend der Aufnahme an (0 = sofort aus). Neuer Name, damit alte 60-s-Werte nicht greifen.
    "camera_linger_seconds": 0,
    "accuracy": "balanced",          # fast | balanced | best
    "llm_enabled": False,
    "llm_model": "LiquidAI/LFM2.5-1.2B-Instruct-MLX-4bit",
    "vocabulary": "",
    "use_app_context": True,
    "personal_model_enabled": True,
    "sounds": True,
    "language": "",                  # "" = beim ersten Start aus der Systemsprache
}

_lock = threading.Lock()


class Settings:
    def __init__(self):
        self.data = dict(DEFAULTS)
        try:
            self.data.update(json.loads(SETTINGS.read_text()))
        except Exception:
            pass

    def __getitem__(self, key):
        return self.data.get(key, DEFAULTS.get(key))

    def set(self, key, value):
        with _lock:
            self.data[key] = value
            SETTINGS.write_text(json.dumps(self.data, indent=2, ensure_ascii=False))


class History:
    MAX = 200

    def __init__(self):
        try:
            self.items = json.loads(HISTORY.read_text())
        except Exception:
            self.items = []

    def add(self, item):
        with _lock:
            self.items.insert(0, item)
            del self.items[self.MAX:]
            HISTORY.write_text(json.dumps(self.items, indent=1, ensure_ascii=False))

    def clear(self):
        with _lock:
            self.items = []
            HISTORY.write_text("[]")
