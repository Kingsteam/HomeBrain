# HomeBrain: Hinweise für Claude

Weltmodell des Hauses als Home-Assistant-Integration (`custom_components/homebrain`, Anzeigename **HomeBrain**, großes H und B). Beantwortet Fragen mit Ja/Nein, Sicherheit und Grund. **Schaltet nie etwas.** Besitzer ist kein Entwickler: Deutsch, einfache Sprache.

## Stand
0.12.0 (Zweig `gedaechtnis-neustart`): Stand übersteht den Neustart (`sicherung.py`, Store `homebrain.stand`; `Netz.starte(jetzt, gesichert)`, `_noch_nicht_da`/`halten_bis` hält Antworten, bis ihre Quellen da sind, `seit_alt` ersetzt `last_changed`), `Frage.mindestdauer_ja_s`. 0.10.0 (Zweig `loslassen-frage-dialog`): Zustandsknoten loslassen (`Zustand.loslassen` mit `Loslassen`, `verfall_s`; `ZustandFilter.vergessen`/`_loslassen`, Auslöser zählt beim Wechsel zu wahr; „unbekannt“ unter Gleichstand + `GLEICHSTAND_ABSTAND`), neue Frage im KI-Dialog (`fokus` in `_KI`/`_anfrage`, `ki.FOKUS_ANLEITUNG`; Panel: Formular `nf-anlegen`, `K.fokus`/`K.fokusBasis` als erste `basis`, Vorschau `U.vorschau` in `vNetz`). 0.9.1 (Zweig `panel-netz-breit`): Netz-Ansicht volle Breite (`U.breite` aus `zeichne`, Stufen in Unterreihen `o.reihe`, ResizeObserver), Editor als Seitenblatt nur bei Auswahl, Klarnamen über `kiQuelleName`, Ebenen-Stil mit `--hw18-*`. 0.9.0 (Zweig `netz`): Kanten mit Voraussetzung (`Hinweis.nur_wenn`, in `rechner._rechne` anteilig, `Beitrag.ruht`), Netz-Ansicht als echte Netzgrafik (`netzGraf`/`vNetz`: Reihen, Sensoren als Punkte, Zwischenplätze für lange Linien), Verknüpfen und Voraussetzung im Editor; KI-Dialog robuster (Netz mit harmlosen Namen und ohne Vorgabewerte `regelwerk_anonym(knapp=True)`, Entwurf mit Fehlern bleibt `basis` samt Abschnitt „Fehler im Entwurf“, `ki.lies_antwort_genau` rettet abgeschnittene Antworten, einmal Nachfassen in `ws_ki_senden`). 0.8.1 (Zweig `dialog`): KI-Dialog als Gespräch über mehrere Runden (Entwurf als `basis`), Messgrößen vorschlagen, Katalog mit Bezeichnung aus harmlosen Wörtern (`woerter.py`), mehr Domänen. 0.8.0 (Zweig `nachfragen`, baut auf `oberflaeche`): KI-Dienst je Anfrage wählbar (Home Assistant oder eigener Dienst mit Token, `ki_dienst.py`), Reiter „Auffälliges“ (`wache.py`), Mitteilung bei massiven Fällen und Nachfragen einmal je Fall (`melder.py`). 0.7.0 (Zweig `oberflaeche`, baut auf `schlussnetz`): Panel (`frontend/homebrain-panel.js`, reines JavaScript ohne Build), KI-Dialog für neue Netze, Umschlüsselung für die KI, Messpunkte bewerten (Kanten, Weglass-Probe, Kandidaten), Test-Instanz (`devtools/testinstanz`), unscharfe Zahlen-Vergleiche (`bedingung.unschaerfe`). 0.6.0 (Zweig `schlussnetz`, baut auf `phase-5-netz`): Muster (`folge`), Tageszeit, Zustandsknoten mit Wegen, Toren und verborgenen Ursachen, sichere Momente (Anker, Prüfpunkte), Gewohnheiten, Fehlerkosten, Bilanz, veraltete Quellen, Nachrechner, Sensor-Gesundheit; Rechenkern ohne HA. 0.5.0 (Zweig `phase-5-netz`, baut auf `phase-4-gewichte`): Schlussnetz Stufe 1 (Merkmale, Verweise `merkmal.`/`schluss.`, gewichtete Kanten mit `punkte_nein`, Gruppen, Rechnung in Netz-Reihenfolge). 0.4.0: alle Gewichte im Regelwerk, „weg“ gewogen, Attribut-Bedingungen, Schema und Sensorkatalog. Davor 0.3.0: Regelwerk, Rechenkern, Binärsensoren, Ortsfragen (`ort.py`), Dienst `homebrain.frage`, WebSocket-Befehle, Diagnose. Nur simuliert getestet.

