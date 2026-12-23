# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/de/1.1.0/).

## [0.12.0] - 2026-12-23
### Neu: HomeBrain behält sein Gedächtnis über einen Neustart
- **Alles bleibt.** Zustandsknoten, Merkmale (Nachwirkung, Zähler, begonnene Abläufe), der zuletzt gesehene Raum und die Antworten werden alle 5 Minuten und beim Beenden gesichert und beim Start zurückgeholt. Die Zeit während des Neustarts zählt mit. Das gilt auch, wenn das Regelwerk geändert wird.
- **Keine falschen Wechsel beim Hochfahren.** Fehlt eine Quelle nach dem Start noch, gilt die Antwort von vorher, bis die Quelle da ist, höchstens bis 30 Sekunden nach dem Start von Home Assistant. Alle anderen Antworten reagieren sofort.
- **„Seit mindestens …“ beginnt nicht von vorn**, solange die Quelle nach dem Neustart denselben Wert hat.
- **Vorsicht bei alten Ständen.** Älter als 7 Tage: verworfen. Passt ein Knoten nicht mehr zum Regelwerk oder ist sein Eintrag beschädigt, beginnt nur dieser Knoten neu.
- **Merkmale wirken bis zu 7 Tage nach** (bisher 24 Stunden).
### Neu: „Ja“ schneller als „Nein“
- Fragen haben `mindestdauer_ja_s`: eine eigene Wartezeit für den Wechsel auf Ja, auch im Panel. Ohne Angabe gilt wie bisher `mindestdauer_s` für beide Richtungen.
### Behoben
- Ein gemeldeter Raumwechsel von vor dem Neustart zählte beim Start noch einmal.
- Ein erkannter Ablauf konnte nach „weiß nicht“ ein zweites Mal erkannt werden, obwohl er nicht neu begonnen hatte.

## [0.11.1] - 2026-12-03
### Behoben: KI-Dialog drehte sich im Kreis
- **Eigene Schlüssel für Ort-Hinweise.** Hinweise und Ort-Hinweise bekamen für die KI dieselbe Schlüsselart. Vergab die KI für eine neue Kante einen Schlüssel, den es als Ort-Hinweis schon gab, landete die neue Kante auf dem alten Eintrag; danach meldete jede Runde „Kennung doppelt“. Ort-Hinweise haben jetzt eigene Schlüssel.
- **Doppelte Kennung bei neuen Kanten.** Gehört eine Kennung schon einem anderen Eintrag, bekommt eine neue Kante, ein Anker oder eine Gewohnheit von selbst eine freie Kennung. Bei neuen Knoten nennt der Fehler klar, was zu tun ist.
- **Warnung „zählt doppelt“ nur noch, wo es stimmt.** Verglichen wird, was eine Kante selbst liest (Sensor, durch Merkmale hindurch). Eine andere Antwort (Frage, Ort, Gedächtnis) zählt als eigene Beobachtung; was unter ihr liegt, wird nicht mehr verfolgt. Bisher meldete ein größeres Netz Hunderte Paare.
- **Gegensätze sind keine Doppelzählung.** Zwei Kanten, die nie zugleich zählen können („Telefon daheim“ und „Telefon weg“, Zähler mit sich ausschließenden Voraussetzungen), werden nicht mehr gemeldet; einfache Merkmale werden dabei durchschaut. In einem echten Netz sanken die Warnungen von 55 auf 3.
- **Kreise schon beim Anlegen verhindert.** Ein Baustein der KI, der einen Kreis schlösse, wird gleich beim Einbauen abgelehnt (mit dem Weg des Kreises); die übrigen Bausteine bleiben. Die Anleitung sagt der KI vorher, dass ein Knoten nie über Umwege auf sich selbst aufbauen darf, und beim Ausbau einer neuen Frage, dass je Knoten nur eine Richtung geht. In der Netz-Ansicht bietet die Auswahl „Auf einem anderen Knoten aufbauen“ und „Zählt nur, wenn“ auch keine Merkmale mehr an, die einen Kreis bilden würden.
- **Kreis im Netz nennt den Weg.** Statt aller betroffenen Knoten steht der genaue Kreis da („frage a → frage b → frage a“) und dass eine Verbindung darauf weg muss.
### Geändert: KI-Dialog baut statt zu fragen
- **Ersatz statt Ausfall.** Die Anleitung sagt der KI, wozu das Netz da ist: Jede Antwort auf mehrere unabhängige Signale stützen, die einander ersetzen können, und Gedächtnis-Knoten mit Loslassen für Zustände wie „im Bett“.
- **„Sensor ausgefallen“ nur noch laut, wenn er fehlt.** Ein ausgefallener Sensor steht leise in der Liste („andere Sensoren springen ein“). Gemeldet wird er nur, wenn gerade eine Antwort ohne Daten dasteht.
- **Selbst nachbessern.** Hat ein Vorschlag Fehler, geht er von selbst bis zu zweimal mit genau diesen Fehlern an die KI zurück (`nachgebessert` in der Antwort von `homebrain/ki/senden`). Der Bewohner sieht den besten Stand mit allen Änderungen und der ersten Erklärung.
- **Neue Anleitung für die KI.** Bauen statt fragen: Annahmen in der Erklärung nennen, Rückfragen nur, wenn wirklich nichts geht. Neue Kennungen sprechend, nie in Schlüsselform. Regeln für Zähler (Personen zählen: Schwelle statt Summe, eine Kante je Raum, Tiere vorsichtig).
- **Änderungen in Klartext.** Unter einem Vorschlag steht je Änderung, was sie im Netz tut, mit den Namen aus Home Assistant: „„Radar Küche“ über 2 → „Gäste im Haus“: +3 Punkte, nur wenn …“; bei Änderungen, was vorher und nachher galt. Die Namen bleiben im Haus.
- **Doppelte Kanten gruppiert.** Neue Kanten der KI, die denselben Sensor in dieselbe Frage lesen, kommen von selbst in eine gemeinsame Gruppe. Warnungen unter einem Vorschlag betreffen nur noch, was er berührt; lange Listen sind eingeklappt.

