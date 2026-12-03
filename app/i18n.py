"""Sprache der App (Deutsch/Englisch).

Texte stehen im Code auf Deutsch. Die englischen Fassungen liegen in app/web/en.json
(Schluessel = deutscher Text). Die Oberflaeche im Browserfenster nutzt dieselbe Datei.
"""

import json

from app.paths import WEB

LANGS = ("de", "en")
lang = "de"

try:
    EN = json.loads((WEB / "en.json").read_text(encoding="utf-8"))
except Exception:
    EN = {}
_DE = {v: k for k, v in EN.items()}  # Englisch -> Deutsch, zum Zuruecksetzen


def system_language():
    try:
        import Foundation
        first = str(Foundation.NSLocale.preferredLanguages()[0])
        return "de" if first.lower().startswith("de") else "en"
    except Exception:
        return "de"


def set_language(value):
    global lang
    lang = value if value in LANGS else "de"


def tr(text, **kw):
    """Text in der aktuellen Sprache; {name}-Platzhalter werden mit kw gefuellt."""
    out = EN.get(text, text) if lang == "en" else text
    return out.format(**kw) if kw else out


def retr(text):
    """Bereits uebersetzten festen Text in die aktuelle Sprache bringen (nach einem Sprachwechsel)."""
    if not isinstance(text, str):
        return text
    if lang == "en":
        return EN.get(text, text)
    return _DE.get(text, text)
