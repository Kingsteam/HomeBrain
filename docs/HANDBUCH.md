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

## Warum?
Attribut `grund` (die drei stärksten Hinweise), ausführlich über den Dienst `homebrain.frage` oder `homebrain/warum`.

## Diagnose
Gerät „HomeBrain Diagnose“: längste Rechenzeit der letzten 5 Minuten, Version des Regelwerks (beide nur alle 5 Minuten aktualisiert).

Feste Kennungen: je Frage `binary_sensor.homebrain_<kennung der frage>`, dazu `sensor.homebrain_rechenzeit` und `sensor.homebrain_regelwerk_version`.

*Bildschirmfotos folgen mit der Oberfläche. Stand 0.1.1: nur mit simulierten Geräten getestet.*
