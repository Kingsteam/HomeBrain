# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/de/1.1.0/).

## [0.5.0] - 2026-12-02
### Neu: Schlussnetz (Stufe 1)
- **Merkmale** (`merkmale[]`): benannte Zwischensignale. Arten `bedingung` (mit `nachwirkung_s`: „Tür war in den letzten 2 Minuten offen“), `mindestens` (`anzahl` von `teile[]` innerhalb von `innerhalb_s`: Kombination), `zaehler` (Bedingung `anzahl` Mal wahr innerhalb von `innerhalb_s`).
- **Verweise statt Entitäten:** Jede Quelle darf `merkmal.<id>` oder `schluss.<frage|ortsfrage>` sein. So baut ein Schluss auf dem nächsten auf. Bei Ortsfragen nennt die Bedingung den Raum (`zustand_ist raum_b` oder `weg`).
- **Gewichtete Kanten:** `punkte` gilt, wenn die Quelle zutrifft, neu `punkte_nein`, wenn nicht. Bei einem Schluss zählt das Gewicht anteilig nach dessen Deutlichkeit (100 % → volles Gewicht, 50 % → nichts, 0 % → `punkte_nein`).
- **Weitergegeben wird Beweis, nicht Grundannahme:** Eine Frage gibt über `schluss.<id>` nur weiter, was ihre Hinweise beitragen (ohne `startwert`); sonst zählte die Grundannahme im nächsten Knoten doppelt. Schwellen mit `zahl_ueber`/`zahl_unter` vergleichen die angezeigte Wahrscheinlichkeit. Die stabile Antwort mit Hysterese liefert die Entität `binary_sensor.homebrain_<id>` als Quelle.
- **Warnungen beim Prüfen** (`homebrain/regelwerk/pruefen` → `warnungen`): zwei Kanten in denselben Knoten, die (auch über Umwege) auf derselben Entität beruhen, zählen doppelt; Abhilfe ist eine gemeinsame `gruppe`.
- Kreise werden auch über die eigenen Entitäten (`binary_sensor.homebrain_…`, `sensor.homebrain_…`) erkannt.
- **Gruppen** (`gruppe` an Hinweisen und Ort-Hinweisen): Hinweise, die dasselbe messen, zählen zusammen nur so viel wie der stärkste.
- Das Regelwerk wird als Netz geprüft: unbekannte Verweise und Kreise werden abgelehnt. Gerechnet wird in fester Reihenfolge (jeder Knoten nach seinen Quellen), bei jeder Änderung einer Quelle das ganze Netz.
- `homebrain.frage` und `homebrain/warum` beantworten auch Merkmale. Schema `homebrain-regelwerk/3`; Änderungsart `merkmal`.
### Hinweis
- Merkmale mit Gedächtnis (Nachwirkung, Zeitfenster, Zähler) fangen nach einem Neustart leer an. Ein Zähler zählt nur Wechsel von nein auf ja (nicht von „weiß nicht“).

## [0.4.0] - 2026-12-02
### Geändert
- **Keine Gewichte mehr fest im Code.** Die Grundgewichte der Ortsfragen (belegt, frei, Gedächtnis, Rückmeldung, Raumwechsel, Nachbar, Ausschluss und ab welcher Sicherheit, Schwelle für „unbekannt“, Wechselabstand) stehen im Regelwerk je Ortsfrage unter `gewichte`. Fehlt ein Wert, gilt die bisherige Vorgabe; bestehende Regelwerke rechnen unverändert.
- **„Weg“ gewogen statt Veto.** Ein Eintrag in `weg[]` mit `punkte` gibt Punkte für „weg“ (negativ = spricht für daheim) und tritt gegen die Räume an (`gewichte.weg_grundwert` als Grundannahme). Ohne `punkte` bleibt er hart wie bisher (z. B. ein Schalter „Spaziergang“).
- Räume: `belegt_wert` (Standard `on`) und `personen_attribut` (Standard `personen`) sind einstellbar.
### Neu
- Bedingungen können ein **Attribut** prüfen (`bedingung.attribut`), z. B. „Attribut personen über 1,5“.
- `homebrain/schema`: Format des Regelwerks als JSON Schema (für KI-Vorschläge und Editoren).
- `homebrain/katalog`: Sensorkatalog aller lesbaren Quellen mit Bereich, Geräteklasse, Einheit, Zuständen; mit `anonym: true` Platzhalter statt Kennungen und Namen (Zuordnung bleibt in Home Assistant).

