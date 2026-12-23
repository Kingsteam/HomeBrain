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
- **Gedächtnis:** Wer zuletzt in einem Raum gesehen wurde, bleibt dort, bis ein anderer Raum deutlich mehr spricht. Das verblasst mit der Halbwertszeit der Ortsfrage. Nach einem Neustart macht es dort weiter, wo es war.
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

## Das Netz ansehen und verknüpfen (ab 0.9, neu gezeichnet in 0.11)
Der Reiter „Netz“ zeigt das Regelwerk als Grafik. Seit 0.11 legt Graphviz das Bild: Die Linien laufen als weiche Kurven um die Kästen herum.
- **Kästen** sind Knoten. Die Farbe sagt die Art: blau Frage (Ja/Nein), türkis Ort, violett Gedächtnis (Zustandsknoten, dicker Rand), braun Merkmal (eckig). Kräftig gefüllt heißt „gerade Ja“ bzw. „sicher“, gestrichelter Rand „weiß nicht“. Im Kasten steht die Antwort von jetzt.
- **Leserichtung:** von links (Sensoren) nach rechts (was daraus folgt). „Von oben nach unten“ dreht das Bild.
- **Linien:** grün stützt, orange spricht dagegen. Je dicker, desto mehr Gewicht. Kräftig, wenn die Linie gerade Punkte gibt; blass, wenn sie gerade nichts gibt oder ruht. Gestrichelt: Voraussetzung („nur wenn“) oder Tor, gepunktet: lässt los. Das Schild nennt das Gewicht („+3 / −2“: trifft zu / trifft nicht zu).
- **Sensoren** stehen gebündelt vor ihrem Knoten („4 Sensoren ●●■◆“). Anklicken zeigt sie einzeln, „Sensoren einzeln“ zeigt alle. Die Form sagt die Art: ● Bewegung/Anwesenheit, ■ Platz oder Bett belegt, ◆ Tür/Fenster/Schloss, ▼ Person/Tracker, ▲ Messwert, ★ Schalter/Helfer, ◎ sonstige. Die Füllung sagt, was er gerade gibt: grün dafür, orange dagegen, leer nichts, gelb weiß nicht.
- **Zoomen:** Mausrad oder zwei Finger, Ziehen verschiebt, „Alles zeigen“ holt das ganze Netz zurück. Je näher, desto mehr Beschriftung: Im Überblick fehlen die Schilder, in der Mitte stehen nur die Schilder der Linien, die gerade wirken, nah alle.
- **Der Fokus folgt dir:** Ein Kasten anklicken fährt das Bild auf ihn und seine direkten Nachbarn, so groß, dass die Schrift lesbar bleibt, im freien Teil neben dem Einstellungsblatt (am Handy darüber). Liegt das Ziel weit weg, zoomt das Bild kurz heraus und dann hinein. Auf den leeren Grund tippen oder „Schließen“ hebt die Auswahl auf und zeigt wieder das ganze Netz. Ändert sich die Fläche (Fenster, Drehen), passt sich der Ausschnitt an. **Zweimal tippen** auf einen Kasten zoomt noch näher.
- **Von Knoten zu Knoten gehen:** Im Einstellungsblatt stehen oben die **Eingänge** (←, woraus er schließt) und **Ausgänge** (→, wer ihn nutzt), das stärkste Gewicht zuerst. Ein Tipp auf einen Eintrag fährt zum Nachbarn und wählt ihn; bei einem Sensor öffnet sich dafür sein Bündel. Dasselbe geht im Bild: Eine Linie am gewählten Kasten anklicken führt zum Kasten am anderen Ende (ohne Auswahl öffnet eine Linie ihr Gewicht). **„← Zurück zu …“** geht den Weg zurück.
- **Suche:** Name oder Kennung eingeben, Eingabetaste fährt zu den Treffern (genau ein Treffer wird gleich gewählt). „Nur Umfeld“ zeigt nur, worauf der gewählte Knoten aufbaut und was ihn nutzt.
- **Namen:** Sensoren stehen mit ihrem Namen aus Home Assistant da. Die technische Kennung zeigt der Tooltip.