## [0.11.0] - 2026-12-03
### Geändert: Netz-Ansicht neu gezeichnet
- **Graphviz statt Cytoscape.** Das Netz wird mit Graphviz (dot) gelegt, als WebAssembly im Browser (@hpcc-js/wasm-graphviz 1.30.0, Graphviz 16.1.0). Die Linien laufen als weiche Kurven um die Kästen herum statt quer darüber. Lizenzen (Apache-2.0, EPL-2.0) in `frontend/lib/LIZENZEN.md`.
- **Darstellungsmodell.** Farbe je Knotenart (Frage, Ort, Gedächtnis, Merkmal), kräftige Füllung = gerade Ja bzw. sicher. Linien: grün stützt, orange dagegen, Breite nach Gewicht, blass, wenn sie gerade keine Punkte gibt.
- **Sensorarten.** Form je Art (Bewegung, Belegung, Tür/Fenster, Person, Messwert, Schalter, sonstige), auch als Zeichen auf den Bündeln und in der Legende. Dafür liefert `homebrain/netz` je Quelle die `klasse` (device_class) mit.
- **Zoomen mit Stufen.** Mausrad, Ziehen, zwei Finger. Je näher, desto mehr Beschriftung. Zweimal tippen zoomt auf einen Kasten.
- **Wegweiser.** Im Einstellungsblatt stehen oben Ein- und Ausgänge (stärkste zuerst, gleiche zusammengefasst). Ein Tipp fährt im Bild zum Nachbarn und wählt ihn, „Zurück“ geht den Weg zurück.
- **Der Fokus folgt der Auswahl.** Wählen fährt das Bild auf den Knoten und seine direkten Nachbarn, lesbar und passend zur freien Fläche (neben dem Blatt, am Handy darüber); weite Wege mit kurzem Herauszoomen. Ohne Auswahl wieder das ganze Netz. Eine Linie am gewählten Knoten führt zum Knoten am anderen Ende. Ein geöffnetes Bündel bleibt im Blick.
- Am Handy ist das Einstellungsblatt niedriger (52 % statt 62 % der Höhe), damit über ihm mehr Netz zu sehen ist.

