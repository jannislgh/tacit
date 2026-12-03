"""Lippenlese-Modell (Auto-AVSR, LRS3) fuer Live-Aufnahmen und persoenliche Feinabstimmung."""

import copy
import random
import re
import threading
from configparser import ConfigParser

import numpy as np
import torch

from app.i18n import tr
from app.paths import ADAPTER, CONFIG, MODELS
from pipelines.model import AVSR
from pipelines.detectors.mediapipe.video_process import VideoProcess
from espnet.nets.pytorch_backend.transformer.add_sos_eos import add_sos_eos
from espnet.nets.pytorch_backend.transformer.mask import target_mask

MODEL_FPS = 25
BEAM = {"fast": 8, "balanced": 16, "best": 40}
MEAN, STD = 0.421, 0.165


class RecognitionError(Exception):
    """Fehler mit einer verstaendlichen Meldung fuer die Oberflaeche."""


def normalize_text(text):
    text = text.upper().replace("’", "'")
    text = re.sub(r"[^A-Z0-9' ]+", " ", text)
    return " ".join(text.split())


def word_errors(ref, hyp):
    """Wortfehler (Levenshtein auf Wortebene) und Anzahl Referenzwoerter."""
    r, h = normalize_text(ref).split(), normalize_text(hyp).split()
    d = list(range(len(h) + 1))
    for i in range(1, len(r) + 1):
        prev, d[0] = d[0], i
        for j in range(1, len(h) + 1):
            cur = min(d[j] + 1, d[j - 1] + 1, prev + (r[i - 1] != h[j - 1]))
            prev, d[j] = d[j], cur
    return d[len(h)], max(1, len(r))


