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

## Grundsatz (ab 0.4)
Der Code kennt nur allgemeine Bausteine (Punkte addieren, Softmax, Gedächtnis, Hysterese). **Alles Hausspezifische und jedes Gewicht steht im Regelwerk**; `const.py` enthält nur Vorgaben, Grenzen und technische Takte. So kann ein Regelwerk von Hand, über eine Oberfläche oder als KI-Vorschlag (Format: `homebrain/schema`, Quellen: `homebrain/katalog`) entstehen, ohne den Code zu ändern.

## Schlussnetz (ab 0.5)
Merkmale, Fragen und Ortsfragen sind **Knoten**; jede Quelle ist eine **gewichtete Kante** von einer Entität oder einem anderen Knoten (`merkmal.<id>`, `schluss.<id>`).
- Kantenbeitrag: `deutlichkeit × punkte` (Quelle trifft zu) bzw. `deutlichkeit × punkte_nein` (trifft nicht zu), `deutlichkeit = |2p − 1|`. Entitäten und Merkmale haben p = 0 oder 1, Schlüsse ihre Wahrscheinlichkeit. „Weiß nicht“ zählt nie.
- Fragen geben über `schluss.` ihre **Evidenz** weiter: p = σ(punkte − startwert), nicht die angezeigte Wahrscheinlichkeit (sonst zählt die Grundannahme doppelt). Ausnahme: `zahl_ueber`/`zahl_unter` vergleichen die angezeigte Wahrscheinlichkeit. Ortsfragen geben ihren Anteil je Raum weiter.
- Ketten dämpfen: Ein Knoten gibt höchstens sein Kantengewicht weiter, nie mehr.
- Gruppen: je Gruppe nur der betragsmäßig stärkste Beitrag. `warnungen()` meldet Kanten in denselben Knoten, die auf derselben Entität beruhen.
- Merkmale: `bedingung` (+`nachwirkung_s`), `mindestens` (k von n in `innerhalb_s`), `zaehler` (n-mal in `innerhalb_s`). Gedächtnis nur im Speicher.
- Reihenfolge: topologisch, bei Gleichstand Merkmale, Fragen, Ortsfragen in Listenreihenfolge; Kreise lehnt `validate()` ab.
- Geplant: Muster (Abläufe mit Schritten und Zeitfenstern, 0.6), Zustände mit erlaubten Wegen und verborgenen Ursachen (0.7), Lernen der Gewichte und Wege (0.8).

## Muster, Zustände, Messen (ab 0.6)
- **Muster** sind Merkmale der Art `folge`: Schritte in Reihenfolge, mit Zeitgrenze und Abbruch-Bedingungen. **Tageszeit** ist die Art `uhrzeit`.
- **Zustandsknoten** haben mehrere Werte, genau einer gilt. Zwischen den Rechnungen vergeht Zeit: Der Wert bleibt im Schnitt `verweildauer_s` und wechselt nur auf erlaubten Wegen; Tore öffnen oder sperren Wege. Dann zählen die Beobachtungen: Jede sagt, wie wahrscheinlich sie zutrifft, wenn ihr Wert gilt (`trifft`), und wie wahrscheinlich sonst (`sonst`). Eine **verborgene Ursache** erklärt Widersprüche: Meldet der Sender „fern“, obwohl kein Weg nach draußen offen war, sinkt nicht „das Tier ist da“, sondern „der Sender ist am Tier“.
- Eine anhaltende Beobachtung ist kein neuer Beweis in jeder Sekunde: voll bei Änderung, sonst einmal je Takt.
- **Sichere Momente** (Anker und Rückmeldungen) sind die Wahrheit, an der alles gemessen wird. Jeder schreibt einen Prüfpunkt mit Vermutung, Wahrheit und Kanten-Werten.
- **Nachrechner:** Derselbe Rechenkern läuft über die aufgezeichnete Vergangenheit. Eine Änderung gilt als besser, wenn sie an den Prüfpunkten öfter trifft und nicht mehr flattert. Ohne Prüfpunkte gibt es kein Urteil.
- **Gewohnheiten** sind Kanten wie alle anderen (24 Werte je Stunde), sichtbar und änderbar; der Nachrechner schlägt sie aus dem Verlauf vor, übernimmt aber nichts selbst.

