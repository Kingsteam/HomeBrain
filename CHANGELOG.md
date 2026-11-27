# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/de/1.1.0/).

## [0.1.0] - 2026-11-27
### Neu
- Kern: Regelwerk als Daten (Fragen, Hinweis-Regeln mit festen Bausteinen „Zustand ist/nicht“, „Zahl über/unter“, „seit mindestens“), Prüfung beim Laden und Speichern.
- Rechenkern: Punkte addieren, Wahrscheinlichkeit, Ja/Nein mit Hysterese, Mindestdauer und Vorgabe bei fehlenden Daten.
- Je Frage ein Binärsensor mit `sicherheit`, `wahrscheinlichkeit`, `grund`, `daten_ok`, `seit` (Hinweisliste nicht im Recorder); ein Gerät je Bereich.
- Dienst `homebrain.frage` mit Antwort; WebSocket `homebrain/regelwerk/get|pruefen|setzen`, `homebrain/warum`, `homebrain/inventar`.
- Diagnose: Rechenzeit, Version des Regelwerks.
