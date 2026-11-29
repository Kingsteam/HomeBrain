# HomeBrain: Handbuch

## Einrichten
Einstellungen → Geräte & Dienste → Integration hinzufügen → HomeBrain → Senden. Es gibt nur eine Instanz und keine Fragen beim Einrichten.

## Regelwerk laden
Am Anfang wird das Regelwerk als Datei gepflegt und über den WebSocket-Befehl `homebrain/regelwerk/setzen` gespeichert (nur Admin). Vorher kann `homebrain/regelwerk/pruefen` Fehler und unbekannte Quellen melden. Nach dem Speichern lädt HomeBrain neu; jede Frage erscheint als Ja/Nein-Sensor beim Gerät „HomeBrain <Bereich>“.

## In Automationen nutzen
```yaml
- condition: state
  entity_id: binary_sensor.homebrain_mensch_im_wohnzimmer
  state: "on"
- condition: numeric_state      # optional: nur wenn ganz sicher
  entity_id: binary_sensor.homebrain_mensch_im_wohnzimmer
  attribute: sicherheit
  above: 80
```

## Regelwerk ändern, Verlauf, Rücknahme (ab 0.3)
Kleine Änderungen braucht kein ganzes neues Regelwerk und keinen Neustart. Admins schicken einen Befehl, HomeBrain prüft ihn, speichert und rechnet in wenigen Sekunden neu:
- `homebrain/aendern` mit `art` (`frage`, `hinweis`, `raum`, `ortsfrage`, `orthinweis`), `eintrag_id`, `felder` (z. B. `{"punkte": 3}` oder `{"aktiv": false}`), `grund`
- `homebrain/hinzufuegen` mit `art`, `eintrag`, `grund`
- `homebrain/entfernen` mit `art`, `eintrag_id`, `grund` (abgelehnt, solange andere Einträge darauf zeigen; meist ist `aktiv: false` besser)
- `homebrain/verlauf`: alle Änderungen, neueste zuerst, mit vorher/nachher
- `homebrain/zuruecknehmen` mit `nr`: macht eine Zeile rückgängig

Die Versionsnummer des Regelwerks zählt nur mit; sie ist keine neue Version von HomeBrain.

## Ortsfragen: In welchem Raum ist …? (ab 0.2)
Neben Ja/Nein-Fragen kennt das Regelwerk **Ortsfragen**, z. B. „In welchem Raum ist Person A?“ oder „… das Tier?“. Je Ortsfrage gibt es einen Sensor `sensor.homebrain_<kennung>` mit dem Zustand **Raum-Kennung** (Bereich von Home Assistant), `weg` oder `unbekannt`. Attribute: `raum_name`, `sicherheit` (in 5-%-Schritten), `grund`, `seit`, `zuletzt_gesehen`, `kandidaten` (die drei wahrscheinlichsten Räume), `rueckmeldungen`, `treffer`.

So rechnet HomeBrain:
- Jeder Raum hat eine **Belegt-Quelle** (z. B. ein Präsenzsensor). Belegt gibt Punkte, frei nur wenig Minuspunkte (Schlafende sieht ein Radar oft nicht).
- **Hinweise je Raum** (z. B. Kamera sieht Person/Tier) geben Punkte. Mit Zusatzbedingungen (`auch`) zählt ein Hinweis nur in bestimmten Lagen, z. B. „Raum belegt, während Person A im Bett liegt“.
- **Gedächtnis:** Wer zuletzt in einem Raum gesehen wurde, bleibt dort, bis ein anderer Raum deutlich mehr spricht. Das verblasst mit der Halbwertszeit der Ortsfrage. Nach einem Neustart gilt der zuletzt angezeigte Raum.
- **Ausschluss:** Ist ein anderes Wesen (frühere Ortsfrage) sicher in einem Raum und meldet dessen Belegt-Quelle im Attribut `personen` höchstens 1, gibt der Raum hier Minuspunkte. Eine „außer“-Bedingung (z. B. Besuch da) hebt das auf.
- **Raumwechsel:** Meldet eine Quelle „von A nach B“ (Ereignis mit `von_id`, `nach_id`), zieht das Gedächtnis von A nach B mit.
- **Weg:** Trifft eine Weg-Bedingung zu (z. B. Telefon nicht daheim), ist die Antwort `weg`.
- Ist kein Raum deutlich vorne, sagt HomeBrain `unbekannt`, nie einfach irgendeinen Raum.

```yaml
- condition: state
  entity_id: sensor.homebrain_person_a_raum
  state: wohnzimmer
```

### Rückmeldung: „Ich bin im Studio“
Dienst `homebrain.ort_melden` mit `ortsfrage` und `raum` (oder `weg`). HomeBrain merkt sich die Bestätigung als starken Hinweis und schreibt sie mit seiner Vermutung zu diesem Zeitpunkt mit (bis 500 Einträge, `homebrain/rueckmeldungen`). Daraus entstehen später Vorschläge für bessere Punkte; geändert wird das Regelwerk nur von Hand.

## Warum?
Attribut `grund` (die drei stärksten Hinweise), ausführlich über den Dienst `homebrain.frage` oder `homebrain/warum`.

## Diagnose
Gerät „HomeBrain Diagnose“: längste Rechenzeit der letzten 5 Minuten, Version des Regelwerks (beide nur alle 5 Minuten aktualisiert).

Feste Kennungen: je Frage `binary_sensor.homebrain_<kennung der frage>`, je Ortsfrage `sensor.homebrain_<kennung>`, dazu `sensor.homebrain_rechenzeit` und `sensor.homebrain_regelwerk_version`.

*Bildschirmfotos folgen mit der Oberfläche. Stand 0.3.0: nur mit simulierten Geräten getestet.*
