"""Startpunkt: Fenster, Menueleiste und Tastenkuerzel aufsetzen."""

import os
import sys
import threading
import time
import warnings

warnings.filterwarnings("ignore")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")
os.environ.setdefault("GLOG_minloglevel", "2")
os.environ.setdefault("OPENCV_AVFOUNDATION_SKIP_AUTH", "1")  # Kamerafreigabe fragt die App selbst an

from app import paths  # noqa: E402  (setzt das Arbeitsverzeichnis)
from app import macos  # noqa: E402

# Per Doppelklick gestartet (Tacit.app): Ausgaben in eine Logdatei statt ins Leere
if os.environ.get("TACIT_BUNDLE") and not sys.stdout.isatty():
    _log = open(os.path.expanduser("~/Library/Logs/Tacit.log"), "a", buffering=1)
    os.dup2(_log.fileno(), 1)
    os.dup2(_log.fileno(), 2)

GLASS = macos.glass_available()

macos.set_app_identity("Tacit")

import webview  # noqa: E402
from PyObjCTools import AppHelper  # noqa: E402

from app.controller import OVERLAY_SIZE, Controller  # noqa: E402

HOTKEY_LABELS = {"right_option": "rechte ⌥ Wahltaste", "right_command": "rechte ⌘ Befehlstaste", "fn": "fn-Taste"}


class Api:
    """Wird im Browserfenster als window.pywebview.api.* angeboten."""

    def __init__(self, ctl, base_url):
        self._ctl = ctl
        self._base = base_url

    # ------------------------------------------------------------------ Zustand
    def init(self):
        c = self._ctl
        return {"status": c.status(), "settings": c.settings.data, "history": c.history.items[:50],
                "calibration": c.calibration_state(), "base": self._base, "hotkey_labels": HOTKEY_LABELS,
                "glass": GLASS}

    def set_setting(self, key, value):
        c = self._ctl
        c.settings.set(key, value)
        if key == "accuracy" and c.reader:
            c.reader.set_accuracy(value)
        elif key == "llm_enabled" and value:
            c.llm.load()
        elif key == "personal_model_enabled" and c.reader:
            c.reader.use_personal_model(bool(value))
        elif key == "hotkey" and c.hotkey:
            c.hotkey.key = value
        elif key == "language":
            from app import i18n
            i18n.set_language(value)
            if c.statusitem:
                c.statusitem.relabel()
            # Overlay-Fenster ueber die neue Sprache informieren (nicht auf dem Main-Thread warten)
            threading.Thread(target=c.emit, args=("settings", c.settings.data),
                             kwargs={"targets": ("overlay",)}, daemon=True).start()
        c.push_status()
        return c.settings.data

    # ------------------------------------------------------------------ Berechtigungen
    def request_permission(self, kind):
        if kind == "camera":
            if macos.camera_status() == "denied":
                macos.open_privacy_settings("camera")
            else:
                macos.request_camera(lambda ok: self._ctl.push_status())
        elif kind == "accessibility":
            macos.request_accessibility()
            if not macos.accessibility_granted():
                macos.open_privacy_settings("accessibility")
        elif kind == "input":
            macos.request_input_monitoring()
            if not macos.input_monitoring_granted():
                macos.open_privacy_settings("input")
        install_hotkey(self._ctl)
        return self._ctl.status()

    def refresh_status(self):
        install_hotkey(self._ctl)
        time.sleep(0.15)
        return self._ctl.status()

    # ------------------------------------------------------------------ Aufnahme aus dem Fenster
    def set_capture_mode(self, mode=None, payload=None):
        self._ctl.ui_capture = {"mode": mode, "payload": payload} if mode else None

    def capture_toggle(self, mode, payload=None):
        c = self._ctl
        if c.rec is not None:
            c.stop_capture()
            return "stopped"
        return "started" if c.start_capture(mode, payload) else "busy"

    def capture_cancel(self):
        self._ctl.cancel_capture(silent=True)

    def coach(self, on):
        c = self._ctl
        c.coach_users = 1 if on else 0
        c.camera.coach = bool(on)

    # ------------------------------------------------------------------ Personalisierung
    def train(self):
        self._ctl.train_personal()

    def reset_personal(self, recordings=True):
        self._ctl.reset_personal(recordings)
        return self._ctl.calibration_state()

    def calibration(self):
        return self._ctl.calibration_state()

    # ------------------------------------------------------------------ Verschiedenes
    def copy(self, text):
        macos.copy_text(text)

    def clear_history(self):
        self._ctl.history.clear()
        return []

    def finish_onboarding(self):
        self._ctl.settings.set("onboarding_done", True)

    def relaunch(self):
        os.execv(sys.executable, [sys.executable, "-m", "app"])

    def quit(self):
        quit_app(self._ctl)


