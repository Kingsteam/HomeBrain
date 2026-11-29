# HomeBrain: Aufbau (allgemein, ohne Hausdaten)

## Ziel
Eine Stelle, die alle Hinweise zusammenführt und Fragen über das Haus mit Ja/Nein, Sicherheit und Grund beantwortet. Automationen fragen nur noch diese Antworten, statt selbst zu raten. HomeBrain schaltet nichts.

## Rechnung
- Jede Frage hat einen **Startwert** in Punkten (0 = 50:50).
- Jeder zutreffende **Hinweis** addiert seine Punkte (positiv = spricht für Ja).
- Wahrscheinlichkeit = 1 / (1 + e^(-Punkte)), also -3 → 5 %, 0 → 50 %, +3 → 95 %.
- **Hysterese:** von Nein zu Ja ab `kippen_ja` (Standard 60 %), von Ja zu Nein unter `kippen_nein` (40 %).
- **Mindestdauer:** eine neue Antwort muss so lange anliegen.
- **Weiß nicht:** Eine Quelle `unavailable`/`unknown` zählt nie als Nein. Sind weniger als `mindest_hinweise` Quellen bekannt, gilt `daten_ok: false`, die Antwort ist die `vorgabe_ohne_daten`, die Sicherheit 50 %.
- **Sicherheit** = Wahrscheinlichkeit der gegebenen Antwort, mindestens 50 %.

## Regelwerk (Daten, gespeichert in `.storage/homebrain.regelwerk`)
- `fragen[]`: `id`, `name`, `beschreibung`, `bereich` (area_id oder leer = Haus), `startwert`, `kippen_ja`, `kippen_nein`, `mindestdauer_s`, `vorgabe_ohne_daten`, `mindest_hinweise`, `aktiv`.
- `hinweise[]`: `id`, `frage`, `name`, `quelle` (entity_id), `bedingung` (`art`: `zustand_ist` | `zustand_nicht` | `zahl_ueber` | `zahl_unter`, `wert`, `seit_mindestens_s`), `punkte`, `aktiv`, `lernbar`, `herkunft`.
- `raeume[]` (ab 0.2): `id` (area_id), `name`, `belegt` (entity_id, „on“ = belegt; optionales Attribut `personen`), `nachbarn[]`.
- `ortsfragen[]`: `id`, `name`, `art` (`person` | `tier`), `beschreibung`, `weg[]` und `ausschluss_ausser[]` (je `name`, `quelle`, `bedingung`), `ausschluss[]` (frühere Ortsfragen), `halbwertszeit_s` (60–86400, Standard 1800), `mindestdauer_s`, `aktiv`.
- `raumwechsel[]` (ab 0.2.1): Ereignis-Entitäten mit den Attributen `von_id`, `nach_id` (Raum-Kennungen).
- `orthinweise[]`: `id`, `ortsfrage`, `raum`, `name`, `quelle`, `bedingung`, `punkte`, `aktiv`, `herkunft`, `auch[]` (ab 0.2.2: Zusatzbedingungen, alle müssen zutreffen).
- `version` steigt bei jedem Speichern; `geaendert_von`, `grund`.
- Geprüft wird beim Speichern (Kennungen, Bezüge, Grenzen in `const.py`).

## Schnittstellen
- Entität je Frage: `binary_sensor.homebrain_<frage>`, Attribute `sicherheit`, `wahrscheinlichkeit`, `grund`, `daten_ok`, `seit`, `hinweise` (nicht im Recorder).
- Entität je Ortsfrage: `sensor.homebrain_<ortsfrage>` (Raum, `weg`, `unbekannt`), Attribute `raum_name`, `sicherheit`, `grund`, `seit`, `zuletzt_gesehen`, `kandidaten`, `rueckmeldungen`, `treffer`.
- Dienst `homebrain.frage` (Antwort zurück), `homebrain.ort_melden` (Rückmeldung).
- WebSocket: `homebrain/regelwerk/get`, `…/pruefen`, `…/setzen` (nur Admin, lädt neu), `homebrain/warum`, `homebrain/inventar`, `homebrain/rueckmeldungen`, `homebrain/aendern|hinzufuegen|entfernen|verlauf|zuruecknehmen` (ab 0.3; Schreiben nur Admin).

## Geplant
Freie Formeln (Templates) als Baustein, weitere Bausteine (Vergleich zweier Werte, Änderung im Zeitraum, k von n, Zeit relativ), Zwischenzustände, Kontext mit Lebensdauer, Quellen aus Raumzonen (`raumzonen/1`, `hinweis/1`), Vorschläge (`vorschlag/1`, `rueckmeldung/1`), Labels und Inventar mit Nutzern, Oberfläche.
