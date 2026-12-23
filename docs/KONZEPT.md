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
- Merkmale: `bedingung` (+`nachwirkung_s`), `mindestens` (k von n in `innerhalb_s`), `zaehler` (n-mal in `innerhalb_s`). Das Gedächtnis übersteht einen Neustart (`sicherung.py`, ab 0.12).
- Reihenfolge: topologisch, bei Gleichstand Merkmale, Fragen, Ortsfragen in Listenreihenfolge; Kreise lehnt `validate()` ab.
- Geplant: Muster (Abläufe mit Schritten und Zeitfenstern, 0.6), Zustände mit erlaubten Wegen und verborgenen Ursachen (0.7), Lernen der Gewichte und Wege (0.8).

## Muster, Zustände, Messen (ab 0.6)
- **Muster** sind Merkmale der Art `folge`: Schritte in Reihenfolge, mit Zeitgrenze und Abbruch-Bedingungen. **Tageszeit** ist die Art `uhrzeit`.
- **Zustandsknoten** haben mehrere Werte, genau einer gilt. Zwischen den Rechnungen vergeht Zeit: Der Wert bleibt im Schnitt `verweildauer_s` und wechselt nur auf erlaubten Wegen; Tore öffnen oder sperren Wege. Dann zählen die Beobachtungen: Jede sagt, wie wahrscheinlich sie zutrifft, wenn ihr Wert gilt (`trifft`), und wie wahrscheinlich sonst (`sonst`). Eine **verborgene Ursache** erklärt Widersprüche: Meldet der Sender „fern“, obwohl kein Weg nach draußen offen war, sinkt nicht „das Tier ist da“, sondern „der Sender ist am Tier“.
- Eine anhaltende Beobachtung ist kein neuer Beweis in jeder Sekunde: voll bei Änderung, sonst einmal je Takt.
- **Sichere Momente** (Anker und Rückmeldungen) sind die Wahrheit, an der alles gemessen wird. Jeder schreibt einen Prüfpunkt mit Vermutung, Wahrheit und Kanten-Werten.
- **Nachrechner:** Derselbe Rechenkern läuft über die aufgezeichnete Vergangenheit. Eine Änderung gilt als besser, wenn sie an den Prüfpunkten öfter trifft und nicht mehr flattert. Ohne Prüfpunkte gibt es kein Urteil.
- **Gewohnheiten** sind Kanten wie alle anderen (24 Werte je Stunde), sichtbar und änderbar; der Nachrechner schlägt sie aus dem Verlauf vor, übernimmt aber nichts selbst.

## Unscharfe Vergleiche (ab 0.7)
Ein Zahlen-Vergleich mit harter Grenze kippt bei kleinem Rauschen hin und her (20,1 = ja, 19,9 = nein) und tut bei 20,1 so sicher wie bei 35. Mit `unschaerfe` u wird daraus eine Rampe: unter Grenze − u zählt die Quelle gar nicht (0), auf der Grenze halb (0,5), ab Grenze + u voll (1), dazwischen gleichmäßig. Dieser Grad ist das p der Kante; der Beitrag ist wie bei Schlüssen |2p − 1| × `punkte` (p ≥ 0,5) bzw. × `punkte_nein`. Genau auf der Grenze sagt die Kante also nichts. Für `zahl_unter` gilt das Spiegelbild. Wo ein klares Ja/Nein gebraucht wird (Merkmale, Tore, sichere Momente, `seit_mindestens_s`), gilt Ja ab p ≥ 0,5; dort ändert die Unschärfe nichts. Als Unschärfe taugt die übliche Schwankung des Sensors. Bewusst nicht gebaut: volle Fuzzy-Logik mit eigenen Zugehörigkeits-Kurven und UND/ODER-Regeln; das Netz gewichtet schon selbst, eine zweite Logik daneben wäre schwer zu erklären.

