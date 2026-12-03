# Tacit – stumm diktieren auf dem Mac

Basiert auf [Chaplin](https://github.com/amanvirparhar/chaplin) (MIT-Lizenz) und dem Lippenlesemodell
Auto-AVSR (LRS3, ca. 19 % Wortfehlerrate). Läuft komplett lokal.

So funktioniert es: Taste halten, stumm sprechen, loslassen. Der Text erscheint in der App, in der du gerade
schreibst, ähnlich wie bei Wispr Flow, nur mit den Lippen statt mit der Stimme.

## Starten

```bash
cd lippenlesen
./start.sh
```

Beim ersten Start werden `uv`, ca. 1 GB Modelle und die Python-Pakete geladen. Das dauert ein paar Minuten.
Danach öffnet sich die App mit einer kurzen Einführung und läuft anschließend in der **Menüleiste** (Lippen-Symbol).
Das Fenster kannst du einfach schließen.

Die alte Terminal-Version ohne App gibt es weiterhin mit `./start.sh --terminal`.

## Bedienung

| Aktion | Was passiert |
|---|---|
| **Rechte ⌥-Taste halten** | Aufnahme läuft, solange du hältst. Beim Loslassen wird der Text eingefügt. |
| **Rechte ⌥-Taste kurz tippen** | Freihändig aufnehmen. Nochmal tippen zum Einfügen. |
| **esc** | Aufnahme abbrechen |

Die Taste lässt sich in den Einstellungen ändern (rechte ⌘ oder fn).
Tastenkürzel wie ⌥+L für @ funktionieren weiter: Die Aufnahme bricht dann still ab.

Das Modell versteht im Moment nur **Englisch**.

## Funktionen

- **Einführung (Onboarding):** Berechtigungen, Kamera-Check mit Live-Feedback (Licht, Abstand, Bildmitte,
  Kopfhaltung), Tipps zum Sprechen mit Anzeige der Mundbewegung, ein Übungssatz mit Trefferquote.
- **Persönliches Modell:** 12 Sätze stumm vorlesen und dann etwa 2 Minuten trainieren. Angepasst wird der visuelle
  Teil des Modells (ca. 11,6 Mio. von 250 Mio. Parametern) an deine Lippen. Vorher und nachher wird an
  zurückgehaltenen Sätzen gemessen. Das persönliche Modell wird nur übernommen, wenn es wirklich besser erkennt.
- **KI-Korrektur mit LFM 2.5** (Liquid AI, 1,2 Mrd. Parameter, 4-Bit, über MLX, ca. 660 MB, wird beim
  Einschalten geladen). Sie arbeitet in zwei Schritten, damit das kleine Modell nichts erfinden kann:
  1. Für jedes Wort werden „Lippen-Doppelgänger“ gesucht (p/b/m, f/v, t/d/n, k/g, s/z). Das Sprachmodell bewertet,
     welche Variante des Satzes am wahrscheinlichsten ist, zum Beispiel „send be“ → „send me“ oder
     „by bother“ → „my mother“.
  2. Satzzeichen und Großschreibung. Ändert das Modell dabei ein Wort, wird das verworfen.

  Mit einbezogen werden deine typischen Verwechslungen aus dem Training, eigene Wörter (Namen, Fachbegriffe)
  und auf Wunsch der Name der aktiven App.
- **Verlauf** aller Diktate im Fenster (Übersicht), mit Rohtext und Kopieren-Knopf.

## Berechtigungen

macOS fragt beim ersten Mal nach. Startest du über das Terminal, gelten die Berechtigungen für die Terminal-App:

- **Kamera:** um die Lippen zu sehen. Sie ist nur an, solange du aufnimmst (oder eine Vorschau per Knopf eingeschaltet hast)
- **Bedienungshilfen:** um den Text einzufügen (sonst landet er in der Zwischenablage)
- **Eingabeüberwachung:** für das Tastenkürzel. Danach eventuell die App neu starten.

## Daten

Einstellungen, Verlauf, Trainingsaufnahmen (nur Mundausschnitte, 96×96 Pixel, Graustufen) und das persönliche
Modell liegen in `~/Library/Application Support/Tacit/`.

## Aufbau

- `app/` – die App: `main.py` (Fenster, Menüleiste), `controller.py` (Ablauf), `camera.py` (Kamera und Gesichtserkennung),
  `vsr.py` (Lippenlesemodell und Training), `llm.py` (KI-Korrektur), `macos.py` (Tastenkürzel, Einfügen,
  Berechtigungen), `web/` (Oberfläche)
- `pipelines/`, `espnet/` – Auto-AVSR-Modellcode aus Chaplin
- Entwicklung: `TACIT_DEBUG=1 .venv/bin/python -m app` schreibt den Fensterinhalt und JS-Fehler ins Terminal.