## [0.10.0] - 2026-12-03
### Neu: Gedächtnis kann loslassen
- **Auslöser zum Loslassen (`loslassen`) an Zustandsknoten.** Ein Zustandsknoten merkt sich einen Wert, bis etwas dagegen spricht. Jetzt können Ereignisse die Erinnerung auch löschen: Wird die Bedingung eines Auslösers wahr (Wechsel zu „trifft zu“), steht der Knoten danach auf „weiß nicht“ (alle Werte gleich), mit `nach` auf einem bestimmten Wert. Danach rechnen die Beobachtungen wie gewohnt weiter; ein Auslöser, der an bleibt, löscht nicht immer wieder. Was über verborgene Ursachen bekannt ist, bleibt. Höchstens 10 Auslöser je Knoten. Der Grund lautet dann „Losgelassen: <Auslöser>“.
- **Verblassen (`verfall_s`).** Ohne Bestätigung verblasst die Erinnerung langsam zu „weiß nicht“ (nach `verfall_s` ist noch gut ein Drittel übrig). 0 = nie (Vorgabe), sonst 60 Sekunden bis 7 Tage.
- **„Weiß nicht“ bei Gleichstand.** Ein Zustandsknoten antwortet „unbekannt“, wenn kein Wert mindestens 10 Prozentpunkte über dem Gleichstand liegt. Bisher reichten bei zwei Werten schon 50 %; eine gelöschte Erinnerung wäre beim alten Wert geblieben.
- Netz-Ansicht: Auslöser aus anderen Knoten sind orange gepunktete Linien; die Einstellungen eines Zustandsknotens nennen Auslöser und Verblassen. Ein Knoten ohne klaren Wert zeigt „weiß nicht“ (statt „0 % sicher“).
- Schema, Anleitung für die KI und Umschlüsselung kennen die neuen Felder.
### Neu: Neue Frage anlegen und mit der KI einbauen
- **„Neue Frage anlegen“** im Reiter „KI-Dialog“: Name, ein Satz, was sie erkennen soll, und die Art (Ja/Nein-Frage oder Gedächtnis mit eigenen Werten). Die Frage entsteht im Entwurf, noch nicht im Netz.
- **Dialog nur für diese Frage (`fokus`).** Die KI bekommt den Auftrag, genau diesen Knoten auszubauen: woraus er schließt (zuerst aus bestehenden Knoten), welche bestehenden Knoten ihn nutzen sollen (höchstens drei Kanten) und, wenn möglich, einen sicheren Moment. Kennung und Name bleiben. Wie immer gehen nur Schlüssel und harmlose Wörter hinaus.
- **Vorher ansehen:** „Nachrechnen“ zeigt für die neue Frage, wie oft sie in den letzten 7 Tagen Ja gesagt und gewechselt hätte. **„Im Netz ansehen“** zeigt den Vorschlag als Vorschau im Reiter „Netz“, bevor er übernommen wird.

## [0.9.1] - 2026-12-02
### Geändert: Netz-Ansicht
- **Nutzt die ganze Breite.** Der Reiter „Netz“ hat keine feste Höchstbreite mehr. Eine Stufe mit mehr Knoten, als nebeneinander passen, wird auf mehrere Reihen verteilt (unten, was gleich darunter gebraucht wird). Linien, die nur durchlaufen, bekommen schmale Plätze. Ändert sich die Breite (Fenster, Seitenleiste, Drehen), legt sich das Netz neu. Waagrechtes Rollen braucht es nur noch bei sehr schmalen Schirmen.
- **Einstellungen als Seitenblatt.** Sie erscheinen erst, wenn etwas gewählt ist, rechts über dem Netz (schmal: unten). Das Netz verschiebt sich dabei nicht. Escape schließt.
- **Text passt in den Kasten.** Kästen breiter, Name bis drei Zeilen, der Zustand bricht um statt abgeschnitten zu werden; die Höhe richtet sich nach dem Text.
- **Klarnamen statt Kennungen.** Sensoren heißen überall so wie in Home Assistant (Eingänge, Kanten, Schritte von Merkmalen, Tore, Beobachtungen). Die Kennung steht nur noch im Tooltip.
- **Schilder** sitzen auf dem letzten Bogen vor dem Ziel. Bei Knoten mit vielen Eingängen erscheinen sie erst, wenn der Knoten gewählt ist; die Liste „Eingänge“ rechts nennt alle Gewichte.
- „So wird gerechnet“ steht aufklappbar über dem Netz.
### Geändert: Aussehen
- Ebenen-Stil wie die übrigen Oberflächen im Haus: Bereiche und Kästen ohne Rahmen, mit Schatten (erhaben), gewählt = eingedrückt und getönt, Fokus als Ring in der Akzentfarbe, Radien 16 / 12, Eingabefelder eingedrückt, Reiter als Pillen, größere Schrift. Nutzt die Variablen eines Ebenen-Themes (`--hw18-*`), sonst die normalen Farben von Home Assistant.

