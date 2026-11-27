# HomeBrain: Handbuch

## Einrichten
Einstellungen → Geräte & Dienste → Integration hinzufügen → HomeBrain → Senden. Es gibt nur eine Instanz und keine Fragen beim Einrichten.

## Regelwerk laden
Am Anfang wird das Regelwerk als Datei gepflegt und über den WebSocket-Befehl `homebrain/regelwerk/setzen` gespeichert (nur Admin). Vorher kann `homebrain/regelwerk/pruefen` Fehler und unbekannte Quellen melden. Nach dem Speichern lädt HomeBrain neu; jede Frage erscheint als Ja/Nein-Sensor beim Gerät „HomeBrain <Bereich>“.

## In Automationen nutzen
```yaml
- condition: state
  entity_id: binary_sensor.homebrain_wohnzimmer_mensch_im_wohnzimmer
  state: "on"
- condition: numeric_state      # optional: nur wenn ganz sicher
  entity_id: binary_sensor.homebrain_wohnzimmer_mensch_im_wohnzimmer
  attribute: sicherheit
  above: 80
```

## Warum?
Attribut `grund` (die drei stärksten Hinweise), ausführlich über den Dienst `homebrain.frage` oder `homebrain/warum`.

## Diagnose
Gerät „HomeBrain Diagnose“: Rechenzeit der letzten Rechnung, Version des Regelwerks.

*Bildschirmfotos folgen mit der Oberfläche. Stand 0.1.0: nur mit simulierten Geräten getestet.*