## Ortsfragen: Rechnung
- Harte Weg-Bedingung trifft zu → „weg“. Sonst Punkte je Raum: belegt/frei, Hinweise, Gedächtnis, Nachbar, Ausschluss.
- Gewogene Weg-Hinweise: „weg“ tritt wie ein Raum an (`weg_grundwert` + Punkte).
- „unbekannt“ mit 0 Punkten; Softmax; unter `min_wahrscheinlichkeit` → unbekannt; Wechsel nur mit `wechsel_abstand` Vorsprung und nach `mindestdauer_s`.

## Regelwerk (Daten, gespeichert in `.storage/homebrain.regelwerk`)
- `fragen[]`: `id`, `name`, `beschreibung`, `bereich` (area_id oder leer = Haus), `startwert`, `kippen_ja`, `kippen_nein`, `mindestdauer_s`, `vorgabe_ohne_daten`, `mindest_hinweise`, `aktiv`.
- `hinweise[]`: `id`, `frage`, `name`, `quelle` (entity_id), `bedingung` (`art`: `zustand_ist` | `zustand_nicht` | `zahl_ueber` | `zahl_unter`, `wert`, `seit_mindestens_s`, ab 0.4 `attribut`), `punkte`, `aktiv`, `lernbar`, `herkunft`.
- `raeume[]` (ab 0.2): `id` (area_id), `name`, `belegt` (entity_id), `belegt_wert` (ab 0.4, Standard `on`), `personen_attribut` (ab 0.4, Standard `personen`), `nachbarn[]`.
- `ortsfragen[]`: `id`, `name`, `art` (`person` | `tier`), `beschreibung`, `weg[]` und `ausschluss_ausser[]` (je `name`, `quelle`, `bedingung`; bei `weg` optional `punkte`: ohne = hart, mit = gewogen), `ausschluss[]` (frühere Ortsfragen), `halbwertszeit_s` (60–86400, Standard 1800), `mindestdauer_s`, `aktiv`, `gewichte` (ab 0.4: alle Grundgewichte, Vorgaben und Grenzen in `const.py`).
- `raumwechsel[]` (ab 0.2.1): Ereignis-Entitäten mit den Attributen `von_id`, `nach_id` (Raum-Kennungen).
- `orthinweise[]`: `id`, `ortsfrage`, `raum`, `name`, `quelle`, `bedingung`, `punkte`, `aktiv`, `herkunft`, `auch[]` (ab 0.2.2: Zusatzbedingungen, alle müssen zutreffen).
- `merkmale[]` (ab 0.5): `id`, `name`, `art` (`bedingung` | `mindestens` | `zaehler`), `quelle`, `bedingung`, `teile[]`, `anzahl`, `innerhalb_s`, `nachwirkung_s`, `aktiv`, `herkunft`. Hinweise und Ort-Hinweise ab 0.5 zusätzlich `gruppe`, Hinweise `punkte_nein`; `bedingung` ist ohne Angabe „ist on“.
- `version` steigt bei jedem Speichern; `geaendert_von`, `grund`.
- Geprüft wird beim Speichern (Kennungen, Bezüge, Grenzen in `const.py`).

## Schnittstellen
- Entität je Frage: `binary_sensor.homebrain_<frage>`, Attribute `sicherheit`, `wahrscheinlichkeit`, `grund`, `daten_ok`, `seit`, `hinweise` (nicht im Recorder).
- Entität je Ortsfrage: `sensor.homebrain_<ortsfrage>` (Raum, `weg`, `unbekannt`), Attribute `raum_name`, `sicherheit`, `grund`, `seit`, `zuletzt_gesehen`, `kandidaten`, `rueckmeldungen`, `treffer`.
- Dienst `homebrain.frage` (Antwort zurück), `homebrain.ort_melden` (Rückmeldung).
- WebSocket: `homebrain/regelwerk/get`, `…/pruefen`, `…/setzen` (nur Admin, lädt neu), `homebrain/warum`, `homebrain/inventar`, `homebrain/rueckmeldungen`, `homebrain/aendern|hinzufuegen|entfernen|verlauf|zuruecknehmen` (ab 0.3; Schreiben nur Admin), `homebrain/schema` und `homebrain/katalog` (ab 0.4, Katalog optional anonym).

## Geplant
Freie Formeln (Templates) als Baustein, weitere Bausteine (Vergleich zweier Werte, Änderung im Zeitraum, k von n, Zeit relativ), Zwischenzustände, Kontext mit Lebensdauer, Quellen aus Raumzonen (`raumzonen/1`, `hinweis/1`), Vorschläge (`vorschlag/1`, `rueckmeldung/1`), Labels und Inventar mit Nutzern, Oberfläche.