## [0.9.0] - 2026-12-02
### Neu: ein echtes Netz
- **Kanten mit Voraussetzung (`nur_wenn`).** Eine Kante zählt nur, soweit eine andere Quelle zutrifft, meist ein anderer Knoten: „Erst wenn *daheim* gilt, ist der Bettsensor interessant. Gilt es nicht, ist ein anderer Messpunkt interessant.“ Die Kante trägt anteilig bei, je sicherer die Voraussetzung ist (bei einer Frage zählt ihre angezeigte Wahrscheinlichkeit). Trifft die Voraussetzung nicht zu, **ruht** die Kante: keine Punkte, auch kein `punkte_nein`, und sie zählt nicht als verfügbare Quelle. „Weiß nicht“ bei der Voraussetzung heißt ebenfalls ruhen, nie Nein. Höchstens 3 Voraussetzungen je Kante. Der Nachrechner rechnet gleich.
- **Netz-Ansicht als echte Netzgrafik.** Knoten (Fragen, Ortsfragen, Zustände, Merkmale) stehen in Reihen untereinander: oben, was nah am Sensor ist, darunter, was daraus schließt. Linien gibt es nur noch von Knoten zu Knoten. Sensoren sitzen als Punkte im Knoten und zeigen, was sie gerade tun (spricht dafür, dagegen, gibt nichts, ruht, weiß nicht). Voraussetzungen sind gestrichelte Linien. Knoten, die mit keinem anderen verknüpft sind, stehen darunter für sich: So sieht man sofort, wie viel Netz ein Regelwerk wirklich hat. Die Spalten „Sensoren“ und „Antworten“ sind weg; die Antwort steht im Knoten.
- **Von Hand verknüpfen:** An einer Frage „Auf einem anderen Knoten aufbauen“ (legt eine Kante von einer anderen Antwort oder einem Merkmal an). An einer Kante „Zählt nur, wenn …“ (Voraussetzung wählen) und „Kante entfernen“. Zur Auswahl steht nur, was keinen Kreis ergibt.
- Die Anleitung für die KI erklärt Voraussetzungen und verlangt wenige, begründete Verbindungen statt vieler Sensoren an einem Knoten.
- Beispiel-Regelwerk der Test-Instanz als kleines Netz (Raum, Sofa, Fernsehen, Schlafen).
### Neu: KI-Dialog, der mit Fehlern umgehen kann
- **Die KI erfährt, was ein Knoten bedeutet.** Bisher gingen alle Namen im bestehenden Netz leer hinaus: Die KI sah nur `f01`, `h03` und musste raten. Jetzt bekommt jeder Baustein eine Beschreibung aus harmlosen Wörtern (wie bei den Sensoren seit 0.8.1: Wortliste, Räume und Personen als Schlüssel, alles andere bleibt im Haus).
- **Korrektur baut auf dem fehlerhaften Entwurf auf.** Bisher wurde ein Vorschlag mit Fehlern ganz verworfen; die KI sah ihren eigenen Vorschlag nicht mehr, baute alles neu und machte denselben Fehler wieder. Jetzt wird jeder Baustein einzeln versucht: Was geht, bleibt im Entwurf. In der nächsten Runde bekommt die KI den Entwurf und darunter die genaue Fehlerliste („Fehler im Entwurf“) und bessert nur aus.
- **Abgeschnittene Antworten gehen nicht mehr verloren.** Erlaubt der KI-Dienst nur kurze Antworten (Home Assistant: 3000 Tokens in der Voreinstellung), bricht ein längerer Vorschlag mittendrin ab. HomeBrain verwertet den vollständigen Anfang, sagt das dazu und bietet „KI weitermachen lassen“ an.
- **Einmal von selbst nachfassen:** Ist eine Antwort leer oder gar nicht lesbar, fragt HomeBrain einmal nach (kürzer, nur JSON). Klappt auch das nicht, steht im Gespräch in einfachen Worten, was los ist und was hilft, statt einer technischen Meldung.
- **Kürzere Anfragen und Antworten:** Im Netz für die KI fehlen Felder auf Vorgabewert (etwa 40 % weniger Text); die KI soll sie ebenfalls weglassen und je Runde höchstens etwa acht Bausteine vorschlagen.
- **Verzeiht Kleinigkeiten:** „hinzufügen“ mit einer Kennung, die es schon gibt, gilt als Änderung; „ändern“ für etwas, das es noch nicht gibt, legt es an; Listenname statt Art (`hinweise`), Felder neben statt in `felder`. Namen, die der Bewohner vergeben hat, benennt die KI nicht um.
- Fehler und unlesbare Antworten stehen als Warnung im Protokoll von Home Assistant (nur Schlüssel, keine Namen).
- Die Liste der Änderungen nennt den Namen des Bausteins, nicht nur die Kennung.
### Geändert
- Antworten nennen je Hinweis die Kennung (`id`), bei Kanten mit Voraussetzung zusätzlich `ruht` und `anteil`.
- Schema: `hinweise[].nur_wenn`.
### Hinweis
- Bestehende Regelwerke rechnen unverändert: Ohne `nur_wenn` ändert sich nichts.
- Getestet mit simulierten Geräten und einer nachgestellten KI, nicht im echten Haus und nicht mit dem KI-Dienst des Hauses.
- Ein schwaches Modell bleibt ein schwaches Modell: Für den KI-Dialog lohnt ein starkes Modell und eine höhere Grenze für die Antwortlänge.
- Getestet mit simulierten Geräten, nicht im echten Haus.

