"""Kamera-Thread: Bilder holen, Gesicht finden, Qualitaet bewerten, Aufnahmen sammeln, Vorschau liefern."""

import math
import threading
import time

import cv2
import numpy as np

from app.i18n import tr
from chaplin import find_camera_index

MODEL_FPS = 25


class Recording:
    def __init__(self, max_seconds=30):
        self.frames = []          # (t, gray, landmarks|None)
        self.max_seconds = max_seconds
        self.started = None
        self.lock = threading.Lock()

    def add(self, t, gray, lm):
        with self.lock:
            if self.started is None:
                self.started = t
            if t - self.started <= self.max_seconds:
                self.frames.append((t, gray, lm))

    @property
    def duration(self):
        with self.lock:
            if len(self.frames) < 2:
                return 0.0
            return self.frames[-1][0] - self.frames[0][0]

    def resampled(self):
        """Auf ein gleichmaessiges 25-fps-Raster bringen (das Modell erwartet 25 Bilder pro Sekunde)."""
        with self.lock:
            frames = list(self.frames)
        if len(frames) < 2:
            return [], []
        ts = np.array([f[0] for f in frames])
        grid = np.arange(ts[0], ts[-1] + 1e-6, 1.0 / MODEL_FPS)
        idx = np.clip(np.searchsorted(ts, grid), 0, len(ts) - 1)
        prev = np.clip(idx - 1, 0, len(ts) - 1)
        idx = np.where(np.abs(ts[prev] - grid) < np.abs(ts[idx] - grid), prev, idx)
        return [frames[i][1] for i in idx], [frames[i][2] for i in idx]


