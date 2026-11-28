# HomeBrain

Ein Weltmodell des Hauses für Home Assistant. HomeBrain beantwortet Fragen wie „Ist ein Mensch im Wohnzimmer?“ mit **Ja/Nein**, dazu **Sicherheit** und **Grund**. Dafür führt es Hinweise aus vielen Quellen zusammen (Präsenzsensoren, Kameras, Telefon, Kalender …). **HomeBrain schaltet selbst nichts**; Automationen fragen es.

Stand 0.1.1: Kern mit Regelwerk, Rechnung und Ja/Nein-Sensoren. Noch ohne Oberfläche, ohne Kontext und ohne Lernen. Nur mit simulierten Geräten getestet, noch nicht im echten Haus.

- Bedienung: [docs/HANDBUCH.md](docs/HANDBUCH.md)
- Aufbau: [docs/KONZEPT.md](docs/KONZEPT.md)
- Änderungen: [CHANGELOG.md](CHANGELOG.md)

Installation: Einstellungen → Marketplace → eigenes Repository (dieses Repo, Typ Integration) → HomeBrain → herunterladen → Home Assistant neu starten → Einstellungen → Geräte & Dienste → Integration hinzufügen → HomeBrain.