## [0.8.1] - 2026-12-02
### Neu: KI-Dialog als Gespräch, Messgrößen vorschlagen, bessere Angaben für die KI
- **Die KI erfährt, was ein Sensor ist.** Bisher bekam sie je Quelle nur Art und Raum und konnte zum Beispiel die Zonen eines Radars nicht unterscheiden. Jetzt steht im Katalog eine **Bezeichnung aus harmlosen Wörtern** („zone sofa“, „tür“, „bett“), gebildet aus Name und Kennung (`woerter.py`). Grundsatz wie bisher: Hinaus geht nur, was als harmlos bekannt ist. Räume und Personen werden zu Schlüsseln (r01, p01), alles Unbekannte fällt weg. Dazu kommen die Herkunft (`plattform`) und der Zustand im Augenblick.
- **Eigene erlaubte Wörter:** Was aus den Namen nicht hinausgeht, zeigt das Panel je Sensor („bleibt im Haus“). Harmlose Wörter, die der KI helfen (etwa der Name einer Zone), kann der Bewohner zusätzlich erlauben (`homebrain/ki/woerter`).
- **Mehr Quellen im Katalog:** auch Licht, Schalter, Lüfter, Heizung, Sauger, Sprach-Boxen (`assist_satellite`), Sonne, Zonen, Zeitgeber, Zeitpläne, Kalender, Zahlen und Auswahlfelder. Gelesen wird nur der Zustand, geschaltet wird weiter nichts. Diagnose- und Einstell-Entitäten sowie Verstecktes bleiben weg; die eigenen Ausgaben von HomeBrain auch (dafür gibt es `schluss.<id>`). Der Katalog geht als knappe Tabelle hinaus, nach Raum geordnet.
- **Messgröße im Dialog vorschlagen:** „Messgröße dazunehmen“ sucht einen Sensor nach Name oder Entität und hängt ihn an die Nachricht. Die KI bekommt dazu, was die Quelle in den letzten Tagen getan hat (bei Messwerten die Spanne, bei Zuständen die Zeitanteile) und, wenn es Prüfpunkte gibt, wie gut sie zur Wahrheit passte. Sie baut die Quelle ein oder sagt, warum nicht.
- **Dialog als durchgehendes Gespräch:** ein Verlauf von oben nach unten, das Eingabefeld darunter. Nach jedem Vorschlag kann man weiterreden; die nächste Runde baut auf dem Entwurf auf (`basis`), statt von vorn zu beginnen. Fehler eines Vorschlags gehen mit ins Gespräch („KI um Korrektur bitten“). Nachrechnen und Übernehmen stehen direkt am Vorschlag. Dienstwahl und „Was geht an die KI?“ sind eingeklappt darunter.
- Antworten der KI zeigen statt der Schlüssel die Namen, die der Bewohner kennt.
- **Fragen, die aufeinander aufbauen, sind sichtbar und gewollt.** Der Rechenkern konnte das schon (`schluss.<id>` als Quelle), aber die Netz-Ansicht stellte alle Fragen in eine Spalte, und die KI wurde nicht dazu angehalten. Jetzt rückt ein Knoten, der auf einem anderen aufbaut, eine Spalte nach rechts („bauen darauf auf“). Die Anleitung für die KI sagt ausdrücklich, schwierige Fragen in Stufen zu zerlegen. Unter „Messgröße dazunehmen“ lassen sich auch andere Antworten und Merkmale aus dem Netz wählen.
### Geändert
- Der Reiter heißt „KI-Dialog“ (vorher „Neues Netz (KI)“).
- Im Text des Bewohners wird eine Kennung aus einem gewöhnlichen Wort („nachts“) nicht mehr durch einen Schlüssel ersetzt.
- `ki/anfrage` und `ki/senden` nehmen `vorschlaege` (auch je Gesprächsrunde) und `basis`; die Legende nennt je Sensor `bezeichnung` und `weggelassen`.
### Hinweis
- Getestet mit simulierten Geräten und einem nachgestellten KI-Dienst, nicht mit einem echten Anbieter und nicht im echten Haus.
- Die Wortliste ist begrenzt. Fehlt die Beschreibung eines Sensors, zeigt die Legende das an; dann hilft ein erlaubtes Wort oder ein Satz im Gespräch.