So verknüpfst du von Hand:
1. Frage anklicken, rechts unter „Auf einem anderen Knoten aufbauen“ einen Knoten wählen, „Verknüpfen“. Es entsteht eine Kante mit +2; das Gewicht stellst du gleich danach ein.
2. Einen Sensor-Punkt (oder ein Schild) anklicken und bei „Voraussetzung: Diese Kante zählt nur, wenn …“ einen Knoten wählen. Beispiel: Der Bettsensor zählt für „schläft“ nur, wenn „daheim“ zutrifft.
3. „Prüfen“ rechnet die letzten 7 Tage mit der Änderung nach, „Übernehmen“ speichert. Jede Änderung lässt sich unter „Verlauf“ zurücknehmen. „Kante entfernen“ fragt einmal nach.

Größere Umbauten (neue Knoten, mehrere Voraussetzungen) gehen über den KI-Dialog oder das Regelwerk als Datei.

## Neustart (ab 0.12)
HomeBrain sichert seinen Stand alle 5 Minuten und beim Beenden von Home Assistant und holt ihn beim Start zurück. Zeiten laufen dabei weiter. Bis alle Sensoren wieder da sind, gelten die Antworten von vorher (höchstens bis 30 Sekunden nach dem Start). Für eigene Automationen: Die Entitäten sind während des Neustarts kurz „nicht verfügbar“; ein Auslöser sollte deshalb `not_from: unavailable` haben.

## Gedächtnis: merken und loslassen (ab 0.10)
Ein **Zustandsknoten** ist ein Gedächtnis. Er merkt sich einen Wert (zum Beispiel „daheim“), bis etwas dagegen spricht. Damit eine Erinnerung nicht ewig gilt, gibt es zwei Wege, sie loszulassen:
- **Auslöser:** Ein Ereignis löscht die Erinnerung, sobald es eintritt. Danach zeigt der Knoten „weiß nicht“, bis wieder etwas für einen Wert spricht. Ein Auslöser kann den Knoten auch auf einen bestimmten Wert setzen. Beispiel: „Der Sender am Hund ist länger als 10 Minuten weit weg“ lässt „Hund daheim“ los.
- **Verblassen:** Ohne Bestätigung verblasst die Erinnerung langsam, zum Beispiel in etwa 12 Stunden.

In der Netz-Ansicht sind Auslöser aus anderen Knoten **orange gepunktete Linien**. Auslöser direkt aus einem Sensor hängen mit gepunkteter Linie am Knoten (bei gebündelten Sensoren erst nach dem Aufklappen). Rechts in den Einstellungen des Knotens steht unter „Loslassen“, was ihn löscht und wie schnell er verblasst. Nach einem Auslöser steht im Kasten „weiß nicht, losgelassen“. Auslöser und Verblassen richtet man über den KI-Dialog oder im Regelwerk ein (Felder `loslassen` und `verfall_s`).

## KI-Dialog: Netz mit einer KI verbessern (ab 0.8.1)
Panel „HomeBrain“, Reiter „KI-Dialog“.
1. Unten schreiben, was HomeBrain wissen oder besser können soll, und „Senden“. Die Knöpfe „… verbessern“ füllen den Anfang für eine bestehende Antwort aus.
2. Die KI fragt nach oder schlägt Änderungen vor. Darunter einfach weiterschreiben: Die KI ändert ihren Vorschlag, bis er passt.
3. **Messgröße dazunehmen:** Wenn ein bestimmter Sensor helfen würde, den Knopf drücken, nach Name oder Entität suchen, antippen. Der Sensor hängt dann an der Nachricht. Am besten dazuschreiben, wofür er gut ist („Wenn die Zone am Sofa belegt ist, sitzt jemand“).
4. „Nachrechnen“ zeigt, was der Vorschlag an den letzten sieben Tagen geändert hätte. „Übernehmen“ speichert ihn. Rücknahme unter „Verlauf“.

**Neue Frage anlegen (ab 0.10):** Oben im Reiter „KI-Dialog“ steht „Neue Frage anlegen“.
1. Art wählen: Ja/Nein-Frage oder Gedächtnis. Ein Gedächtnis braucht mindestens zwei Werte, zum Beispiel „daheim, fort“.
2. Namen und einen Satz eingeben, was die Frage erkennen soll, dann „Anlegen und mit der KI einbauen“.
3. Die KI schlägt vor, woraus die Frage schließt und welche anderen Knoten sie nutzen sollen. Darunter weiterschreiben, bis es passt.
4. „Nachrechnen“ zeigt, wie oft die neue Frage in den letzten sieben Tagen Ja gesagt hätte. „Im Netz ansehen“ zeigt den Vorschlag als Vorschau im Netz; „Zurück zum Gespräch“ führt zurück.
5. Erst „Übernehmen“ bringt die Frage ins Netz. Rücknahme unter „Verlauf“.