class Camera:
    def __init__(self, name_hint="FaceTime"):
        self.name_hint = name_hint
        self.index = None
        self.users = {}                 # Name -> Ablaufzeit (None = dauerhaft)
        self.recordings = set()
        self.lock = threading.Lock()
        self.new_frame = threading.Condition()
        self.thread = None
        self.running = False
        self.error = None
        self.jpeg = None                # Vorschau (gespiegelt)
        self.mouth_jpeg = None          # Mundausschnitt fuer das Overlay
        self.info = {"face": False}
        self.coach = False              # FaceMesh fuer Artikulations-Feedback
        self.frame_count = 0
        self.on_status = lambda running: None
        self._mouth_hist = []
        self._models = None
        self._model_lock = threading.Lock()

    # ------------------------------------------------------------------ Lebenszyklus
    def acquire(self, user, seconds=None):
        with self.lock:
            self.users[user] = None if seconds is None else time.time() + seconds
            if self.running:
                return
            old = self.thread
        if old is not None and old.is_alive():
            old.join(3)  # vorherigen Kamera-Thread sauber beenden lassen
        with self.lock:
            if not self.running:
                self.running = True
                self.error = None
                self.thread = threading.Thread(target=self._loop, daemon=True)
                self.thread.start()

    def release(self, user, linger=0):
        with self.lock:
            if user in self.users:
                if linger > 0:
                    self.users[user] = time.time() + linger
                else:
                    del self.users[user]

    def _should_run(self):
        now = time.time()
        with self.lock:
            for k, exp in list(self.users.items()):
                if exp is not None and exp < now:
                    del self.users[k]
            if not self.users and not self.recordings:
                self.running = False
            return self.running

    @property
    def is_live(self):
        return self.running and self.frame_count > 0

    # ------------------------------------------------------------------ Aufnahmen
    def start_recording(self):
        rec = Recording()
        with self.lock:
            self.recordings.add(rec)
        return rec

    def stop_recording(self, rec):
        with self.lock:
            self.recordings.discard(rec)
        return rec

    # ------------------------------------------------------------------ Hauptschleife
    def _open(self):
        # Kamerafreigabe selbst ueber macOS anfragen. OpenCV kann den Dialog aus einem
        # Hintergrund-Thread nicht anzeigen und scheitert sonst still.
        from app import macos
        if macos.camera_status() == "unknown":
            answered = threading.Event()
            macos.request_camera(lambda ok: answered.set())
            answered.wait(120)
        if macos.camera_status() != "granted":
            self.error_reason = "permission"
            return None
        self.error_reason = None
        if self.index is None:
            self.index = find_camera_index(self.name_hint)
        cap = cv2.VideoCapture(self.index)
        deadline = time.time() + 8
        while not cap.isOpened() and time.time() < deadline:
            time.sleep(0.4)
            cap.release()
            cap = cv2.VideoCapture(self.index)
        if not cap.isOpened():
            return None
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        cap.set(cv2.CAP_PROP_FPS, 30)
        return cap

    def prepare(self):
        """Gesichtserkennung einmal laden und dann behalten. So startet jede Aufnahme schneller,
        obwohl die Kamera dazwischen komplett aus ist."""
        with self._model_lock:
            if self._models is None:
                import mediapipe as mp
                fd = mp.solutions.face_detection
                self._models = (
                    fd.FaceDetection(min_detection_confidence=0.5, model_selection=0),
                    fd.FaceDetection(min_detection_confidence=0.5, model_selection=1),
                    mp.solutions.face_mesh.FaceMesh(max_num_faces=1, refine_landmarks=False,
                                                    min_detection_confidence=0.5),
                )
                # einmal durchlaufen lassen, damit auch die erste echte Aufnahme nicht warten muss
                blank = np.zeros((480, 640, 3), dtype=np.uint8)
                for m in self._models:
                    m.process(blank)
        return self._models

    def _loop(self):
        short, full, mesh = self.prepare()
        cap = self._open()
        if cap is None:
            if getattr(self, "error_reason", None) == "permission":
                self.error = "Kein Kamerazugriff – erlaube ihn unter Systemeinstellungen › Datenschutz › Kamera."
            else:
                self.error = "Kamera nicht verfügbar – ist sie vielleicht von einer anderen App belegt?"
            with self.lock:
                self.running = False
            self.on_status(False)
            return
        self.frame_count = 0
        self.on_status(True)
        try:
            while self._should_run():
                ok, bgr = cap.read()
                if not ok:
                    time.sleep(0.01)
                    continue
                t = time.time()
                rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
                gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
                lm, box = self._detect(rgb, short)
                if lm is None:
                    lm, box = self._detect(rgb, full)
                opening = None
                if (self.coach or self.recordings) and lm is not None:
                    opening = self._mouth_opening(rgb, mesh)
                with self.lock:
                    recs = list(self.recordings)
                for r in recs:
                    r.add(t, gray, lm)
                self.info = self._quality(gray, lm, box, opening)
                self.frame_count += 1
                self._make_previews(bgr, lm)
                with self.new_frame:
                    self.new_frame.notify_all()
        finally:
            cap.release()
            self.jpeg = self.mouth_jpeg = None
            self.info = {"face": False}
            self.frame_count = 0
            with self.lock:
                self.running = False
            self.on_status(False)
            with self.new_frame:
                self.new_frame.notify_all()

    @staticmethod
    def _detect(rgb, detector):
        res = detector.process(rgb)
        if not res.detections:
            return None, None
        h, w = rgb.shape[:2]
        best = max(res.detections, key=lambda d: d.location_data.relative_bounding_box.width)
        kp = best.location_data.relative_keypoints
        lm = np.array([[kp[i].x * w, kp[i].y * h] for i in range(4)], dtype=np.float64)
        b = best.location_data.relative_bounding_box
        return lm, (b.xmin, b.ymin, b.width, b.height)

    def _mouth_opening(self, rgb, mesh):
        res = mesh.process(rgb)
        if not res.multi_face_landmarks:
            return None
        p = res.multi_face_landmarks[0].landmark
        h, w = rgb.shape[:2]
        pt = lambda i: np.array([p[i].x * w, p[i].y * h])
        width = np.linalg.norm(pt(61) - pt(291)) + 1e-6
        return float(np.linalg.norm(pt(13) - pt(14)) / width)  # Lippenabstand relativ zur Mundbreite

    def _quality(self, gray, lm, box, opening):
        info = {"face": lm is not None, "brightness": float(gray.mean()), "level": 0.0, "articulation": None}
        issues = []
        if lm is None:
            issues.append("Kein Gesicht erkannt")
        else:
            x, y, bw, bh = box
            info["size"] = float(bw)
            cx, cy = x + bw / 2, y + bh / 2
            info["offset"] = float(max(abs(cx - 0.5), abs(cy - 0.5)))
            eye_r, eye_l = lm[0], lm[1]
            info["roll"] = float(abs(math.degrees(math.atan2(eye_l[1] - eye_r[1], eye_l[0] - eye_r[0]))))
            if info["brightness"] < 55:
                issues.append("Zu dunkel – mehr Licht aufs Gesicht")
            if bw < 0.2:
                issues.append("Etwas näher an die Kamera")
            elif bw > 0.65:
                issues.append("Etwas weiter weg von der Kamera")
            if info["offset"] > 0.22:
                issues.append("Rück dein Gesicht mehr in die Bildmitte")
            if info["roll"] > 14:
                issues.append("Kopf gerade halten")
        if opening is not None:
            self._mouth_hist.append(opening)
            self._mouth_hist = self._mouth_hist[-50:]  # ~2 Sekunden
            hist = np.array(self._mouth_hist)
            info["level"] = float(min(1.0, opening / 0.45))
            info["articulation"] = float(min(1.0, (hist.max() - hist.min()) / 0.35)) if len(hist) > 10 else None
        elif lm is None:
            self._mouth_hist = []
        info["issues"] = [tr(i) for i in issues]
        info["ok"] = not issues
        return info

    def _make_previews(self, bgr, lm):
        small = cv2.resize(bgr, (480, 360))
        self.jpeg = cv2.imencode(".jpg", cv2.flip(small, 1), [cv2.IMWRITE_JPEG_QUALITY, 72])[1].tobytes()
        if lm is not None:
            mx, my = lm[3]
            eye_dist = np.linalg.norm(lm[0] - lm[1])
            half = max(30, int(eye_dist * 0.9))
            h, w = bgr.shape[:2]
            x0, y0 = int(max(0, mx - half)), int(max(0, my - half * 0.85))
            x1, y1 = int(min(w, mx + half)), int(min(h, my + half * 1.15))
            crop = bgr[y0:y1, x0:x1]
            if crop.size:
                crop = cv2.resize(crop, (96, 96))
                self.mouth_jpeg = cv2.imencode(".jpg", cv2.flip(crop, 1), [cv2.IMWRITE_JPEG_QUALITY, 75])[1].tobytes()

    def wait_frame(self, timeout=1.0):
        with self.new_frame:
            self.new_frame.wait(timeout)
