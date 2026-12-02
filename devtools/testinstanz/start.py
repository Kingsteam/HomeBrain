"""Simulierte Test-Instanz für HomeBrain. Nie mit dem echten Haus verbunden.

Legt eine frische Home-Assistant-Konfiguration außerhalb des Repos an
(Vorgabe ~/testinstanz-homebrain), bindet HomeBrain per Verweis ein, legt
simulierte Sensoren (Schalter zum Umlegen) und ein Beispiel-Regelwerk an und
startet Home Assistant auf Port 8129.

    python devtools/testinstanz/start.py            # anlegen (falls nötig) und starten
    python devtools/testinstanz/start.py --neu      # Ordner leeren und neu anlegen
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import secrets
import shutil
import subprocess
import sys

REPO = Path(__file__).resolve().parents[2]
PORT = 8129
BENUTZER = "test"

KONFIG = f"""
homeassistant:
  name: Testhaus
  unit_system: metric
  time_zone: Europe/Vienna
  country: AT
http:
  server_port: {PORT}
frontend:
recorder:
history:
logger:
  default: warning
  logs:
    custom_components.homebrain: info
input_boolean:
  radar_a:
    name: Radar Raum A
  radar_b:
    name: Radar Raum B
  kamera_a_tier:
    name: Kamera Raum A sieht ein Tier
  tuer:
    name: Tür nach draußen
  sender_fern:
    name: Sender außer Reichweite
  figur_innen:
    name: Radar sieht eine Figur mehr
  kamera_flur_tier:
    name: Kamera Flur sieht ein Tier
  napf:
    name: Futternapf benutzt
  taste_a:
    name: Taste in Raum A
  stuhl:
    name: Stuhl belegt (noch nicht im Netz)
  zone_sofa_a:
    name: Zone Sofa Raum A
  fernseher:
    name: Fernseher läuft
  bett:
    name: Bett belegt
input_number:
  helligkeit_a:
    name: Helligkeit Raum A
    min: 0
    max: 100
    step: 1
    initial: 21