class LipReader:
    def __init__(self, accuracy="balanced", device="cpu"):
        cfg = ConfigParser()
        cfg.read(CONFIG)
        g = lambda s, k: str(MODELS / cfg.get(s, k))  # Modellpfade relativ zum Modellordner
        self.device = torch.device(device)
        self.avsr = AVSR(
            "video", g("model", "model_path"), g("model", "model_conf"),
            g("model", "rnnlm"), g("model", "rnnlm_conf"),
            cfg.getfloat("decode", "penalty"), cfg.getfloat("decode", "ctc_weight"),
            cfg.getfloat("decode", "lm_weight"), BEAM.get(accuracy, 16), self.device,
        )
        self.model = self.avsr.model
        self.video_process = VideoProcess(convert_gray=False)
        self.lock = threading.Lock()
        self.piece_ids = {p: i for i, p in enumerate(self.avsr.token_list)}
        self.max_piece = max(len(p) for p in self.avsr.token_list)
        # Diese Teile werden bei der Personalisierung angepasst (visuelles Frontend + Projektion)
        self.adapt_prefixes = ("encoder.frontend.", "encoder.embed.")
        self.base_state = {k: v.detach().clone() for k, v in self.model.state_dict().items()
                           if k.startswith(self.adapt_prefixes)}
        self.personal_loaded = False

    # ------------------------------------------------------------------ Einstellungen
    def set_accuracy(self, accuracy):
        beam = BEAM.get(accuracy, 16)
        bs = self.avsr.beam_search
        bs.beam_size = beam
        bs.pre_beam_size = int(1.5 * beam)

    def use_personal_model(self, enabled):
        with self.lock:
            if enabled and ADAPTER.exists():
                state = torch.load(ADAPTER, map_location="cpu")
                self.model.load_state_dict(state, strict=False)
                self.personal_loaded = True
            else:
                self.model.load_state_dict(self.base_state, strict=False)
                self.personal_loaded = False
        return self.personal_loaded

    # ------------------------------------------------------------------ Vorverarbeitung
    def crop_mouth(self, frames, landmarks):
        """Graustufen-Frames + Gesichtspunkte -> ausgerichtete Mundausschnitte (T, 96, 96) uint8."""
        found = sum(lm is not None for lm in landmarks)
        if found == 0:
            raise RecognitionError("Kein Gesicht erkannt – schau beim Sprechen in die Kamera.")
        if found < 0.5 * len(landmarks):
            raise RecognitionError("Dein Gesicht war oft nicht zu sehen – bleib im Bild der Kamera.")
        lms = self.video_process.interpolate_landmarks([None if l is None else l.astype(np.float64) for l in landmarks])
        try:
            seq = self.video_process.crop_patch(frames, lms)
        except Exception:
            raise RecognitionError("Dein Gesicht ist zu weit am Bildrand – rück etwas in die Mitte.")
        return np.asarray(seq, dtype=np.uint8)

    def to_tensor(self, crops, train=False):
        x = torch.from_numpy(crops).float() / 255.0  # (T, 96, 96)
        if train:
            dy, dx = random.randint(0, 8), random.randint(0, 8)
        else:
            dy = dx = 4
        x = x[:, dy:dy + 88, dx:dx + 88]
        if train and x.shape[0] > 20 and random.random() < 0.5:
            # kurze Zeitmaske (wie beim Training von Auto-AVSR), macht die Anpassung robuster
            t0 = random.randint(0, x.shape[0] - 8)
            x[t0:t0 + random.randint(2, 6)] = x.mean()
        x = (x - MEAN) / STD
        return x.unsqueeze(0)  # (1, T, 88, 88)

    # ------------------------------------------------------------------ Erkennung
    def recognize_crops(self, crops):
        with self.lock:
            text = self.avsr.infer(self.to_tensor(crops))
        return " ".join(text.split())

    def warmup(self):
        dummy = (np.random.rand(30, 96, 96) * 255).astype(np.uint8)
        self.recognize_crops(dummy)

    # ------------------------------------------------------------------ Personalisierung
    def text_to_ids(self, text):
        """Text -> Subwort-IDs (Segmentierung mit moeglichst wenigen Teilen aus dem Modellvokabular)."""
        ids = []
        for word in normalize_text(text).split():
            s = "▁" + word
            n = len(s)
            best = [(0, [])] + [(1e9, None)] * n
            for i in range(n):
                if best[i][1] is None:
                    continue
                for j in range(i + 1, min(n, i + self.max_piece) + 1):
                    pid = self.piece_ids.get(s[i:j])
                    if pid is not None and best[i][0] + 1 < best[j][0]:
                        best[j] = (best[i][0] + 1, best[i][1] + [pid])
            if best[n][1] is not None:
                ids += best[n][1]
        return ids

    def _loss(self, x, ys):
        m = self.model
        hs, _ = m.encoder(x.unsqueeze(0).to(self.device), None)  # (1, T, D)
        ys_pad = torch.tensor([ys], dtype=torch.long, device=self.device)
        hlens = torch.tensor([hs.size(1)], device=self.device)
        loss_ctc = m.ctc(hs, hlens, ys_pad)
        ys_in, ys_out = add_sos_eos(ys_pad, m.sos, m.eos, m.ignore_id)
        pred, _ = m.decoder(ys_in, target_mask(ys_in, m.ignore_id), hs, None)
        loss_att = m.criterion(pred, ys_out)
        return m.mtlalpha * loss_ctc + (1 - m.mtlalpha) * loss_att

    def evaluate(self, samples):
        errs = words = 0
        hyps = []
        for crops, text in samples:
            hyp = self.recognize_crops(crops)
            e, n = word_errors(text, hyp)
            errs, words = errs + e, words + n
            hyps.append(hyp)
        return errs / max(1, words), hyps

    def personalize(self, samples, progress=lambda frac, msg: None, epochs=6, lr=5e-5):
        """Feinabstimmung auf die Aufnahmen der Person.

        samples: Liste von (crops uint8 (T,96,96), Satz). Ein Teil wird zurueckgehalten, um zu pruefen,
        ob die Anpassung wirklich hilft. Nur dann wird sie gespeichert.
        """
        if len(samples) < 6:
            raise RecognitionError("Bitte nimm mindestens 6 Sätze auf.")
        samples = list(samples)
        holdout = samples[3::4]
        train = [s for i, s in enumerate(samples) if i % 4 != 3]

        with self.lock:
            # Ausgangspunkt: Basismodell
            self.model.load_state_dict(self.base_state, strict=False)
        progress(0.02, "Prüfe Ausgangsgenauigkeit …")
        base_wer, _ = self.evaluate(holdout)

        params = [p for n, p in self.model.named_parameters() if n.startswith(self.adapt_prefixes)]
        for n, p in self.model.named_parameters():
            p.requires_grad = n.startswith(self.adapt_prefixes)
        opt = torch.optim.AdamW(params, lr=lr, weight_decay=0.0)
        targets = [(c, self.text_to_ids(t)) for c, t in train]
        targets = [(c, ids) for c, ids in targets if ids]

        steps = epochs * len(targets)
        step = 0
        with self.lock:
            try:
                self.model.train()
                for mod in self.model.modules():  # BatchNorm-Statistiken bei Batchgroesse 1 einfrieren
                    if isinstance(mod, (torch.nn.BatchNorm1d, torch.nn.BatchNorm2d, torch.nn.BatchNorm3d)):
                        mod.eval()
                for ep in range(epochs):
                    random.shuffle(targets)
                    total = 0.0
                    for crops, ids in targets:
                        opt.zero_grad()
                        loss = self._loss(self.to_tensor(crops, train=True), ids)
                        loss.backward()
                        torch.nn.utils.clip_grad_norm_(params, 5.0)
                        opt.step()
                        total += float(loss)
                        step += 1
                        progress(0.05 + 0.85 * step / steps, tr("Lerne deine Lippenbewegungen … (Runde {a} von {b})", a=ep + 1, b=epochs))
            finally:
                self.model.eval()
                for p in self.model.parameters():
                    p.requires_grad = False

        progress(0.93, "Prüfe, ob es besser geworden ist …")
        new_wer, _ = self.evaluate(holdout)
        improved = new_wer <= base_wer
        if improved:
            state = {k: v.detach().clone() for k, v in self.model.state_dict().items()
                     if k.startswith(self.adapt_prefixes)}
            torch.save(state, ADAPTER)
            self.personal_loaded = True
        else:
            with self.lock:
                self.model.load_state_dict(self.base_state, strict=False)
            self.personal_loaded = False
        progress(1.0, "Fertig")
        return {"before": base_wer, "after": new_wer, "kept": improved}