## Messpunkte: aufnehmen, bewerten, entfernen (ab 0.7)
Ein Messpunkt ist eine Quelle mit ihrer Kante in einen Knoten. Sein Lebenslauf:
1. **Vorschlag.** Von Hand, von der KI oder als Kandidat: Der Nachrechner sieht für jede noch nicht genutzte Quelle nach, welchen Zustand sie an den Prüfpunkten hatte. Lag ein Zustand fast immer an, wenn ein Wert stimmte, und sonst fast nie, trennt die Quelle gut.
2. **Probe.** Der Entwurf mit der neuen Kante läuft im Nachrechner gegen das geltende Regelwerk. Übernommen wird nur, was an den Prüfpunkten nicht schlechter trifft und nicht mehr flattert.
3. **Betrieb.** Jeder Prüfpunkt speichert, was jede Kante beigetragen hat. Daraus folgt je Kante ein Urteil: trägt (sprach meist für die Wahrheit), schadet (meist dagegen), stumm (sprach nie), unsicher.
4. **Weglass-Probe.** Der Nachrechner rechnet jede Kante einmal weg. Wird der Knoten schlechter, ist sie nötig; bleibt er gleich, ist sie entbehrlich; wird er besser, schadet sie.
5. **Abschalten.** Eine Kante wird zuerst abgeschaltet (`aktiv: false`), nicht gelöscht. Verlauf und Rücknahme gelten wie für jede Änderung.
Dazu die Sensor-Gesundheit je Quelle (verfügbar, Alter, Widerspruch). Ohne Prüfpunkte gibt es kein Urteil: Ein Knoten ohne sicheren Moment lässt sich nicht verbessern, deshalb warnt der KI-Dialog davor.

## KI-Dialog und Datenschutz (ab 0.7)
- Der Dialog beginnt ein Netz: Ziel in eigenen Worten, die KI fragt nach oder liefert einen Entwurf. Sie bekommt dafür eine feste Anleitung (Bausteine, Regeln für die Wahl der Messpunkte), den Sensorkatalog, auf Wunsch das bestehende Netz und einen Datenauszug (Prüfpunkte, Kennzahlen, Gesundheit, Bewertung, Kandidaten).
- **Die KI sieht nur technische Schlüssel.** Erlaubt ist nur, was als harmlos bekannt ist; alles andere wird umgeschlüsselt. Kein Name, keine Kennung, kein Datum. Die Zuordnung bleibt in Home Assistant.
- Die Antwort wird zurückgeschlüsselt, geprüft (Format, Kreise, Doppelzählung, erfundene Quellen, fehlender sicherer Moment) und als Entwurf gezeigt. Gespeichert wird erst auf Knopfdruck, danach gilt der normale Verbesserungsprozess.

## KI-Dienste, Auffälliges, Nachfragen (ab 0.8)
- **Dienstwahl je Anfrage:** `ha` (der in Home Assistant eingerichtete KI-Dienst), `ha:<entität>` oder `eigen:<kennung>`. Eigene Dienste (Anthropic oder OpenAI-kompatibel) liegen mit Token in `.storage/homebrain.ki_dienste`; das Token verlässt Home Assistant nur zum Anbieter. Jeder Dienst bekommt dieselbe umgeschlüsselte Anfrage.
- **Wache:** Jede Minute wird geprüft, was auffällt: unklar, unsicher (Sicherheit unter Grenze), Widerspruch (starke Punkte dafür und dagegen), Flattern, Quelle aus, trifft selten. Eine Auffälligkeit ist eine Episode mit Beginn; sie wird erst nach einer Wartezeit „fällig“ und endet von selbst. Massive Fälle werden als Mitteilung gezeigt.
- **Nachfragen:** nur wenn eingeschaltet, einmal je Episode, nicht in der Ruhezeit, höchstens n am Tag. Die Antwort wird als Rückmeldung und Prüfpunkt gespeichert. HomeBrain schaltet auch hier nichts.
- Auffälligkeiten sind der Anlass, den KI-Dialog noch einmal über ein Netz laufen zu lassen („Mit KI ansehen“).