"""

REGELWERK = {
    "version": 1,
    "merkmale": [
        {
            "id": "tuer_kuerzlich",
            "name": "Tür kürzlich offen",
            "quelle": "input_boolean.tuer",
            "nachwirkung_s": 120,
        },
        {"id": "nacht", "name": "Nacht", "art": "uhrzeit", "von": "22:00", "bis": "06:00"},
        {
            "id": "heimkommen",
            "name": "Heimkommen",
            "art": "folge",
            "innerhalb_s": 120,
            "nachwirkung_s": 300,
            "teile": [
                {"name": "Tür offen", "quelle": "input_boolean.tuer"},
                {"name": "Tier im Flur", "quelle": "input_boolean.kamera_flur_tier"},
            ],
        },
    ],
    "fragen": [
        {"id": "mensch_raum_a", "name": "Mensch in Raum A", "startwert": -1},
        {
            "id": "sender_ab",
            "name": "Sender ist nicht am Tier",
            "startwert": -2,
            "kosten_falsch_ja": 3,
            "kosten_falsch_nein": 1,
        },
        # Ein kleines Netz: Jede Frage baut auf der davor auf, Sensoren zählen nur, wenn es passt.
        {"id": "sitzt_sofa", "name": "Sitzt jemand auf dem Sofa", "startwert": -1, "mindest_hinweise": 0},
        {"id": "sieht_fern", "name": "Sieht jemand fern", "startwert": -1, "mindest_hinweise": 0},
        {"id": "schlaeft", "name": "Schläft jemand", "startwert": -1, "mindest_hinweise": 0},
    ],
    "hinweise": [
        {
            "id": "radar_belegt",
            "frage": "mensch_raum_a",
            "name": "Radar belegt",
            "quelle": "input_boolean.radar_a",
            "punkte": 3,
            "punkte_nein": -2,
        },
        {
            "id": "kamera_tier",
            "frage": "mensch_raum_a",
            "name": "Kamera sieht ein Tier",
            "quelle": "input_boolean.kamera_a_tier",
            "punkte": -2,
        },
        {"id": "nachts", "frage": "mensch_raum_a", "name": "Nacht", "quelle": "merkmal.nacht", "punkte": -1},
        {
            "id": "licht_hell",
            "frage": "mensch_raum_a",
            "name": "Licht ist hell",
            "quelle": "input_number.helligkeit_a",
            "bedingung": {"art": "zahl_ueber", "wert": 20, "unschaerfe": 4},
            "punkte": 2,
            "punkte_nein": -1,
        },
        {
            "id": "sender_ursache",
            "frage": "sender_ab",
            "name": "Netz hält den Sender für ab",
            "quelle": "schluss.tier_wo",
            "bedingung": {"art": "zustand_nicht", "wert": "on", "attribut": "sender_am_tier"},
            "punkte": 5,
            "punkte_nein": -3,
        },
        {
            "id": "sofa_raum",
            "frage": "sitzt_sofa",
            "name": "Mensch in Raum A",
            "quelle": "schluss.mensch_raum_a",
            "punkte": 1,
            "punkte_nein": -4,
        },
        {
            "id": "sofa_zone",
            "frage": "sitzt_sofa",
            "name": "Zone Sofa belegt",
            "quelle": "input_boolean.zone_sofa_a",
            "punkte": 3,
            "punkte_nein": -2,
            "nur_wenn": [{"name": "Mensch in Raum A", "quelle": "schluss.mensch_raum_a"}],
        },
        {
            "id": "fern_sofa",
            "frage": "sieht_fern",
            "name": "Jemand sitzt auf dem Sofa",
            "quelle": "schluss.sitzt_sofa",
            "punkte": 1,
            "punkte_nein": -3,
        },
        {
            "id": "fern_an",
            "frage": "sieht_fern",
            "name": "Fernseher läuft",
            "quelle": "input_boolean.fernseher",
            "punkte": 3,
            "punkte_nein": -4,
            "nur_wenn": [{"name": "Jemand sitzt auf dem Sofa", "quelle": "schluss.sitzt_sofa"}],
        },
        {
            "id": "schlaf_nacht",
            "frage": "schlaeft",
            "name": "Bett belegt in der Nacht",
            "quelle": "input_boolean.bett",
            "punkte": 4,
            "punkte_nein": -3,
            "gruppe": "bett",
            "nur_wenn": [{"name": "Nacht", "quelle": "merkmal.nacht"}],
        },
        {
            "id": "schlaf_tag",
            "frage": "schlaeft",
            "name": "Bett belegt am Tag",
            "quelle": "input_boolean.bett",
            "punkte": 1.5,
            "punkte_nein": -3,
            "gruppe": "bett",
            "nur_wenn": [
                {
                    "name": "nicht Nacht",
                    "quelle": "merkmal.nacht",
                    "bedingung": {"art": "zustand_ist", "wert": "off"},
                }
            ],
        },
        {
            "id": "schlaf_fern",
            "frage": "schlaeft",
            "name": "Jemand sieht fern",
            "quelle": "schluss.sieht_fern",
            "punkte": -3,
        },
    ],
    "zustaende": [
        {
            "id": "tier_wo",
            "name": "Wo ist das Tier",
            "werte": ["innen", "flur", "weg"],
            "verweildauer_s": 300,
            "mindestdauer_s": 0,
            "wege": {"innen": ["flur"], "flur": ["innen", "weg"], "weg": ["flur"]},
            "tore": [
                {
                    "von": "flur",
                    "nach": "weg",
                    "name": "Tür kürzlich offen",
                    "quelle": "merkmal.tuer_kuerzlich",
                    "faktor_offen": 3,
                },
                {
                    "von": "weg",
                    "nach": "flur",
                    "name": "Tür kürzlich offen",
                    "quelle": "merkmal.tuer_kuerzlich",
                },
            ],
            "ursachen": [{"id": "sender_am_tier", "name": "Sender am Tier", "wechsel_pro_stunde": 0.1}],
            "beobachtungen": [
                {
                    "id": "sender_fern",
                    "name": "Sender außer Reichweite",
                    "quelle": "input_boolean.sender_fern",
                    "wert": "weg",
                    "trifft": 0.95,
                    "sonst": 0.05,
                    "ursache": "sender_am_tier",
                },
                {
                    "id": "radar_innen",
                    "name": "Radar sieht eine Figur mehr",
                    "quelle": "input_boolean.figur_innen",
                    "wert": "innen",
                    "trifft": 0.8,
                    "sonst": 0.05,
                },
                {
                    "id": "kamera_flur",
                    "name": "Kamera Flur sieht ein Tier",
                    "quelle": "input_boolean.kamera_flur_tier",
                    "wert": "flur",
                    "trifft": 0.7,
                    "sonst": 0.02,
                },
            ],
        }
    ],
    "anker": [
        {
            "id": "napf",
            "name": "Futternapf benutzt",
            "quelle": "input_boolean.napf",
            "knoten": "tier_wo",
            "wert": "innen",
        },
        {
            "id": "taste_a",
            "name": "Taste in Raum A",
            "quelle": "input_boolean.taste_a",
            "knoten": "mensch_raum_a",
            "wert": "on",
        },
    ],
}


def lege_an(ordner: Path) -> None:
    (ordner / "custom_components").mkdir(parents=True)
    (ordner / "custom_components" / "homebrain").symlink_to(REPO / "custom_components" / "homebrain")
    (ordner / "configuration.yaml").write_text(KONFIG.strip() + "\n")
    speicher = ordner / ".storage"
    speicher.mkdir()

    def schreibe(name: str, daten: dict, version: int = 1, minor: int = 1) -> None:
        inhalt = {"version": version, "minor_version": minor, "key": name, "data": daten}
        (speicher / name).write_text(json.dumps(inhalt, indent=1, ensure_ascii=False))

    schreibe("onboarding", {"done": ["user", "core_config", "analytics", "integration"]}, version=4)
    schreibe("homebrain.regelwerk", REGELWERK)
    eintrag = {
        "created_at": "2026-01-01T00:00:00+00:00",
        "data": {},
        "disabled_by": None,
        "discovery_keys": {},
        "domain": "homebrain",
        "entry_id": "testinstanzhomebrain0000000001",
        "minor_version": 1,
        "modified_at": "2026-01-01T00:00:00+00:00",
        "options": {},
        "pref_disable_new_entities": False,
        "pref_disable_polling": False,
        "source": "user",
        "subentries": [],
        "title": "HomeBrain",
        "unique_id": None,
        "version": 1,
    }
    schreibe("core.config_entries", {"entries": [eintrag]}, minor=5)
    passwort = secrets.token_urlsafe(9)
    subprocess.run(
        [
            sys.executable,
            "-m",
            "homeassistant",
            "--script",
            "auth",
            "-c",
            str(ordner),
            "add",
            BENUTZER,
            passwort,
        ],
        check=True,
    )
    (ordner / "zugang.txt").write_text(
        f"http://localhost:{PORT}\nBenutzer: {BENUTZER}\nPasswort: {passwort}\n"
    )


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--ordner", default=str(Path.home() / "testinstanz-homebrain"))
    p.add_argument("--neu", action="store_true", help="Ordner leeren und neu anlegen")
    a = p.parse_args()
    ordner = Path(a.ordner).expanduser()
    if REPO in ordner.resolve().parents or ordner.resolve() == REPO:
        sys.exit("Der Ordner der Test-Instanz muss außerhalb des Repos liegen.")
    if a.neu and ordner.exists():
        shutil.rmtree(ordner)
    if not ordner.exists():
        lege_an(ordner)
    print(f"Test-Instanz: http://localhost:{PORT}  (Zugang in {ordner / 'zugang.txt'})")
    subprocess.run([sys.executable, "-m", "homeassistant", "-c", str(ordner)], check=False)


if __name__ == "__main__":
    main()