## [0.8.0] - 2026-12-02
### Neu: KI-Dienst wählbar, Auffälliges, Nachfragen
- **KI-Dienst je Anfrage wählbar:** der in Home Assistant eingerichtete Dienst (AI Task, auch ein bestimmter davon) oder ein **eigener Dienst**. Eigene Dienste trägt man im Panel ein (Reiter „Neues Netz (KI)“): Art „Anthropic (Claude)“ oder „OpenAI-kompatibel“ (auch lokale Dienste), Modell, Adresse, Token. Das Token bleibt im Speicher von Home Assistant (`.storage`) und wird nie an die Oberfläche zurückgegeben. Auch ein eigener Dienst bekommt nur die umgeschlüsselte Anfrage. Kein zusätzliches Python-Paket (`ki_dienst.py`).
- **Reiter „Auffälliges“:** HomeBrain führt Buch über Schwierigkeiten: Antwort lange unklar oder unsicher, Sensoren widersprechen sich lange, Antwort flattert, Quelle ausgefallen, Antwort trifft an den Prüfpunkten selten (`wache.py`, ohne HA). Massive Fälle erscheinen als Mitteilung in Home Assistant. „Mit KI ansehen“ öffnet den KI-Dialog mit der Auffälligkeit als Ziel.
- **Nachfragen (abschaltbar, Vorgabe aus):** Bei unklarer oder unsicherer Antwort und bei langem Widerspruch kann HomeBrain **einmal je Fall** über einen Benachrichtigungsdienst mit Antwort-Knöpfen fragen. Die Antwort zählt wie „Stimmt nicht“: Rückmeldung und Prüfpunkt. Grenzen: Ruhezeit, höchstens so viele Fragen am Tag, auf Wunsch nur bestimmte Knoten (`melder.py`).
- Ereignisse `homebrain_auffaellig` und `homebrain_nachfrage` für eigene Wege (zum Beispiel Sprachausgabe).
- WebSocket: `homebrain/ki/dienste`, `ki/dienst_speichern`, `ki/dienst_waehlen`, `homebrain/auffaellig`, `homebrain/einstellungen`; `ki/senden` nimmt `dienst`.
### Geändert
- Fehler beim Senden an die KI kommen als `ki_fehler` mit verständlichem Text (vorher `kein_ki_dienst`).
- Im Freitext des Bewohners werden auch Entitäts-Kennungen durch Schlüssel ersetzt.
### Hinweis
- Eigene Dienste sind nur gegen einen nachgestellten Dienst getestet, nicht gegen einen echten Anbieter. Nachfragen sind nur mit nachgestelltem Benachrichtigungsdienst getestet.