## KI-Dialog als Gespräch, Angaben für die KI (ab 0.8.1)
- **Katalog für die KI:** je Quelle Schlüssel, Raum (Schlüssel), Domäne, Geräteklasse, Plattform, Bezeichnung, Einheit, Zustand im Augenblick, mögliche Zustände, nützliche Attribute, „schon im Netz“. Die **Bezeichnung** entsteht aus Name und Kennung: Wörter der Liste in `woerter.py` und vom Bewohner erlaubte Wörter bleiben, Räume und Personen werden zu Schlüsseln, Kennungen mit Ziffern und alles Unbekannte fallen weg. Wohnräume stehen bewusst nicht in der Liste.
- **Vorgeschlagene Messgrößen:** Der Bewohner hängt Quellen an eine Nachricht. Sie stehen in einem eigenen Abschnitt der Anfrage, mit Statistik aus dem Verlauf (`quellen_statistik`) und, falls Prüfpunkte da sind, mit der Trennschärfe (`kandidaten`).
- **Runden:** Die erste Nachricht ist das Ziel, alles Weitere das Gespräch. Eine Runde der KI steht darin als Text (Rückfrage, Erklärung, Änderungen, Fehler). Der letzte fehlerfreie, noch nicht übernommene Entwurf geht als `basis` mit; die Antwort wird auf ihn angewendet. Gespeichert wird weiter erst auf Knopfdruck.
- **Mit Fehlern rechnen (ab 0.9):** Antworten einer KI sind oft fehlerhaft oder abgeschnitten, besonders bei kleinen Modellen und knapper Antwortlänge. Deshalb: (1) Jeder Baustein der Antwort wird einzeln versucht; der Entwurf bleibt immer lesbar, Fehler stehen daneben. (2) Auch ein Entwurf mit Fehlern geht als `basis` in die nächste Runde, mit dem Abschnitt „Fehler im Entwurf“ (umgeschlüsselt). Verwerfen wäre falsch: Die KI sieht dann ihren Vorschlag nicht und wiederholt den Fehler. (3) Bricht die Antwort ab, zählt der letzte vollständige Baustein (`ki.lies_antwort_genau`). (4) Ist nichts lesbar, fasst HomeBrain einmal nach. (5) Das Netz geht mit harmlosen Wörtern statt leerer Namen und ohne Vorgabewerte hinaus (`regelwerk_anonym(…, knapp=True)`): mehr Bedeutung, weniger Text.

## Echtes Netz: Kanten mit Voraussetzung (ab 0.9)
Bis 0.8 hing in der Praxis fast jeder Sensor direkt an einer Frage: viele Kanten, kaum Verbindungen zwischen den Knoten. Zwei Dinge machen daraus ein Netz:
- **Knoten als Quelle** (seit 0.5): `schluss.<id>` und `merkmal.<id>`. Die Antwort eines Knotens gibt Punkte für den nächsten.
- **Voraussetzung an der Kante** (`nur_wenn`, neu): eine Liste aus Quelle und Bedingung. Der Beitrag der Kante wird mit der Wahrscheinlichkeit der Voraussetzung malgenommen (bei mehreren: Produkt). Unter 50 % oder bei „weiß nicht“ ruht die Kante: Sie gibt nichts und zählt nicht als Quelle. Für eine Frage als Voraussetzung zählt die angezeigte Wahrscheinlichkeit samt Grundannahme; hier wird nichts addiert, also zählt auch nichts doppelt. Mit `zustand_ist off` entsteht der Gegenzweig („wenn A nicht gilt, ist C interessant“).

Faustregeln: einfache Knoten nah am Sensor, darüber Knoten, die schließen; ein Sensor hängt an dem Knoten, für den er am meisten sagt, die anderen bauen auf diesem Knoten auf. Ein Knoten, dessen Kanten alle ruhen können, braucht eine Kante ohne Voraussetzung, sonst hat er dann keine Daten. Kreise meldet `validate()` wie bisher, auch über Voraussetzungen.

Die Netz-Ansicht zeichnet genau das: Linien nur zwischen Knoten, Sensoren als Punkte im Knoten, Voraussetzungen gestrichelt, unverknüpfte Knoten abgesetzt. Ortshinweise haben weiter `auch` (hart: zählt nur, wenn alle zutreffen).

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
- WebSocket: `homebrain/regelwerk/get`, `…/pruefen`, `…/setzen` (nur Admin, lädt neu), `homebrain/warum`, `homebrain/inventar`, `homebrain/rueckmeldungen`, `homebrain/aendern|hinzufuegen|entfernen|verlauf|zuruecknehmen` (ab 0.3; Schreiben nur Admin), `homebrain/schema` und `homebrain/katalog` (ab 0.4, Katalog optional anonym), `homebrain/ki/dienste|dienst_speichern|dienst_waehlen`, `homebrain/auffaellig`, `homebrain/einstellungen` (ab 0.8).
- Ereignisse `homebrain_auffaellig`, `homebrain_nachfrage` (ab 0.8).

## Geplant
Freie Formeln (Templates) als Baustein, weitere Bausteine (Vergleich zweier Werte, Änderung im Zeitraum, k von n, Zeit relativ), Zwischenzustände, Kontext mit Lebensdauer, Quellen aus Raumzonen (`raumzonen/1`, `hinweis/1`), Vorschläge (`vorschlag/1`, `rueckmeldung/1`), Labels und Inventar mit Nutzern, Oberfläche.