def quit_app(ctl):
    try:
        ctl.camera.users.clear()
        ctl.camera.recordings.clear()
    finally:
        os._exit(0)


def debug_dump(window):
    """Nur fuer die Entwicklung (TACIT_DEBUG=1): Fensterinhalt und JS-Fehler ins Log schreiben."""
    window.evaluate_js("window.__errors=[];window.addEventListener('error',e=>window.__errors.push(e.message))")
    last = None
    while True:
        time.sleep(3)
        try:
            out = window.evaluate_js("JSON.stringify({text: document.body.innerText.slice(0, 600), errors: window.__errors})")
        except Exception as e:
            out = f"evaluate_js fehlgeschlagen: {e}"
        if out != last:
            print("[DEBUG]", out, flush=True)
            last = out


def install_hotkey(ctl):
    def attempt():
        if ctl.hotkey is None:
            ctl.hotkey = macos.Hotkey(ctl.settings["hotkey"],
                                      lambda: ctl.key_event("press"),
                                      lambda held: ctl.key_event("release", held),
                                      lambda: ctl.key_event("cancel"),
                                      lambda: ctl.key_event("escape"))
        if not ctl.hotkey.active:
            ctl.hotkey.install()
        threading.Thread(target=ctl.push_status, daemon=True).start()
    AppHelper.callAfter(attempt)


def run():
    ctl = Controller()
    from app.server import start_server
    base = start_server(ctl.camera)
    api = Api(ctl, base)

    main = webview.create_window(
        "Tacit", f"{base}/index.html", js_api=api, width=980, height=680, min_size=(820, 580),
        frameless=True, easy_drag=False, transparent=True, vibrancy=True, background_color="#000000")
    overlay = webview.create_window(
        "Tacit Overlay", f"{base}/overlay.html", js_api=api, width=OVERLAY_SIZE[0], height=OVERLAY_SIZE[1],
        frameless=True, easy_drag=False, transparent=True, on_top=True, focus=False, hidden=True,
        resizable=False, shadow=False, background_color="#000000")
    ctl.windows = {"main": main, "overlay": overlay}

    def on_closing():
        # Schliessen versteckt das Fenster nur – die App laeuft in der Menueleiste weiter
        macos.hide_window(main.native)
        macos.set_dock_visible(False)
        api.set_capture_mode(None)
        api.coach(False)
        # evaluate_js darf nicht auf dem Main-Thread warten
        threading.Thread(target=ctl.emit, args=("window", {"visible": False}),
                         kwargs={"targets": ("main",)}, daemon=True).start()
        return False

    main.events.closing += on_closing

    def open_main():
        macos.set_dock_visible(True)
        macos.show_main_window(main.native)
        ctl.emit("window", {"visible": True}, targets=("main",))

    def toggle_llm():
        api.set_setting("llm_enabled", not ctl.settings["llm_enabled"])
        ctl.emit("settings", ctl.settings.data, targets=("main",))

    def paste_last():
        if ctl.last_text:
            time.sleep(0.2)
            macos.insert_text(ctl.last_text + " ")

    def started():
        main.events.shown.wait(10)
        def setup():
            ctl.statusitem = macos.StatusItem({"open": open_main, "paste_last": paste_last,
                                               "toggle_llm": toggle_llm, "quit": lambda: quit_app(ctl)})
            ctl.statusitem.take_over_quit()
            macos.style_main_window(main.native)
            macos.style_vibrancy(main.native, glass=GLASS)
            macos.setup_overlay(overlay.native, *OVERLAY_SIZE)
        AppHelper.callAfter(setup)
        install_hotkey(ctl)
        time.sleep(0.5)
        ctl.push_status()
        if os.environ.get("TACIT_DEBUG"):
            threading.Thread(target=debug_dump, args=(main,), daemon=True).start()
        # Tastenkuerzel nachinstallieren, sobald die Berechtigung erteilt wurde
        while True:
            time.sleep(2.0)
            if ctl.hotkey is not None and not ctl.hotkey.active and macos.input_monitoring_granted():
                install_hotkey(ctl)

    icon = paths.WEB / "icon.png"
    webview.start(started, private_mode=True, icon=str(icon) if icon.exists() else None)
