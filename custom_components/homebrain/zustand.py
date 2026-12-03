"""Zustandsknoten: mehrere Werte, erlaubte Wege, Tore und verborgene Ursachen.

Ohne Home Assistant. Gerechnet wird als Filter über die Zeit (Vorwärtsschritt
eines verborgenen Markow-Modells): erst „was kann seit dem letzten Mal passiert
sein?“ (Wege, Tore, Verweildauer), dann „was sagen die Beobachtungen?“.

Eine anhaltende Beobachtung ist kein neuer Beweis in jeder Sekunde: Sie zählt
voll, wenn sie sich ändert, und sonst einmal je `takt_s`.

Loslassen: Ein Auslöser (Bedingung wird wahr) löscht die Erinnerung; ohne Zielwert
steht der Knoten dann auf „weiß nicht“. Mit `verfall_s` verblasst sie außerdem
langsam, wenn nichts sie bestätigt.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from itertools import product
import math

from .regelwerk import Zustand

Lage = tuple[str, tuple[bool, ...]]  # (Wert, Ursachen ja/nein)
MAX_TEILSCHRITTE = 20


@dataclass
class ZustandFilter:
    """Wahrscheinlichkeit je (Wert, Ursachen) eines Zustandsknotens."""

    z: Zustand
    p: dict[Lage, float] = field(default_factory=dict)
    zeit: datetime | None = None
    letzte: dict[str, float | None] = field(default_factory=dict)
    gruende: dict[str, dict[str, float]] = field(default_factory=dict)  # Wert → Beobachtung → Gewicht
    letzte_los: dict[str, bool | None] = field(default_factory=dict)
    losgelassen: tuple[str, datetime] | None = None  # (Name des Auslösers, wann)

    def __post_init__(self) -> None:
        if not self.p:
            self.zuruecksetzen()

    def _ursachen_anteile(self) -> dict[tuple[bool, ...], float]:
        aus: dict[tuple[bool, ...], float] = {}
        for (_w, u), v in self.p.items():
            aus[u] = aus.get(u, 0.0) + v
        return aus

    def vergessen(self, behalten: float = 0.0) -> None:
        """Erinnerung an den Wert loslassen (behalten = Anteil, der bleibt).

        Was über die verborgenen Ursachen bekannt ist, bleibt erhalten.
        """
        ursachen = self._ursachen_anteile()
        gleich = 1.0 / len(self.z.werte)
        for lage, v in self.p.items():
            self.p[lage] = behalten * v + (1.0 - behalten) * gleich * ursachen[lage[1]]
        self._normieren()

    def zuruecksetzen(self) -> None:
        z = self.z
        self.p = {}
        for w in z.werte:
            for u in product((True, False), repeat=len(z.ursachen)):
                anteil = 1.0 / len(z.werte)
                for ur, ja in zip(z.ursachen, u, strict=True):
                    anteil *= ur.anfangs if ja else 1.0 - ur.anfangs
                self.p[(w, u)] = anteil

    # --- lesen -------------------------------------------------------------------

    def anteile(self) -> dict[str, float]:
        aus = dict.fromkeys(self.z.werte, 0.0)
        for (w, _u), v in self.p.items():
            aus[w] += v
        return aus

    def ursache(self, ursache_id: str) -> float | None:
        ids = [u.id for u in self.z.ursachen]
        if ursache_id not in ids:
            return None
        i = ids.index(ursache_id)
        return sum(v for (_w, u), v in self.p.items() if u[i])

    # --- rechnen -----------------------------------------------------------------

    def _wege(self, von: str, tore: dict[tuple[str, str], bool | None]) -> dict[str, float]:
        """Gewicht je erlaubtem Ziel von `von` aus (Tore öffnen, sperren oder verstärken)."""
        z = self.z
        ziele = z.wege.get(von, [w for w in z.werte if w != von])
        gewichte = dict.fromkeys(ziele, 1.0)
        for t in z.tore:
            if t.von != von:
                continue
            offen = tore.get((t.von, t.nach))
            if offen is None:
                continue  # weiß nicht: Tor zählt nicht
            gewichte[t.nach] = t.faktor_offen if offen else t.faktor_zu
        return {n: g for n, g in gewichte.items() if g > 0}

    def _weiter(self, dt: float, tore: dict[tuple[str, str], bool | None]) -> None:
        """Was kann in dt Sekunden passiert sein?"""
        z = self.z
        bleiben = math.exp(-dt / z.verweildauer_s)
        kippen = [0.5 * (1.0 - math.exp(-2.0 * u.wechsel_pro_stunde * dt / 3600.0)) for u in z.ursachen]
        wege = {w: self._wege(w, tore) for w in z.werte}
        neu = dict.fromkeys(self.p, 0.0)
        for (von, u), masse in self.p.items():
            if masse <= 0:
                continue
            ziele = wege[von]
            summe = sum(ziele.values())
            orte = {von: bleiben if summe else 1.0}
            for nach, g in ziele.items():
                orte[nach] = orte.get(nach, 0.0) + (1.0 - bleiben) * g / summe
            for u2 in product((True, False), repeat=len(u)):
                pu = 1.0
                for alt, jetzt_, k in zip(u, u2, kippen, strict=True):
                    pu *= k if alt != jetzt_ else 1.0 - k
                for nach, po in orte.items():
                    neu[(nach, u2)] += masse * po * pu
        self.p = neu

    def schritt(
        self,
        jetzt: datetime,
        tore: dict[tuple[str, str], bool | None],
        beobachtungen: dict[str, float | None],
        gewohnheiten: list[tuple[str, float, float]] | None = None,
        loslassen: dict[str, bool | None] | None = None,
    ) -> None:
        """Zeit vergehen lassen, Erinnerung loslassen, Beobachtungen einrechnen.

        `beobachtungen`: Kennung → wie sicher die Quelle zutrifft (0-1, None = weiß nicht).
        `gewohnheiten`: (Wert, Wahrscheinlichkeit zu dieser Stunde, Gewicht).
        `loslassen`: Kennung → trifft der Auslöser zu? Gezählt wird nur der Wechsel zu „ja“.
        """
        z = self.z
        dt = 0.0 if self.zeit is None else max(0.0, (jetzt - self.zeit).total_seconds())
        if dt > 0:
            teile = min(MAX_TEILSCHRITTE, max(1, math.ceil(dt / z.takt_s)))
            for _ in range(teile):
                self._weiter(dt / teile, tore)
            if z.verfall_s > 0:
                self.vergessen(math.exp(-dt / z.verfall_s))
        self._loslassen(jetzt, loslassen or {})
        anteil_takt = 1.0 if self.zeit is None else min(dt / z.takt_s, 1.0)
        ids = [u.id for u in z.ursachen]
        self.gruende = {w: {} for w in z.werte}
        for bo in z.beobachtungen:
            wert = beobachtungen.get(bo.id)
            if not bo.aktiv or wert is None:
                self.letzte[bo.id] = wert
                continue
            staerke = 1.0 if self.letzte.get(bo.id) != wert else anteil_takt
            self.letzte[bo.id] = wert
            ui = ids.index(bo.ursache) if bo.ursache in ids else None
            passt = wert * bo.trifft + (1.0 - wert) * (1.0 - bo.trifft)
            fremd = wert * bo.sonst + (1.0 - wert) * (1.0 - bo.sonst)
            for w in z.werte:  # für die Begründung: spricht die Beobachtung für diesen Wert?
                self.gruende[w][bo.name] = math.log(
                    (passt if w == bo.wert else fremd) / (fremd if w == bo.wert else passt)
                )
            if staerke <= 0:
                continue
            for lage in self.p:
                w, u = lage
                # Trifft die Ursache nicht zu, sagt die Quelle nichts über den Zustand.
                taub = ui is not None and not u[ui]
                faktor = 0.5 if taub else (passt if w == bo.wert else fremd)
                self.p[lage] *= faktor**staerke
        for wert_g, p_g, gewicht in gewohnheiten or []:
            p_g = min(max(p_g, 0.02), 0.98)
            for lage in self.p:
                self.p[lage] *= (p_g if lage[0] == wert_g else 1.0 - p_g) ** (gewicht * anteil_takt)
        self._normieren()
        self.zeit = jetzt

    def _loslassen(self, jetzt: datetime, loslassen: dict[str, bool | None]) -> None:
        for lo in self.z.loslassen:
            if lo.id not in loslassen:
                continue
            jetzt_wahr = loslassen[lo.id]
            war = self.letzte_los.get(lo.id)
            self.letzte_los[lo.id] = jetzt_wahr
            if jetzt_wahr is not True or war is True:
                continue
            if lo.nach:
                self.bestaetige(lo.nach, 0.9)
            else:
                self.vergessen()
            self.losgelassen = (lo.name, jetzt)

    def bestaetige(self, wert: str, sicherheit: float = 0.97) -> None:
        """Ein sicherer Moment: der Zustand ist jetzt `wert`."""
        if wert not in self.z.werte:
            return
        # Kein weiterer Hinweis, sondern die Wahrheit: Der Wert bekommt `sicherheit`, der Rest
        # teilt sich den Rest. Was über die Ursachen bekannt ist, bleibt erhalten.
        ursachen = self._ursachen_anteile()
        drin = sum(v for (w, _u), v in self.p.items() if w == wert)
        andere = len(self.z.werte) - 1
        for lage, v in self.p.items():
            w, u = lage
            if w == wert:
                self.p[lage] = sicherheit * (v / drin if drin > 1e-9 else ursachen[u])
            else:
                rest = v / (1.0 - drin) if 1.0 - drin > 1e-9 else ursachen[u] / andere
                self.p[lage] = (1.0 - sicherheit) * rest
        self._normieren()

    def _normieren(self) -> None:
        summe = sum(self.p.values())
        if summe <= 0 or not math.isfinite(summe):
            self.zuruecksetzen()  # alle Wege gesperrt und Beweis dagegen: neu anfangen
            return
        for lage in self.p:
            self.p[lage] /= summe

    def grund_unbekannt(self) -> str:
        if self.losgelassen:
            name, wann = self.losgelassen
            return f"Losgelassen: {name} ({wann:%H:%M} UTC)"
        return "Kein Wert liegt deutlich vorn"

    def grund(self, wert: str) -> str:
        teile = sorted(self.gruende.get(wert, {}).items(), key=lambda kv: -kv[1])
        return ", ".join(f"{n} ({g:+.1f})" for n, g in teile[:3] if g > 0.05)