**Klartext genügt (ab 0.11.1):** Beschreiben, was HomeBrain erkennen soll, wie man es einem Menschen sagen würde („Es sind Gäste da, wenn mehr Leute im Haus sind als wir zwei“). Die KI baut daraus einen fertigen Vorschlag und nennt ihre Annahmen in der Erklärung, statt nachzufragen. Passt eine Annahme nicht, einfach darunter schreiben.

**Selbst nachbessern (ab 0.11.1):** Hat ein Vorschlag Fehler, schickt HomeBrain ihn von selbst bis zu zweimal mit genau diesen Fehlern an die KI zurück. Unter dem Vorschlag steht dann „HomeBrain hat die KI … nachbessern lassen“. Gezeigt wird der beste Stand.

**Was ändert sich wirklich? (ab 0.11.1):** Unter „Änderungen am Netz“ steht jede Änderung als Satz: woher, unter welcher Bedingung, wohin, wie viele Punkte, mit welcher Voraussetzung. Bei geänderten Einträgen steht dahinter, was vorher galt („Punkte 3 → 1“).

**Kreise (ab 0.11.1):** Ein Knoten darf nicht über Umwege auf sich selbst aufbauen. HomeBrain lässt das gar nicht erst entstehen: In der Netz-Ansicht stehen solche Knoten nicht zur Auswahl, und einen Baustein der KI, der einen Kreis schlösse, lehnt HomeBrain sofort ab („würde einen Kreis bilden: a → b → a“). Der Rest des Vorschlags bleibt.

**„Zum Prüfen“ unter einem Vorschlag:** Kein Fehler, der Vorschlag gilt trotzdem. Meist heißt es, dass zwei Kanten in dieselbe Frage denselben Sensor lesen und ihn damit doppelt zählen. Neue Kanten der KI legt HomeBrain in so einem Fall selbst in eine gemeinsame Gruppe (dann zählt nur die stärkere). Gezeigt wird nur, was der Vorschlag berührt; eine Kante, die auf einer anderen Antwort beruht (etwa „Anwesenheit im Raum“), zählt als eigene Beobachtung und wird nicht gemeldet.

**Wenn etwas nicht klappt (ab 0.9):**
- **„Das ging nicht“ unter einem Vorschlag:** Einzelne Bausteine der KI waren falsch, auch nach dem Nachbessern. Was ging, ist gemerkt. „KI um Korrektur bitten“ schickt der KI ihren Entwurf und genau diese Fehler; sie bessert nur aus, statt von vorn zu beginnen.
- **„Die Antwort der KI war zu lang und wurde abgeschnitten“:** Der KI-Dienst erlaubt nur eine begrenzte Antwortlänge. Der Anfang ist verwertet; „KI weitermachen lassen“ holt den Rest. Auf Dauer hilft, beim KI-Dienst eine längere Antwort zu erlauben (Home Assistant: Einstellungen, Geräte und Dienste, beim KI-Dienst den Eintrag „AI Task“ öffnen, „Empfohlene Einstellungen“ abwählen, „Maximum tokens“ höher stellen) oder ein stärkeres Modell zu wählen.
- **„Noch keine Antwort“ mit einer Erklärung:** Die KI hat leer oder unlesbar geantwortet, auch beim zweiten Versuch (HomeBrain fragt einmal von selbst nach). Die Bitte in kleinere Schritte teilen oder einen anderen KI-Dienst wählen.

Die KI bekommt keine Namen. Auch vom bestehenden Netz sieht sie statt der Namen nur harmlose Wörter. Zu jedem Sensor erfährt sie Art, Raum (als Schlüssel) und eine Beschreibung aus harmlosen Wörtern wie „Zone“, „Sofa“, „Tür“. Unter „Was geht an die KI?“ steht der genaue Text und je Sensor, was die KI sieht und was im Haus bleibt. Fehlt dort ein harmloses Wort (zum Beispiel der Name einer Zone), kann man es im Feld darunter erlauben. Keine Namen von Personen eintragen.

Unter „Einstellungen“ wählt man den KI-Dienst und ob das bestehende Netz und ein Datenauszug mitgehen. Ohne KI-Dienst: Anfrage kopieren, einer KI geben, Antwort einfügen.