## [0.7.0] - 2026-12-02
### Neu: Panel, KI-Dialog, Messpunkte bewerten
- **Panel „HomeBrain“** in der Seitenleiste (nur für Verwalter): Antworten mit „Warum?“ und „Stimmt nicht“, Netz als Graph mit Reglern für die Kantengewichte, Messen (Nachrechner, Prüfpunkte), Messpunkte, Neues Netz (KI), Verlauf. Eine JavaScript-Datei ohne Build.
- **KI-Dialog für neue Netze:** Der Bewohner beschreibt, was HomeBrain wissen soll. Die KI fragt nach oder liefert einen Entwurf (Merkmale, Knoten, Kanten, sichere Momente). Der Entwurf wird geprüft, lässt sich nachrechnen und wird erst auf Knopfdruck übernommen; danach läuft er im normalen Verbesserungsprozess. Befehle `homebrain/ki/anfrage` (zeigt genau den Text, der hinausginge), `homebrain/ki/senden` (über den KI-Dienst „AI Task“ von Home Assistant), `homebrain/ki/antwort` (Antwort von Hand einfügen).
- **Umschlüsselung für die KI** (`anonym.py`): Die KI bekommt nur technische Schlüssel (q001 Quelle, r01 Raum, f01 Frage, s01 sonstiger Text). Namen, Beschreibungen und Gründe gehen nie hinaus. Grundsatz: Nur was ausdrücklich als harmlos bekannt ist (Feldnamen, Zahlen, Uhrzeiten, feste Zustandswörter), bleibt lesbar; jeder andere Text wird zum Schlüssel. Der Datenauszug enthält kein Datum, nur Stunde, Werktag/Wochenende und Abstand. Im Freitext des Bewohners werden bekannte Namen von Personen, Räumen, Geräten und Knoten ersetzt. Die Zuordnung bleibt im Speicher von Home Assistant.
- **Messpunkte bewerten** (`homebrain/bewertung`): je Kante, wie oft sie an den Prüfpunkten für die Wahrheit sprach, dagegen oder gar nicht (Urteil trägt, schadet, stumm, selten, unsicher). Mit `ablation` rechnet der Nachrechner jede Kante einmal weg (nötig, entbehrlich, schadet). Mit `kandidaten` sucht er noch nicht genutzte Quellen, deren Zustand an den Prüfpunkten gut zur Wahrheit passt, mit Vorschlag für das Gewicht.
- `homebrain/netz`: Regelwerk, alle Antworten, Merkmale, Quellen und Warnungen in einem Aufruf.
- **Unscharfe Vergleiche** (`bedingung.unschaerfe`, nur `zahl_ueber`/`zahl_unter`): Statt der harten Grenze ein weicher Übergang. Bei Grenze 20 und Unschärfe 2 zählt 18 gar nicht, 20 halb, 22 voll; die Kante trägt entsprechend anteilig bei (wie bisher schon bei Schlüssen). Gilt auch für Schwellen auf die Wahrscheinlichkeit eines anderen Knotens. 0 = harter Vergleich wie bisher. Merkmale, Tore und sichere Momente bleiben Ja/Nein (ab „halb“ gilt Ja). Im Panel als Feld an der Kante.
- KI-Dialog: Legende „welcher Schlüssel ist welcher Sensor“ im Panel. Sie bleibt im Haus und geht nicht an die KI.
### Geändert
- Der anonyme Katalog (`homebrain/katalog` mit `anonym`) nennt auch den Bereich nur noch als Schlüssel.
- Abhängigkeiten `frontend`, `http`, `panel_custom`.
### Hinweis
- Was der Bewohner im KI-Dialog selbst schreibt, geht bis auf die ersetzten Namen so hinaus. Das Panel zeigt den Text vor dem Senden.
- Kandidaten sind Vorschläge zum Prüfen: Bei wenigen Prüfpunkten kann ein Zusammenhang Zufall sein.