## Regeln
- Skill `ha-erweiterung` gilt: nie gegen die echte Installation entwickeln oder testen; keine Geheimnisse, keine persönlichen Daten, keine echten Entitätsnamen im Repo (auch nicht in Tests); kein Pull Request ohne Auftrag; auf Zweigen arbeiten, CI grün, dann Fast-Forward nach `main`.
- Hausspezifisches Regelwerk liegt **nicht** hier, sondern im privaten Repo `Kingsteam/haus-privat` (`homebrain/`). Konzept und Entscheidungen: Haus-Repo `projekte/lernendes-haus/`.
- „Weiß nicht“ zählt nie als „Nein“ (Grundregel, Tests dafür nicht abschwächen).
- Grenzen des Regelwerks nur in `const.py`. Keine hausspezifische Logik und keine festen Gewichte im Code: neue Gewichte als Feld im Regelwerk (Vorgabe in `const.py`), Schema in `schema.py` mitziehen (Test `test_schema_kennt_alle_felder`).

## Aufbau
| Datei | Inhalt |
|---|---|
| `const.py` | Kennungen, Grenzen |
| `regelwerk.py` | Datenklassen Frage, Hinweis, Bedingung, Regelwerk, `validate()` |
| `engine.py` | Rechnung ohne HA: Punkte → Wahrscheinlichkeit, Hysterese, Mindestdauer, Sicherheit, Grund |
| `rechner.py` | `Netz`: das ganze Netz rechnen, ohne HA (liest Zustände über eine Funktion); Anker, Gewohnheiten, Bilanz, Gesundheit |
| `core.py` | `HomeBrainKern(Netz)`: Quellen abonnieren, neu rechnen, Zeitgeber |
| `zustand.py` | Zustandsknoten als Filter über die Zeit (Wege, Tore, Ursachen, Loslassen, Verblassen), rein |
| `nachrechner.py` | Regelwerk über aufgezeichnete Meldungen rechnen, Kennzahlen, Vergleich, Gewohnheiten lernen, rein |
| `binary_sensor.py` | eine Entität je Frage |
| `sicherung.py` | Stand aller Knoten sichern und zurückholen, je Knoten geprüft (`bauart`), rein |
| `netz.py` | Merkmale mit Gedächtnis (Nachwirkung, k von n, Zähler, Folge, Uhrzeit), rein |
| `ort.py` | Ortsfragen ohne HA: Punkte je Raum, Gedächtnis, Ausschluss, Hysterese |
| `sensor.py` | Ortsfrage- und Zustandsknoten-Sensoren, Diagnose (Rechenzeit, Version) |
| `entity.py` | Geräte je Bereich |
| `services.py` | Dienst `homebrain.frage` |
| `anonym.py` | Umschlüsseln für die KI: technische Schlüssel statt Namen und Kennungen, rein |
| `bewertung.py` | Messpunkte bewerten: Kanten an Prüfpunkten, Weglass-Probe, Kandidaten, rein |
| `ki.py` | KI-Dialog: Anfrage bauen, Antwort lesen, Entwurf bilden, rein |
| `websocket_ki.py` | `homebrain/netz`, `bewertung`, `ki/anfrage`, `ki/senden`, `ki/antwort`, `ki/dienste`, `ki/dienst_speichern`, `ki/dienst_waehlen`, `auffaellig`, `einstellungen` |
| `ki_dienst.py` | eigene KI-Dienste: prüfen, speichern, Aufruf bauen, Ergebnis lesen (rohes HTTP, kein Zusatzpaket; Token nie an die Oberfläche) |
| `wache.py` | Auffälligkeiten als Episoden, Regeln fürs Nachfragen, rein |
| `melder.py` | Takt jede Minute, Mitteilung, Nachfrage über notify, Antwort-Knöpfe |
| `panel.py`, `frontend/` | Panel anmelden; die Oberfläche als eine JavaScript-Datei |
| `aenderungen.py` | Einzel-Änderungen und Rücknahme (rein, ohne HA) |
| `schema.py` | Regelwerk-Format als JSON Schema |
| `woerter.py` | Bezeichnung einer Quelle für die KI: Wortliste, eigene erlaubte Wörter, rein |
| `katalog.py` | Sensorkatalog, Anonymisieren und Wiedereinsetzen (rein) |
| `websocket.py` | `homebrain/regelwerk/*`, `aendern`, `hinzufuegen`, `entfernen`, `verlauf`, `zuruecknehmen`, `warum`, `inventar`, `schema`, `katalog`, `gesundheit`, `pruefpunkte`, `melden`, `nachrechnen` |

