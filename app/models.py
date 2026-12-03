"""Lippenlese-Modelle beim ersten Start laden (nur fuer die eigenstaendige Release-App noetig).

Im Projektordner laedt start.sh die Modelle nach benchmarks/. Die fertige Tacit.app bringt sie
nicht mit (zu gross fuer GitHub Releases) und laedt sie einmalig nach
~/Library/Application Support/Tacit/benchmarks/.
"""

import ssl
import urllib.request

from app.i18n import tr
from app.paths import MODELS

HF = "https://huggingface.co/Amanvir"
FILES = [
    ("LRS3_V_WER19.1/resolve/main/model.json", "benchmarks/LRS3/models/LRS3_V_WER19.1/model.json"),
    ("LRS3_V_WER19.1/resolve/main/model.pth", "benchmarks/LRS3/models/LRS3_V_WER19.1/model.pth"),
    ("lm_en_subword/resolve/main/model.json", "benchmarks/LRS3/language_models/lm_en_subword/model.json"),
    ("lm_en_subword/resolve/main/model.pth", "benchmarks/LRS3/language_models/lm_en_subword/model.pth"),
]


def _context():
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


def missing():
    return [(u, MODELS / p) for u, p in FILES if not (MODELS / p).is_file() or (MODELS / p).stat().st_size == 0]


def ensure_models(progress=lambda msg: None):
    todo = missing()
    if not todo:
        return
    ctx = _context()
    for n, (url, dest) in enumerate(todo, 1):
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(dest.suffix + ".part")
        req = urllib.request.Request(f"{HF}/{url}", headers={"User-Agent": "Tacit"})
        with urllib.request.urlopen(req, context=ctx, timeout=60) as r, open(tmp, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            done, last = 0, -1
            while chunk := r.read(1 << 20):
                f.write(chunk)
                done += len(chunk)
                pct = int(done * 100 / total) if total else 0
                if pct != last and total > 5_000_000:
                    last = pct
                    progress(tr("Lade Modell herunter ({p} %) …", p=pct))
        tmp.replace(dest)
    progress(tr("Lippenlese-Modell wird geladen …"))
