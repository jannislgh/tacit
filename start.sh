#!/bin/bash
# Tacit – Einrichtung und Start der App
set -e
cd "$(dirname "$0")"

# 1) uv (Python-Paketmanager) installieren, falls nicht vorhanden
if ! command -v uv >/dev/null 2>&1; then
  if command -v brew >/dev/null 2>&1; then
    brew install uv
  else
    curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH="$HOME/.local/bin:$PATH"
  fi
fi

# 2) Modelle von Hugging Face laden (nur beim ersten Start, ca. 1 GB)
get() {
  if [ ! -s "$2" ]; then
    mkdir -p "$(dirname "$2")"
    echo "Lade $2 ..."
    curl -L --fail -o "$2" "$1"
  fi
}
HF=https://huggingface.co/Amanvir
get $HF/LRS3_V_WER19.1/resolve/main/model.json benchmarks/LRS3/models/LRS3_V_WER19.1/model.json
get $HF/LRS3_V_WER19.1/resolve/main/model.pth  benchmarks/LRS3/models/LRS3_V_WER19.1/model.pth
get $HF/lm_en_subword/resolve/main/model.json  benchmarks/LRS3/language_models/lm_en_subword/model.json
get $HF/lm_en_subword/resolve/main/model.pth   benchmarks/LRS3/language_models/lm_en_subword/model.pth

# 3) Python-Umgebung einrichten (nur wenn sich requirements.txt geaendert hat)
if [ ! -x .venv/bin/python ]; then
  uv venv --python 3.12 .venv
fi
if [ ! -f .venv/.installed ] || [ requirements.txt -nt .venv/.installed ]; then
  echo "Installiere Python-Pakete (beim ersten Mal ein paar Minuten) ..."
  uv pip install --python .venv/bin/python -r requirements.txt
  touch .venv/.installed
fi

# 4) Tacit.app bauen (nativer Starter fuer das aktuelle macOS-Design mit Liquid Glass)
BIN=Tacit.app/Contents/MacOS/Tacit
if [ ! -x "$BIN" ] || [ app/launcher/main.c -nt "$BIN" ] || [ app/launcher/build_app.sh -nt "$BIN" ]; then
  app/launcher/build_app.sh || true
fi

# 5) Starten
if [ "$1" = "--terminal" ]; then
  # Alte Terminal-Version ohne App-Oberflaeche
  exec .venv/bin/python main.py config_filename=./configs/LRS3_V_WER19.1.ini detector=mediapipe gpu_idx=-1
fi
if [ "$1" = "--hier" ] || [ ! -x "$BIN" ]; then
  # Im Terminal laufen lassen (mit allen Ausgaben, z. B. zur Fehlersuche)
  exec .venv/bin/python -m app
fi
open Tacit.app
echo "Tacit läuft – du findest es oben in der Menüleiste."
echo "Ab jetzt kannst du auch einfach Tacit.app im Ordner doppelklicken."
echo "Protokoll: ~/Library/Logs/Tacit.log"
