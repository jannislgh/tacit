# Ideen für später

Gesammelt am 02.12.2026.

**Name:** Die App heißt jetzt **Tacit** (lat. „stillschweigend“). Design: Creme und Schwarz, Serifenschrift, ruhig und etwas verspielt, Aufbau wie eine native macOS-App. Oberfläche wahlweise Deutsch oder Englisch.

**Stand 02.12.2026:** Eine erste Version aller vier Ideen ist umgesetzt (siehe LIESMICH.md). Die App ist in Python
mit pywebview gebaut, ohne Xcode. Offen sind:
- Mit einer echten Person testen und die Erkennung feinjustieren
- Eine eigene `Lippenlesen.app` zum Doppelklicken, damit die Berechtigungen „Lippenlesen“ heißen statt „Terminal“
- Später eventuell eine native Swift-Oberfläche

## Leitprinzip: User Experience first

Bei allem, was hier dazukommt, steht die Nutzererfahrung an erster Stelle. Die App soll sich einfach, schnell und selbstverständlich anfühlen. Bei jeder Entscheidung zuerst fragen: Wie erlebt das die Person, die das Tool benutzt?

## 1. Richtige macOS-App (ähnlich wie Wispr Flow)

- Eine gut aufgebaute App statt Terminal plus Kamerafenster.
- Funktioniert ähnlich wie Wispr Flow: Hotkey drücken, stumm sprechen, der Text landet direkt im gerade aktiven Textfeld, egal in welcher App.
- Hält sich an die macOS-Richtlinien (Human Interface Guidelines) und nutzt Apples natives Design (SwiftUI, Menüleisten-App, Systemschriften, Hell- und Dunkelmodus).
- Gedanken dazu:
  - Die jetzige Version schreibt bewusst nichts in andere Apps. Das müsste dafür wieder dazukommen, mit Bedienungshilfen-Berechtigung und sauberer Abfrage der Kamera-Berechtigung.
  - Das Python-Modell könnte als Hintergrundprozess laufen, um den herum eine native Swift-Oberfläche gebaut wird. Langfristig wäre auch eine Umwandlung nach Core ML oder MLX denkbar.

## 2. Onboarding: zeigen, wie man am besten „spricht“

- Ein Einführungsbildschirm, auf dem man lernt, wie man die Lippen bewegen sollte, damit das Lippenlese-Tool möglichst viel erkennt.
- Mögliche Inhalte: deutlich artikulieren, Gesicht gut beleuchtet und frontal zur Kamera, nicht zu schnell, Mund nicht verdecken.
- Live-Rückmeldung wäre hilfreich, zum Beispiel „Gesicht erkannt“, „zu dunkel“ oder „Mund nicht sichtbar“.

## 3. Personalisierung: Das Modell lernt, wie du sprichst

- Noch besser als nur Tipps: Das Tool passt sich an die Lippenbewegungen der jeweiligen Person an.
- Ablauf: Ein Satz steht auf dem Bildschirm, man liest ihn stumm vor, und das Tool lernt aus diesen Aufnahmen mit dem bekannten Text.
- Passt gut als zweiter Teil des Onboardings (Punkt 2).
- Gedanken dazu:
  - Technisch ist das eine Feinabstimmung mit wenigen Beispielen, etwa ein kleiner Adapter (zum Beispiel LoRA), der nur ein paar Gewichte pro Person anpasst, statt das ganze Modell neu zu trainieren.
  - Die Sätze sollten möglichst viele verschiedene Mundbilder abdecken, also sogenannte phonetisch ausgewogene Sätze.
  - Das jetzige Modell (LRS3) kann nur Englisch, also müssen die Übungssätze vorerst auch englisch sein.

## 4. Kleines Sprachmodell zur Korrektur (wie beim Original-Chaplin)

- Wie im originalen Chaplin soll ein Sprachmodell den erkannten Rohtext noch einmal korrigieren.
- Aber nicht Qwen oder ähnliche größere Modelle, sondern sehr kleine, stark destillierte Modelle wie LFM von Liquid AI.
- Ziel: sehr wenig Rechenleistung, trotzdem vergleichsweise starke Ergebnisse, vor allem mit dem richtigen Kontext und einem guten Prompt.
- Gedanken dazu:
  - Der Prompt sollte erklären, dass der Text vom Lippenlesen kommt und typische Fehler enthält. Beim Lippenlesen sehen etwa p/b/m oder f/v gleich aus.
  - Als Kontext kämen die aktive App, frühere Sätze oder ein eigenes Wörterbuch infrage.
  - Lokal ausführbar über llama.cpp oder MLX, passend zum Ansatz „läuft komplett lokal“.
