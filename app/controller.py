"""Steuerung: verbindet Tastenkuerzel, Kamera, Lippenlese-Modell, KI-Korrektur, Training und Oberflaeche."""

import json
import queue
import threading
import time
import traceback

import numpy as np

from app import macos
from app.i18n import retr, set_language, system_language, tr
from app.camera import Camera, MODEL_FPS
from app.llm import Corrector, basic_format
from app.paths import ADAPTER, CALIBRATION
from app.settings import History, Settings

SENTENCES = [
    "Can you send me the report by Friday?",
    "I will be there in about five minutes.",
    "Please remind me to call my mother tonight.",
    "What do you think about the new design?",
    "Thank you so much for your help yesterday.",
    "The meeting has been moved to next week.",
    "Let me know if you have any questions.",
    "We should buy some fresh bread and milk.",
    "Sorry, I am running a little late today.",
    "Could you share the link with the whole team?",
    "My favorite place to relax is the beach.",
    "Good morning, how was your weekend?",
]
MIN_SECONDS = 0.8
REVEAL_DELAY = 0.2


class Controller:
    def __init__(self):
        self.settings = Settings()
        if self.settings["language"] not in ("de", "en"):
            # Bestehende Installationen bleiben deutsch, neue starten in der Systemsprache
            self.settings.set("language", "de" if self.settings["onboarding_done"] else system_language())
        set_language(self.settings["language"])
        self.history = History()
        self.camera = Camera(self.settings["camera"])
        self.camera.on_status = lambda running: self.push_status()
        self.reader = None
        self.engine_state, self.engine_message = "loading", "Lippenlese-Modell wird geladen …"
        self.llm = Corrector(self.settings["llm_model"], on_status=lambda s, m: self.push_status())
        self.windows = {}              # name -> pywebview-Fenster
        self.statusitem = None
        self.hotkey = None

        self.rec = None                # laufende Aufnahme
        self.rec_mode = None           # dictate | practice | calib
        self.rec_payload = None
        self.handsfree = False
        self.press_started = None
        self.jobs = queue.Queue()
        self.key_events = queue.Queue()
        self._press_token = None
        self.revealed = False
        self.ui_capture = None         # vom Hauptfenster gewuenschter Modus fuer das Tastenkuerzel
        self.coach_users = 0
        self.training = None
        self.last_text = None
        self.last_swaps = []

        threading.Thread(target=self._load_engine, daemon=True).start()
        threading.Thread(target=self._worker, daemon=True).start()
        threading.Thread(target=self._quality_pump, daemon=True).start()
        threading.Thread(target=self._key_loop, daemon=True).start()
        threading.Thread(target=self._find_camera, daemon=True).start()
        if self.settings["llm_enabled"]:
            self.llm.load()

    # ================================================================== Laden
    def _find_camera(self):
        from chaplin import find_camera_index
        if self.camera.index is None:
            self.camera.index = find_camera_index(self.settings["camera"])
        self.camera.prepare()  # Gesichtserkennung vorab laden (ohne Kamera einzuschalten)

    def _load_engine(self):
        try:
            from app.models import ensure_models
            def progress(msg):
                self.engine_message = msg
                self.push_status()
            ensure_models(progress)
            self.engine_message = "Lippenlese-Modell wird geladen …"
            self.push_status()
            from app.vsr import LipReader
            self.reader = LipReader(self.settings["accuracy"])
            if self.settings["personal_model_enabled"]:
                self.reader.use_personal_model(True)
            self.engine_message = "Wärmt auf …"
            self.push_status()
            self.reader.warmup()
            self.engine_state, self.engine_message = "ready", "Bereit"
        except Exception as e:
            traceback.print_exc()
            self.engine_state, self.engine_message = "error", tr("Modell konnte nicht geladen werden: {e}", e=e)
        self.push_status()

    # ================================================================== Ereignisse an die Oberflaeche
    def emit(self, kind, data, targets=("main", "overlay")):
        js = f"window.onAppEvent && window.onAppEvent({json.dumps(kind)}, {json.dumps(data, ensure_ascii=False)})"
        for name in targets:
            w = self.windows.get(name)
            if w is not None:
                try:
                    w.evaluate_js(js)
                except Exception:
                    pass

    def status(self):
        return {
            "engine": self.engine_state,
            "engine_message": retr(self.engine_message),
            "camera": {"running": self.camera.running, "error": retr(self.camera.error)},
            "llm": {"state": self.llm.state, "message": retr(self.llm.message), "enabled": self.settings["llm_enabled"],
                    "model": self.settings["llm_model"]},
            "personal": {"exists": ADAPTER.exists(),
                         "active": bool(self.reader and self.reader.personal_loaded)},
            "permissions": self.permissions(),
            "hotkey_active": bool(self.hotkey and self.hotkey.active),
            "training": self._training_view(),
        }

    def _training_view(self):
        t = self.training
        if t and "message" in t:
            t = dict(t, message=retr(t["message"]))
        return t

    def push_status(self):
        st = self.status()
        self.emit("status", st, targets=("main",))
        if self.statusitem:
            text = tr({"loading": "Modell lädt …", "error": "Fehler beim Laden"}.get(self.engine_state, "Bereit"))
            if self.engine_state == "ready" and not st["hotkey_active"]:
                text = tr("Bereit – Tastenkürzel braucht noch eine Berechtigung")
            self.statusitem.set_state("loading" if self.engine_state == "loading" else "idle", status=text,
                                      llm=self.settings["llm_enabled"], has_last=self.last_text is not None)

    def permissions(self):
        return {"camera": macos.camera_status(),
                "accessibility": "granted" if macos.accessibility_granted() else "missing",
                "input": "granted" if macos.input_monitoring_granted() else "missing"}

    def _quality_pump(self):
        """Live-Feedback (Gesicht, Licht, Mundbewegung) an Fenster schicken, solange es gebraucht wird."""
        while True:
            time.sleep(0.12)
            if not self.camera.is_live:
                continue
            targets = []
            if self.coach_users > 0 or (self.rec and self.rec_mode != "dictate"):
                targets.append("main")
            if self.rec is not None and self.rec_mode == "dictate":
                targets.append("overlay")
            if targets:
                info = dict(self.camera.info)
                if self.rec is not None:
                    info["seconds"] = round(self.rec.duration, 1)
                self.emit("quality", info, targets=tuple(targets))

    # ================================================================== Tastenkuerzel
    # Die Rueckrufe des Tastenkuerzels landen in einer Warteschlange und werden der Reihe nach
    # abgearbeitet. So kann ein schnelles Loslassen nie vor dem zugehoerigen Druecken verarbeitet werden.
    def key_event(self, name, *args):
        self.key_events.put((name, args))

    def _key_loop(self):
        handlers = {"press": self.on_key_press, "release": self.on_key_release,
                    "cancel": self.on_key_cancel, "escape": self.on_escape}
        while True:
            name, args = self.key_events.get()
            try:
                handlers[name](*args)
            except Exception:
                traceback.print_exc()

    def on_key_press(self):
        if self.rec is not None:
            # freihaendig: Tippen beendet. Sicherheitsnetz: auch eine haengende Aufnahme wird beendet.
            self.handsfree = False
            self.press_started = None
            self.stop_capture()
            return
        self.press_started = time.time()
        self._press_token = object()
        mode, payload = "dictate", None
        main = self.windows.get("main")
        if self.ui_capture and main is not None and macos.window_key(main.native):
            mode, payload = self.ui_capture.get("mode", "dictate"), self.ui_capture.get("payload")
        self.start_capture(mode, payload, reveal_delay=REVEAL_DELAY)

    def on_key_release(self, held):
        if self.rec is None or self.press_started is None:
            return
        self.press_started = None
        if held < macos.Hotkey.TAP_SECONDS:
            self.handsfree = True  # kurz getippt: freihaendig weiter aufnehmen
            if not self.revealed:
                self._reveal(self.rec)
            else:
                self.emit("capture", {"state": "recording", "mode": self.rec_mode, "handsfree": True})
        else:
            self.stop_capture()

    def on_key_cancel(self):
        self._press_token = None  # verzoegerte Meldungen dieses Tastendrucks verwerfen
        if self.rec is not None and not self.handsfree:
            self.cancel_capture(silent=True)

    def on_escape(self):
        if self.rec is not None:
            self.cancel_capture()

    # ================================================================== Aufnahme
    def start_capture(self, mode="dictate", payload=None, reveal_delay=0.0):
        """reveal_delay: Overlay und Ton erst nach kurzer Zeit zeigen. Wird die Wahltaste nur fuer ein
        Tastenkuerzel wie ⌥+L (@) benutzt, bricht die Aufnahme vorher still ab und man merkt nichts."""
        token = self._press_token
        problem = None
        if self.engine_state != "ready":
            problem = ("loading", "Das Modell lädt noch – einen Moment …")
        elif self.training and self.training.get("running"):
            problem = ("error", "Gerade läuft das Training – bitte kurz warten.")
        elif macos.camera_status() == "denied":
            problem = ("error", "Kein Kamerazugriff – bitte in den Systemeinstellungen erlauben.")
        if problem:
            def show():
                if not reveal_delay or self._press_token is token:
                    self._overlay_message(problem[0], problem[1], mode)
            threading.Timer(reveal_delay, show).start() if reveal_delay else show()
            return False
        if self.rec is not None:
            return False
        self.rec_mode, self.rec_payload = mode, payload
        self.camera.acquire("recording")
        self.rec = self.camera.start_recording()
        self.revealed = False
        if reveal_delay:
            threading.Timer(reveal_delay, self._reveal, args=(self.rec,)).start()
        else:
            self._reveal(self.rec)
        return True

    def _reveal(self, rec):
        if self.rec is not rec or self.revealed:
            return
        self.revealed = True
        if self.settings["sounds"]:
            macos.play("Tink")
        state = "recording" if self.camera.is_live else "warming"
        self.emit("capture", {"state": state, "mode": self.rec_mode, "handsfree": self.handsfree})
        if self.rec_mode == "dictate":
            self._show_overlay()
        if state == "warming":
            threading.Thread(target=self._wait_live, args=(rec,), daemon=True).start()

    def _wait_live(self, rec):
        deadline = time.time() + 10
        while self.rec is rec and time.time() < deadline:
            if self.camera.is_live:
                self.emit("capture", {"state": "recording", "mode": self.rec_mode, "handsfree": self.handsfree})
                return
            if self.camera.error:
                self.cancel_capture()
                self._overlay_message("error", self.camera.error, self.rec_mode)
                return
            time.sleep(0.05)

    def stop_capture(self):
        rec, mode, payload = self.rec, self.rec_mode, self.rec_payload
        if rec is None:
            return
        self.rec, self.handsfree = None, False
        self.camera.stop_recording(rec)
        self.camera.release("recording", linger=self.settings["camera_linger_seconds"])
        if self.settings["sounds"]:
            macos.play("Pop")
        if rec.duration < MIN_SECONDS:
            self._overlay_message("error", "Zu kurz – halte die Taste, während du sprichst.", mode)
            return
        self.emit("capture", {"state": "processing", "mode": mode})
        self.jobs.put((rec, mode, payload, macos.frontmost_app()))

    def cancel_capture(self, silent=False):
        rec, mode = self.rec, self.rec_mode
        if rec is None:
            return
        self.rec, self.handsfree = None, False
        self.camera.stop_recording(rec)
        self.camera.release("recording", linger=self.settings["camera_linger_seconds"])
        if silent:
            if self.revealed:
                self.emit("capture", {"state": "idle", "mode": mode})
                self._hide_overlay_later(0)
        else:
            self._overlay_message("cancelled", "Abgebrochen", mode)

    def _overlay_message(self, state, message, mode):
        self.emit("capture", {"state": state, "mode": mode or "dictate", "message": retr(message)})
        if (mode or "dictate") == "dictate":
            self._show_overlay()
            self._hide_overlay_later(2.6)

    def _show_overlay(self):
        w = self.windows.get("overlay")
        if w is not None:
            self._overlay_token = time.time()
            macos.show_overlay(w.native, *OVERLAY_SIZE)

    def _hide_overlay_later(self, delay):
        token = getattr(self, "_overlay_token", None)

        def hide():
            time.sleep(delay)
            w = self.windows.get("overlay")
            if w is not None and self.rec is None and getattr(self, "_overlay_token", None) == token:
                self.emit("capture", {"state": "idle", "mode": "dictate"}, targets=("overlay",))
                macos.hide_window(w.native)
        threading.Thread(target=hide, daemon=True).start()

    # ================================================================== Auswertung
    def _worker(self):
        while True:
            rec, mode, payload, app = self.jobs.get()
            try:
                self._process(rec, mode, payload, app)
            except Exception as e:
                from app.vsr import RecognitionError
                msg = str(e) if isinstance(e, RecognitionError) else tr("Fehler bei der Auswertung: {e}", e=e)
                if not isinstance(e, RecognitionError):
                    traceback.print_exc()
                self._overlay_message("error", msg, mode)

    def _process(self, rec, mode, payload, app):
        frames, lms = rec.resampled()
        crops = self.reader.crop_mouth(frames, lms)
        raw = self.reader.recognize_crops(crops)
        if not raw:
            from app.vsr import RecognitionError
            raise RecognitionError("Nichts erkannt – sprich etwas deutlicher und langsamer.")

        if mode == "calib":
            idx = int(payload["index"])
            np.savez_compressed(CALIBRATION / f"satz_{idx:02d}.npz", crops=crops, text=SENTENCES[idx], hyp=raw)
            self.emit("capture", {"state": "done", "mode": mode, "raw": raw, "index": idx,
                                  "calibration": self.calibration_state()})
            return

        if mode == "practice":
            from app.vsr import word_errors
            target = (payload or {}).get("target", "")
            text = self._correct(raw, app=None)
            score = None
            if target:
                e, n = word_errors(target, text)
                score = max(0.0, 1 - e / n)
            self.emit("capture", {"state": "done", "mode": mode, "raw": raw, "text": text, "score": score})
            return

        # Diktat: korrigieren und an der Cursorposition einfuegen
        self.emit("capture", {"state": "processing", "mode": mode, "raw": raw,
                              "polishing": self._llm_active()})
        text = self._correct(raw, app=None if app[1] else app[0])
        self.last_text = text
        item = {"time": time.time(), "raw": raw, "text": text, "app": "" if app[1] else app[0]}
        self.history.add(item)
        self.emit("history", self.history.items[:50], targets=("main",))

        app, own = app
        pasted = False
        if not own and macos.accessibility_granted():
            macos.insert_text(text + " ")
            pasted = True
        else:
            macos.copy_text(text)
        msg = None if pasted else tr("In die Zwischenablage kopiert – mit ⌘V einfügen")
        self.emit("capture", {"state": "done", "mode": mode, "raw": raw, "text": text, "message": msg,
                              "swaps": self.last_swaps})
        self._hide_overlay_later(1.8 if pasted else 3.0)
        self.push_status()

    def _llm_active(self):
        return self.settings["llm_enabled"] and self.llm.state == "ready"

    def _correct(self, raw, app=None):
        if self._llm_active():
            ctx = {"vocabulary": self.settings["vocabulary"].strip(),
                   "app": app if self.settings["use_app_context"] else None,
                   "personal_examples": self.personal_examples()}
            out = self.llm.correct(raw, ctx)
            if out:
                self.last_swaps = out[1]
                return out[0]
        self.last_swaps = []
        vocab = [w.strip() for w in self.settings["vocabulary"].replace(";", ",").replace("\n", ",").split(",") if w.strip()]
        return basic_format(raw, vocab)

    # ================================================================== Personalisierung
    def calibration_state(self):
        done = {}
        for f in sorted(CALIBRATION.glob("satz_*.npz")):
            try:
                idx = int(f.stem.split("_")[1])
                with np.load(f) as d:
                    done[idx] = str(d["hyp"])
            except Exception:
                pass
        return {"sentences": SENTENCES, "recorded": {str(k): v for k, v in done.items()},
                "count": len(done), "adapter": ADAPTER.exists()}

    def personal_examples(self):
        out = []
        for f in sorted(CALIBRATION.glob("satz_*.npz")):
            try:
                with np.load(f) as d:
                    hyp, ref = str(d["hyp"]), str(d["text"])
                if hyp.strip().upper() != ref.strip().upper().rstrip("?.!"):
                    out.append((hyp, ref))
            except Exception:
                pass
        return out

    def train_personal(self):
        if self.training and self.training.get("running"):
            return
        samples = []
        for f in sorted(CALIBRATION.glob("satz_*.npz")):
            with np.load(f) as d:
                samples.append((d["crops"], str(d["text"])))
        self.training = {"running": True, "progress": 0.0, "message": tr("Starte …")}
        self.push_status()

        def progress(frac, msg):
            self.training = {"running": True, "progress": frac, "message": msg}
            self.emit("training", self.training, targets=("main",))

        def run():
            try:
                res = self.reader.personalize(samples, progress)
                if res["kept"]:
                    self.settings.set("personal_model_enabled", True)
                self.training = {"running": False, "progress": 1.0, "result": res}
            except Exception as e:
                traceback.print_exc()
                self.training = {"running": False, "error": retr(str(e))}
            self.emit("training", self.training, targets=("main",))
            self.push_status()
        threading.Thread(target=run, daemon=True).start()

    def reset_personal(self, recordings=True):
        if recordings:
            for f in CALIBRATION.glob("satz_*.npz"):
                f.unlink()
        if ADAPTER.exists():
            ADAPTER.unlink()
        if self.reader:
            self.reader.use_personal_model(False)
        self.training = None
        self.push_status()


OVERLAY_SIZE = (340, 64)