## Befehle
```bash
uv venv --python 3.13 ../venv-hb && . ../venv-hb/bin/activate
uv pip install -r requirements_test.txt ruff
ruff check . && ruff format --check . && python -m pytest -q
```

## Stolperfallen
- Neues Gedächtnis in einem Knoten (neues Feld, das über die Zeit etwas merkt) immer auch in `sicherung.py` sichern und laden, sonst geht es beim Neustart verloren.
- Das Repo ist seit 28.11.2026 öffentlich (nötig für den Marketplace): nie Hausdaten, echte Entitätsnamen oder Geheimnisse hineinschreiben. `validate.yml` prüft hassfest und HACS (ohne die Katalog-Prüfungen brands, description, topics, license; eine Lizenz wählt Christian).
- Feste Entitätskennungen `binary_sensor.homebrain_<frage>`, `sensor.homebrain_<ortsfrage>`, `sensor.homebrain_rechenzeit`, `sensor.homebrain_regelwerk_version`; nicht ändern, Automationen hängen daran.
- Neue Logik gehört in `rechner.py` oder ein reines Modul, nie nach `core.py`: Sonst rechnet der Nachrechner anders als der Betrieb.
- Eine Frage ohne `punkte_nein` hält ihre Antwort, wenn die Quelle endet (0 Punkte = 50 %, Hysterese). Das ist gewollt, überrascht aber in Tests.
- **KI-Antworten sind oft fehlerhaft oder abgeschnitten** (HA-Voreinstellung: kleines Modell, 3000 Tokens). `ki.baue_entwurf` versucht jeden Baustein einzeln und hält den Entwurf immer lesbar (`from_dict`); Fehler gehen mit dem Entwurf in die nächste Runde. Nie wieder „alles verwerfen“: Dann wiederholt die KI denselben Fehler.
- **Nichts geht unverschlüsselt an eine KI.** Jeder neue Weg nach außen läuft durch `anonym.Schluessel`; neue Feldnamen dort in `FELDNAMEN` eintragen, sonst werden sie zu Schlüsseln (sicher, aber unlesbar). Test `test_ki.py` prüft mit erfundenen Namen, dass keiner hinausgeht.
- Panel ohne Build: nach Änderungen an `homebrain-panel.js` reicht Neuladen im Browser nicht immer; die Prüfsumme in der URL ändert sich erst nach einem Neustart von Home Assistant.
- Test-Instanz: `python devtools/testinstanz/start.py --neu` (Port 8129, Ordner außerhalb des Repos), beenden mit `pkill -f "homeassistant -c"`.
- Speichern des Regelwerks lädt den Eintrag neu (`async_schedule_reload`).
- `pytest-homeassistant-custom-component` bestimmt die getestete HA-Version (0.13.316 → HA 2026.2.3).