## [0.6.0] - 2026-12-02
### Neu: Schlussnetz ganz (Muster, Zustände, Messen)
- **Muster** (Merkmal-Art `folge`): die `teile[]` treten der Reihe nach ein, jeder Schritt höchstens `innerhalb_s` nach dem vorigen. `ohne[]` bricht ab, `streng` verlangt, dass jeder Schritt neu wahr wird. Ein erkannter Ablauf wirkt `nachwirkung_s` nach (Vorgabe 60 s).
- **Tageszeit** (Merkmal-Art `uhrzeit`): `von`/`bis` als „HH:MM“ in Ortszeit, auch über Mitternacht, wahlweise nur an `tage` (0 = Montag).
- **Zustandsknoten** (`zustaende[]`): ein Knoten mit mehreren Werten, von denen genau einer gilt. `wege` sagen, welcher Wert auf welchen folgen kann, `tore` öffnen oder sperren einen Weg, `beobachtungen` sind die gewichteten Kanten (`trifft`/`sonst`), `ursachen` sind verborgene Ja/Nein-Größen (z. B. „Sender ist am Tier“): Trifft die Ursache nicht zu, sagt die Beobachtung nichts. Gerechnet wird als Filter über die Zeit; eine anhaltende Beobachtung zählt einmal je `takt_s`, nicht bei jeder Rechnung. Entität `sensor.homebrain_<id>`; als Quelle `schluss.<id>` mit Wert, oder mit `attribut` = Ursache.
- **Sichere Momente** (`anker[]`): Wird die Bedingung neu wahr, steht die Wahrheit eines Knotens fest. Das gibt einen Prüfpunkt (Vermutung unmittelbar davor, Wahrheit, alle Kanten-Werte als Lerndaten) und, mit `wirkt`, eine Bestätigung für den Knoten. Rückmeldungen laufen über denselben Weg (`homebrain/melden` für jeden Knoten).
- **Gewohnheiten** (`gewohnheiten[]`): 24 Wahrscheinlichkeiten je Stunde, wahlweise nur Werktag oder Wochenende, als Kante in Frage, Ortsfrage oder Zustandsknoten. Zählt bei Fragen nicht als Messwert (`daten_ok` braucht weiter einen Sensor).
- **Fehlerkosten** je Frage (`kosten_falsch_ja`, `kosten_falsch_nein`): Sind beide gesetzt, ergeben sich die Kipp-Grenzen daraus (falsches Ja teuer → Ja erst bei hoher Wahrscheinlichkeit).
- **Bilanz** (`gewichte.ueberzaehlig`): Sieht das Radar in einem Raum mehr Figuren, als bekannte Bewohner dort sind, spricht das für diesen Raum. Der Ausschluss rechnet jetzt mit der Zahl der anderen dort.
- **Veraltete Quellen** (`bedingung.veraltet_nach_s`): Hat eine Quelle so lange nichts gemeldet, zählt sie als „weiß nicht“.
- **Nachrechner** (`homebrain/nachrechnen`): rechnet das geltende Regelwerk und wahlweise einen Entwurf über die aufgezeichneten letzten Tage. Kennzahlen je Knoten: Wechsel pro Tag, Flattern, Zeitanteile, Treffer an Prüfpunkten, Verzug; mit Entwurf ein Vergleich mit Urteil. Mit `gewohnheiten: true` Vorschläge für Gewohnheiten aus dem Verlauf. Ändert nichts.
- **Sensor-Gesundheit** (`homebrain/gesundheit`): je Quelle verfügbar, Alter der letzten Meldung, Anteil der Zeit im Widerspruch zur Antwort.
- `homebrain/pruefpunkte`: sichere Momente und Trefferquote je Knoten. Änderungsarten `zustand`, `anker`, `gewohnheit`. Schema `homebrain-regelwerk/4`.
### Geändert
- Der Rechenkern (`rechner.py`) läuft ohne Home Assistant; `core.py` hört nur noch auf Quellen und Zeitgeber. Derselbe Kern rechnet im Betrieb und im Nachrechner.
### Hinweis
- Zustandsknoten, Muster und Kanten-Zeiten der Sensor-Gesundheit fangen nach einem Neustart neu an.
- Der Nachrechner liest die Datenbank von Home Assistant (Recorder). Attribute, die dort nicht aufgezeichnet werden, fehlen ihm.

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
