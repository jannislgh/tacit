import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = Path(__file__).resolve().parent / "web"
CONFIG = ROOT / "configs" / "LRS3_V_WER19.1.ini"

SUPPORT = Path.home() / "Library" / "Application Support" / "Tacit"
_OLD = Path.home() / "Library" / "Application Support" / "Lippenlesen"
if _OLD.exists() and not SUPPORT.exists():
    _OLD.rename(SUPPORT)  # Daten aus der Zeit vor der Umbenennung uebernehmen
CALIBRATION = SUPPORT / "kalibrierung"
ADAPTER = SUPPORT / "persoenliches_modell.pt"
SETTINGS = SUPPORT / "einstellungen.json"
HISTORY = SUPPORT / "verlauf.json"

for p in (SUPPORT, CALIBRATION):
    p.mkdir(parents=True, exist_ok=True)

# Modelle relativ zum Projektordner aufloesen (die .ini nutzt relative Pfade)
os.chdir(ROOT)
