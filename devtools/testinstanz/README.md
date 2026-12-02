# Test-Instanz

Eine eigene, komplett simulierte Home-Assistant-Instanz zum Ausprobieren des Panels.
Sie hat keine Verbindung zum echten Haus.

```bash
. ../venv-hb/bin/activate
python devtools/testinstanz/start.py --neu
```

Dann http://localhost:8129 öffnen. Benutzer und Passwort stehen in `~/testinstanz-homebrain/zugang.txt`.
Die „Sensoren“ sind Schalter (Einstellungen → Geräte & Dienste → Helfer), die man von Hand umlegt.

Beenden: Strg+C, zur Sicherheit `pkill -f "homeassistant -c"`.