## [0.3.0] - 2026-11-29
### Neu
- **Einzelne Änderungen am Regelwerk** (nur Admin): `homebrain/aendern` (Felder eines Eintrags, z. B. Punkte oder `aktiv`), `homebrain/hinzufuegen`, `homebrain/entfernen`. Arten: `frage`, `hinweis`, `raum`, `ortsfrage`, `orthinweis`. Jede Änderung wird vor dem Speichern geprüft.
- **Verlauf** (`homebrain/verlauf`, für alle lesbar): jede Änderung mit Nummer, Zeit, Wer, Grund, Version, vorher und nachher (bis 100 Einträge). Auch `homebrain/regelwerk/setzen` steht darin.
- **Rücknahme** (`homebrain/zuruecknehmen`, nur Admin): macht eine Zeile des Verlaufs rückgängig, auch ein ganzes Ersetzen. Die Rücknahme ist selbst wieder eine Zeile.

## [0.2.2] - 2026-11-29
### Neu
- Ort-Hinweise mit Zusatzbedingungen (`auch[]`): Der Hinweis zählt nur, wenn alle zutreffen, z. B. „Raum belegt, während Person A im Bett liegt“ → spricht für das Tier.

## [0.2.1] - 2026-11-28
### Neu
- Raumwechsel als Quelle (`raumwechsel[]` im Regelwerk: Ereignis-Entitäten mit `von_id`/`nach_id`): Wer zuletzt im Raum „von“ war, wird im Raum „nach“ vermutet, auch wenn der neue Raum noch nichts meldet.

## [0.2.0] - 2026-11-28
### Neu
- **Ortsfragen** („In welchem Raum ist …?“): Räume mit Belegt-Quelle und Nachbarn, Hinweise je Raum, Gedächtnis mit Halbwertszeit, Ausschluss (ein anderes Wesen ist allein im Raum), Weg-Bedingungen. Je Ortsfrage ein Sensor `sensor.homebrain_<kennung>` (Raum, `weg` oder `unbekannt`), der nach einem Neustart den letzten Raum wiederherstellt.
- Dienst `homebrain.ort_melden`: Rückmeldung „ist gerade in diesem Raum“, wird als starker Hinweis genutzt und mitgeschrieben (`homebrain/rueckmeldungen`), mit Trefferzählung je Ortsfrage.
- `homebrain/regelwerk/pruefen` meldet jetzt alle unbekannten Quellen, auch die der Ortsfragen.

## [0.1.1] - 2026-11-28
### Geändert
- Jede Frage hat die feste Kennung `binary_sensor.homebrain_<frage>` (vorher aus Bereich und Name gebildet), die Diagnose `sensor.homebrain_rechenzeit` und `sensor.homebrain_regelwerk_version`, damit sie sich nicht mit vorhandenen Entitäten verwechseln lässt.
- Diagnose-Sensoren werden nur noch alle 5 Minuten aktualisiert; die Rechenzeit zeigt die längste Rechnung in dieser Zeit. Weniger Einträge in der Datenbank.

## [0.1.0] - 2026-11-27
### Neu
- Kern: Regelwerk als Daten (Fragen, Hinweis-Regeln mit festen Bausteinen „Zustand ist/nicht“, „Zahl über/unter“, „seit mindestens“), Prüfung beim Laden und Speichern.
- Rechenkern: Punkte addieren, Wahrscheinlichkeit, Ja/Nein mit Hysterese, Mindestdauer und Vorgabe bei fehlenden Daten.
- Je Frage ein Binärsensor mit `sicherheit`, `wahrscheinlichkeit`, `grund`, `daten_ok`, `seit` (Hinweisliste nicht im Recorder); ein Gerät je Bereich.
- Dienst `homebrain.frage` mit Antwort; WebSocket `homebrain/regelwerk/get|pruefen|setzen`, `homebrain/warum`, `homebrain/inventar`.
- Diagnose: Rechenzeit, Version des Regelwerks.
