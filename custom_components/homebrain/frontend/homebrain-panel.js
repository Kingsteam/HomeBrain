/* HomeBrain-Panel. Eine Datei, kein Build, keine Abhängigkeiten.
   Die Ansichten sind reine Funktionen (Daten D, Bedienzustand U) → HTML; das Element verdrahtet sie
   mit den WebSocket-Befehlen von Home Assistant. */
'use strict';

/* ---------- Hilfen ---------- */
const esc = (s) => String(s === null || s === undefined ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const r1 = (n) => Math.round(n * 10) / 10;
const zz = (n) => (typeof n === 'number' && isFinite(n) ? r1(n).toLocaleString('de-AT', { maximumFractionDigits: 1 }) : '–');
const pkt = (n) => { n = r1(Number(n) || 0); return (n > 0 ? '+' : n < 0 ? '−' : '') + zz(Math.abs(n)); };
const proz = (anteil) => (typeof anteil === 'number' ? Math.round(anteil * 100) + ' %' : '–');
const klon = (v) => (v === undefined ? undefined : JSON.parse(JSON.stringify(v)));
const zeit = (iso) => { const d = new Date(iso); return isNaN(d) ? esc(iso || '') : d.toLocaleString('de-AT', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }); };
const dauer = (s) => { if (typeof s !== 'number') return '–'; if (s < 90) return Math.round(s) + ' s'; if (s < 5400) return Math.round(s / 60) + ' min'; if (s < 172800) return zz(s / 3600) + ' h'; return zz(s / 86400) + ' Tage'; };
const EIGEN = ['binary_sensor.homebrain_', 'sensor.homebrain_'];
const ANTW = { on: 'Ja', off: 'Nein', true: 'Ja', false: 'Nein', weg: 'weg', unbekannt: 'unbekannt', unknown: 'weiß nicht' };

/* ---------- Modell aus dem Regelwerk ---------- */
function modell(netz) {
  const rw = (netz && netz.regelwerk) || {};
  const L = (k) => rw[k] || [];
  const art = {};
  L('fragen').forEach((f) => (art[f.id] = 'frage'));
  L('ortsfragen').forEach((o) => (art[o.id] = 'ortsfrage'));
  L('zustaende').forEach((z) => (art[z.id] = 'zustand'));
  const namen = {};
  [...L('fragen'), ...L('ortsfragen'), ...L('zustaende'), ...L('merkmale'), ...L('raeume')].forEach((e) => (namen[e.id] = e.name || e.id));
  return { rw, L, art, namen, knoten: (id) => [...L('fragen'), ...L('ortsfragen'), ...L('zustaende')].find((e) => e.id === id) };
}
function wertText(M, w) { const t = String(w); return ANTW[t] || M.namen[t] || t; }
function werteVon(M, id) {
  const a = M.art[id];
  if (a === 'frage') return ['on', 'off'];
  if (a === 'ortsfrage') return [...M.L('raeume').map((r) => r.id), 'weg'];
  if (a === 'zustand') return (M.knoten(id).werte || []).slice();
  return [];
}
function antwortText(M, id, a) {
  if (!a) return { text: '–', sicher: null };
  if (M.art[id] === 'ortsfrage') return { text: a.raum_name || wertText(M, a.antwort), sicher: a.sicherheit };
  return { text: wertText(M, a.antwort), sicher: a.sicherheit };
}
/* Wohin zeigt eine Quelle? Entität, Merkmal oder anderer Knoten. */
function ziel(q) {
  q = String(q || '');
  if (q.startsWith('merkmal.')) return 'm:' + q.slice(8);
  if (q.startsWith('schluss.')) return 'k:' + q.slice(8);
  for (const e of EIGEN) if (q.startsWith(e)) return 'k:' + q.slice(e.length);
  return q ? 'q:' + q : null;
}
function kanten(M) {
  const k = [];
  const neu = (von, nach, typ, label, extra) => { const v = ziel(von); if (v) k.push(Object.assign({ id: typ + ':' + k.length, von: v, nach, typ, label: label || '' }, extra || {})); };
  M.L('hinweise').forEach((h) => {
    const nw = (h.nur_wenn || []).map((b) => nwText(M, b)).join(' und ');
    neu(h.quelle, 'k:' + h.frage, 'hinweis', `${pkt(h.punkte)} / ${pkt(h.punkte_nein)}`, { hid: h.id, gruppe: h.gruppe, aus: h.aktiv === false, p: Math.abs(h.punkte) >= Math.abs(h.punkte_nein || 0) ? h.punkte : -(h.punkte_nein || 0), nw });
    (h.nur_wenn || []).forEach((b) => { const bd = b.bedingung || {}, nicht = (String(bd.wert) === 'off') !== (bd.art === 'zustand_nicht'); neu(b.quelle, 'k:' + h.frage, 'nurwenn', nicht ? 'nur wenn nicht' : 'nur wenn', { hid: h.id, aus: h.aktiv === false }); });
  });
  M.L('orthinweise').forEach((h) => neu(h.quelle, 'k:' + h.ortsfrage, 'orthinweis', `${pkt(h.punkte)} ${wertText(M, h.raum)}`, { hid: h.id, gruppe: h.gruppe, aus: h.aktiv === false, p: h.punkte }));
  M.L('ortsfragen').forEach((o) => (o.ausschluss || []).forEach((a) => neu('schluss.' + a, 'k:' + o.id, 'ausschluss', 'ist schon dort')));
  M.L('ortsfragen').forEach((o) => (o.weg || []).forEach((b) => neu(b.quelle, 'k:' + o.id, 'weg', b.punkte === null || b.punkte === undefined ? 'weg' : pkt(b.punkte) + ' weg', { p: b.punkte === null || b.punkte === undefined ? -3 : -Math.abs(b.punkte) })));
  M.L('merkmale').forEach((m) => {
    if (m.art === 'uhrzeit') return;
    const teile = m.art === 'mindestens' || m.art === 'folge' ? m.teile || [] : [{ quelle: m.quelle }];
    [...teile, ...(m.ohne || [])].forEach((t) => neu(t.quelle, 'm:' + m.id, 'eingang'));
  });
  M.L('zustaende').forEach((z) => {
    (z.tore || []).forEach((t) => neu(t.quelle, 'k:' + z.id, 'tor', 'Tor'));
    (z.beobachtungen || []).forEach((b) => neu(b.quelle, 'k:' + z.id, 'beobachtung', `${Math.round(b.trifft * 100)} / ${Math.round(b.sonst * 100)} %`, { bid: b.id, aus: b.aktiv === false, p: Math.log(Math.max(0.001, b.trifft) / Math.max(0.001, b.sonst)) }));
    (z.loslassen || []).forEach((x) => neu(x.quelle, 'k:' + z.id, 'loslassen', x.nach ? 'lässt los: ' + wertText(M, x.nach) : 'lässt los', { aus: x.aktiv === false, p: -1 }));
  });
  M.L('anker').forEach((a) => neu(a.quelle, 'k:' + a.knoten, 'anker', 'sicher', { p: 6 }));
  return k;
}

/* ---------- Bausteine ---------- */
const leer = (t) => `<p class="leer">${esc(t)}</p>`;
const marke = (kl, t) => `<span class="marke ${kl}">${esc(t)}</span>`;
function balken(b, max) { const w = Math.min(50, (Math.abs(b) / (max || 10)) * 50); return `<span class="balken"><i class="${b < 0 ? 'neg' : 'pos'}" style="width:${w}%"></i></span>`; }
function zeile(titel, sub, b, aus) { return `<div class="bz${aus ? ' aus' : ''}"><div class="bz-t"><span>${esc(titel)}</span>${sub ? `<small>${esc(sub)}</small>` : ''}</div>${balken(b)}<span class="bz-p">${pkt(b)}</span></div>`; }
function anteilZeile(titel, p) { return `<div class="bz"><div class="bz-t"><span>${esc(titel)}</span></div><span class="balken ganz"><i class="pos" style="width:${Math.max(0, Math.min(100, p))}%"></i></span><span class="bz-p">${Math.round(p)} %</span></div>`; }
function urteilMarke(u) {
  const gut = ['trägt', 'nötig', 'besser', 'ruhiger', 'beruhigt'], schlecht = ['schadet', 'schlechter', 'unruhiger', 'macht unruhig'], warn = ['stumm', 'unsicher', 'selten', 'entbehrlich'];
  return marke(gut.includes(u) ? 'gut' : schlecht.includes(u) ? 'schlecht' : warn.includes(u) ? 'warn' : 'neutral', u || '–');
}
function vergleichTabelle(M, vgl, nur) {
  const ids = Object.keys(vgl || {}).filter((k) => !nur || k === nur);
  if (!ids.length) return leer('Der Nachrechner hat für diesen Knoten nichts geliefert.');
  const z = (v, f, e) => (v ? `${f(v)}${e || ''}` : '–');
  return `<div class="rollen"><table><thead><tr><th>Knoten</th><th class="r">Treffer jetzt</th><th class="r">Entwurf</th><th class="r">Wechsel/Tag jetzt</th><th class="r">Entwurf</th><th class="r">Anders</th><th>Urteil</th></tr></thead><tbody>${ids.map((k) => {
    const v = vgl[k], a = v.alt, n = v.neu;
    return `<tr><td>${esc(M.namen[k] || k)}</td><td class="r">${z(a, (x) => `${x.treffer} von ${x.pruefpunkte}`)}</td><td class="r">${z(n, (x) => `${x.treffer} von ${x.pruefpunkte}`)}</td><td class="r">${z(a, (x) => zz(x.wechsel_pro_tag))}</td><td class="r">${z(n, (x) => zz(x.wechsel_pro_tag))}</td><td class="r">${proz(v.anders_anteil)}</td><td>${v.urteil ? urteilMarke(v.urteil) : marke('neutral', a ? 'entfällt' : 'neu')}${!a && n && n.zeitanteile ? ` <span class="klein">${esc(Object.entries(n.zeitanteile).map(([w, x]) => wertText(M, w) + ' ' + proz(x)).join(', '))} der Zeit</span>` : ''}</td></tr>`;
  }).join('')}</tbody></table></div>`;
}

/* ---------- Ansicht: Antworten ---------- */
function warum(M, id, a) {
  const art = M.art[id];
  let h = '';
  if (art === 'frage') {
    const f = M.knoten(id);
    h += zeile('Grundannahme', 'ohne jeden Hinweis', f.startwert || 0);
    (a.hinweise || []).forEach((b) => { h += zeile(b.name, b.trifft_zu === null || b.trifft_zu === undefined ? 'weiß nicht, zählt nicht' : b.trifft_zu ? 'trifft zu' : 'trifft nicht zu', b.punkte || 0, b.trifft_zu === null || b.trifft_zu === undefined); });
    h += `<div class="summe">Ergibt <b>${esc(a.wahrscheinlichkeit)} %</b> für Ja.${a.daten_ok === false ? ' Zu wenige Quellen sind verfügbar.' : ''}</div>`;
  } else {
    (a.kandidaten || []).forEach((k) => { h += anteilZeile(k.name || wertText(M, k.raum), k.prozent || 0); });
    if (a.grund) h += `<div class="summe">Grund: ${esc(a.grund)}</div>`;
    const u = a.ursachen || {};
    const z = art === 'zustand' ? M.knoten(id) : null;
    Object.keys(u).forEach((uid) => { const n = z && (z.ursachen || []).find((x) => x.id === uid); h += anteilZeile('Verborgene Ursache: ' + ((n && n.name) || uid), u[uid]); });
    if (a.rueckmeldungen) h += `<div class="klein">${esc(a.treffer)} von ${esc(a.rueckmeldungen)} Prüfpunkten richtig.</div>`;
  }
  return h;
}
function vAntworten(D, U) {
  const M = modell(D.netz), A = (D.netz && D.netz.antworten) || {}, ids = Object.keys(A);
  if (!ids.length) return `<section class="karte">${leer('Noch keine Antworten. Unter „KI-Dialog“ lässt sich ein Anfang finden.')}</section>`;
  const massiv = auffListe(D, true);
  const banner = massiv ? `<section class="karte"><header><h2>Auffällig</h2><small><button class="k leise" data-a="reiter" data-id="auffaellig">Alles ansehen</button></small></header>${massiv}</section>` : '';
  const zeilen = ids.map((id) => {
    const a = A[id] || {}, t = antwortText(M, id, a), auf = U.offen.has(id);
    let rueck = '';
    if (U.rueck === id) {
      const akt = String(a.antwort === true ? 'on' : a.antwort === false ? 'off' : a.antwort);
      const wahl = werteVon(M, id).filter((w) => w !== akt);
      rueck = `<div class="rueck"><span>Richtig wäre:</span>${wahl.map((w) => `<button class="k" data-a="melden" data-id="${esc(id)}" data-wert="${esc(w)}">${esc(wertText(M, w))}</button>`).join('')}<button class="k leise" data-a="rueck" data-id="${esc(id)}">Abbrechen</button></div>`;
    }
    return `<li class="antw"><div class="antw-kopf">
      <div class="antw-frage"><b>${esc(a.name || id)}</b><code>${esc(id)}</code></div>
      <div class="antw-wert"><span class="wert">${esc(t.text)}</span><span class="sicher"><span class="mess"><i style="width:${Number(t.sicher) || 0}%"></i></span>${t.sicher === null || t.sicher === undefined ? '' : esc(t.sicher) + ' % sicher'}</span></div>
      <div class="antw-seit">${a.seit ? 'seit ' + zeit(a.seit) : ''}</div>
      <div class="knoepfe"><button class="k" data-a="warum" data-id="${esc(id)}" aria-expanded="${auf}">Warum?</button><button class="k leise" data-a="rueck" data-id="${esc(id)}">Stimmt nicht</button></div>
    </div>${rueck}${auf ? `<div class="warum">${warum(M, id, a)}<div class="knoepfe"><button class="k leise" data-a="wahl" data-typ="knoten" data-id="${esc(id)}">Im Netz zeigen</button></div></div>` : ''}</li>`;
  }).join('');
  return `<div class="stapel">${banner}<section class="karte"><header><h2>Antworten</h2><small>${ids.length} Antworten</small></header><ul class="antw-liste">${zeilen}</ul></section>
    <div class="legende"><span><i style="background:var(--hb-akzent)"></i>Punkte dafür</span><span><i style="background:var(--hb-gegen)"></i>Punkte dagegen</span><span>0 Punkte sind 50 %, +3 sind 95 %, −3 sind 5 %.</span></div></div>`;
}

/* ---------- Ansicht: Netz ---------- */
/* Echte Netzgrafik: Knoten sind Fragen, Ortsfragen, Zustände und Merkmale. Linien gibt es nur von Knoten zu Knoten.
   Sensoren sitzen als Punkte im Knoten, statt dass jede Leitung einzeln gezogen wird. */
function nwText(M, b) {
  const z = ziel(b.quelle) || '', id = z.slice(2), bd = b.bedingung || { art: 'zustand_ist', wert: 'on' };
  const wer = z.startsWith('q:') ? b.name || id : '„' + (M.namen[id] || id) + '“';
  if (bd.art === 'zahl_ueber' || bd.art === 'zahl_unter') return `${wer} ${bd.art === 'zahl_ueber' ? 'über' : 'unter'} ${bd.wert}${z.startsWith('k:') ? ' %' : ''}`;
  const w = String(bd.wert), ist = bd.art !== 'zustand_nicht';
  if (w === 'on' || w === 'off') return `${wer} ${(w === 'on') === ist ? 'zutrifft' : 'nicht zutrifft'}`;
  return `${wer} ${ist ? 'ist' : 'ist nicht'} ${wertText(M, w)}`;
}
/* Alle Knoten, die (auch über Umwege) auf einem Knoten aufbauen: Dorthin darf er nicht zurückverweisen. */
function nachfolger(K, id) {
  const aus = new Set([id]);
  for (let neu = true; neu;) { neu = false; K.forEach((k) => { if (aus.has(k.von) && !aus.has(k.nach)) { aus.add(k.nach); neu = true; } }); }
  return aus;
}
function netzGraf(D, M, K) {
  const A = (D.netz && D.netz.antworten) || {}, MZ = (D.netz && D.netz.merkmale) || {}, Q = (D.netz && D.netz.quellen) || {};
  const kn = {}, liste = [];
  const neu = (o) => { o.punkte = []; kn[o.id] = o; liste.push(o); };
  M.L('merkmale').forEach((m) => { const s = MZ[m.id] || {}; neu({ id: 'm:' + m.id, typ: 'merkmal', kl: 'merkmal', wid: m.id, name: m.name || m.id, st: s.antwort === 'on' ? 'trifft zu' : s.antwort === 'off' ? 'trifft nicht zu' : m.aktiv === false ? 'abgeschaltet' : 'weiß nicht', z: s.antwort === 'on' ? 'ja' : '' }); });
  [...M.L('fragen'), ...M.L('ortsfragen'), ...M.L('zustaende')].forEach((e) => {
    const a = A[e.id], t = antwortText(M, e.id, a), frage = M.art[e.id] === 'frage';
    neu({ id: 'k:' + e.id, typ: 'knoten', kl: M.art[e.id], wid: e.id, name: e.name || e.id, st: a ? (frage ? `${t.text}, ${a.wahrscheinlichkeit} % für Ja` : a.antwort === 'unbekannt' ? 'weiß nicht' + (String(a.grund || '').startsWith('Losgelassen') ? ', losgelassen' : '') : `${t.text}, ${t.sicher} % sicher`) : D.vorschau ? 'neu, noch ohne Antwort' : 'abgeschaltet', z: a && (!frage || t.text === 'Ja') ? 'ja' : '' });
  });
  const li = [];
  K.forEach((k) => {
    const o = kn[k.nach];
    if (!o) return;
    if (k.von.startsWith('q:')) {
      if (k.typ === 'nurwenn') return;
      const e = k.von.slice(2), q = Q[e], live = k.hid && ((A[o.wid] || {}).hinweise || []).find((b) => b.id === k.hid);
      let cls = q ? 'null' : 'unb', was = q ? 'Zustand ' + q.zustand : 'nicht vorhanden';
      if (k.aus) { cls = 'aus'; was = 'abgeschaltet'; }
      else if (live) {
        if (live.ruht) { cls = 'ruht'; was = 'ruht, die Voraussetzung trifft nicht zu'; }
        else if (live.trifft_zu === null || live.trifft_zu === undefined) { cls = 'unb'; was = 'weiß nicht'; }
        else { cls = live.punkte > 0 ? 'pos' : live.punkte < 0 ? 'neg' : 'null'; was = `${live.trifft_zu ? 'trifft zu' : 'trifft nicht zu'}, gibt gerade ${pkt(live.punkte)}`; }
      }
      o.punkte.push({ k, e, cls, titel: `${(q && q.name) || e}: ${was}${k.label ? ' (Gewicht ' + k.label + ')' : ''}${k.nw ? ', nur wenn ' + k.nw : ''}` });
      return;
    }
    if (!kn[k.von] || k.von === k.nach) return;
    if (k.typ === 'nurwenn') { const alt = li.find((x) => x.typ === 'nurwenn' && x.von === k.von && x.nach === k.nach); if (alt) { alt.n++; if (alt.label !== k.label) alt.label = 'nur wenn / wenn nicht'; return; } li.push(Object.assign({}, k, { n: 1 })); return; }
    li.push(k);
  });
  /* Stufe = längster Weg von einem Knoten ohne Vorgänger. */
  const vor = {}; li.forEach((k) => (vor[k.nach] = vor[k.nach] || []).push(k.von));
  const stufen = {}, stufe = (id, weg) => { if (stufen[id] !== undefined) return stufen[id]; if (weg.has(id)) return 0; weg.add(id); const s = (vor[id] || []).reduce((m, v) => Math.max(m, stufe(v, weg) + 1), 0); weg.delete(id); return (stufen[id] = s); };
  liste.forEach((o) => { o.stufe = stufe(o.id, new Set()); o.frei = !li.some((k) => k.von === o.id || k.nach === o.id); });
  return { kn, liste, li };
}
/* Das Netz als zoombarer Graf. Graphviz (dot) ordnet die Knoten in Stufen und führt die Linien als Kurven um die Kästen herum;
   vNetz liefert nur den Rahmen mit Leiste und Legende, das Element legt das Bild danach in den Platzhalter (siehe _netzBau).
   Darstellungsmodell: Die Farbe eines Kastens sagt seine Art (Frage, Ort, Gedächtnis, Merkmal), kräftig gefüllt heißt „gerade Ja“
   bzw. „sicher“. Linien: grün stützt, orange spricht dagegen; je dicker, desto mehr Gewicht; blass, wenn sie gerade nichts gibt.
   Sensoren: Die Form sagt die Art (Bewegung, Tür …), die Füllung, was sie gerade gibt. Farben kommen über CSS-Klassen aus dem Thema. */
const LIB = '/homebrain_frontend/lib/';
const GV_DATEI = 'graphviz-1.30.0.js';
const NZ_ARTEN = [['frage', 'Fragen'], ['ortsfrage', 'Orte'], ['zustand', 'Gedächtnis'], ['merkmal', 'Merkmale'], ['sensor', 'Sensoren']];
/* Sensorarten: Name, Form in Graphviz, Zeichen für Bündel und Legende. */
const SENSOR_ARTEN = {
  bewegung: ['Bewegung, Anwesenheit', 'circle', '●'],
  belegung: ['Platz oder Bett belegt', 'box', '■'],
  tuer: ['Tür, Fenster, Schloss', 'diamond', '◆'],
  person: ['Person, Tracker', 'invtriangle', '▼'],
  messwert: ['Messwert', 'triangle', '▲'],
  schalter: ['Schalter, Helfer', 'star', '★'],
  sonst: ['Sonstige', 'doublecircle', '◎'],
};
function sensorArt(e, q) {
  const dom = String(e).split('.')[0], k = String((q && q.klasse) || ''), n = String((q && q.name) || e).toLowerCase();
  if (dom === 'person' || dom === 'device_tracker') return 'person';
  if (['sensor', 'number', 'input_number'].includes(dom)) return 'messwert';
  if (dom === 'lock' || /^(door|window|opening|garage_door|lock)$/.test(k) || /tür|tuer|fenster|schloss/.test(n)) return 'tuer';
  if (/belegt|bett|liegeplatz|sitz|korb/.test(n) || k === 'pressure') return 'belegung';
  if (/^(motion|occupancy|presence|moving)$/.test(k) || /bewegung|anwesenheit|präsenz|praesenz/.test(n)) return 'bewegung';
  if (['input_boolean', 'input_select', 'switch', 'light', 'media_player', 'schedule', 'timer'].includes(dom)) return 'schalter';
  return 'sonst';
}
/* Linienbreite aus dem Gewicht (Punkte; 3 Punkte sind schon 95 %). */
const nzBreite = (p) => (p === undefined || p === null || Number.isNaN(p) ? 1.2 : 0.7 + Math.min(4.8, Math.abs(p) * 0.6));
let gvLaden = null;
function ladeGv() {
  gvLaden = gvLaden || import(LIB + GV_DATEI).then((m) => m.Graphviz.load()).catch((err) => { gvLaden = null; throw err; });
  return gvLaden;
}
function netzD(D, U) { return U.vorschau ? { ...D, vorschau: true, netz: { ...D.netz, regelwerk: U.vorschau } } : D; }
const nzZust = (U) => (U.netz = U.netz || { suche: '', aus: [], einzeln: false, auf: [], richtung: 'LR', fokus: false, pfad: [] });
/* Den bisherigen Knoten auf den Weg legen, damit „Zurück“ ihn wiederfindet. */
function nzSchritt(U) { const N = nzZust(U), w = U.wahl; if (w && w.typ !== 'kante') N.pfad = [...(N.pfad || []), { typ: w.typ, id: w.id }].slice(-30); }
/* Alles, was ein Knoten (auch über Umwege) braucht und was auf ihm aufbaut. */
function umfeld(li, id) {
  const ein = new Set([id]), aus = new Set([id]);
  for (let neu = true; neu;) { neu = false; li.forEach((k) => { if (ein.has(k.nach) && !ein.has(k.von)) { ein.add(k.von); neu = true; } if (aus.has(k.von) && !aus.has(k.nach)) { aus.add(k.nach); neu = true; } }); }
  return new Set([...ein, ...aus]);
}
function netzElemente(D, U) {
  const N = nzZust(U), DD = netzD(D, U), M = modell(DD.netz), K = kanten(M), { liste, li } = netzGraf(DD, M, K), Q = (DD.netz && DD.netz.quellen) || {}, A = (DD.netz && DD.netz.antworten) || {};
  const aus = new Set(N.aus), w = U.vorschau ? null : U.wahl;
  let sicht = liste.filter((o) => !aus.has(o.kl));
  if (N.fokus && w && (w.typ === 'knoten' || w.typ === 'merkmal')) { const f = umfeld(li, (w.typ === 'merkmal' ? 'm:' : 'k:') + w.id); sicht = sicht.filter((o) => f.has(o.id)); }
  const da = new Set(sicht.map((o) => o.id)), els = [], sensorDa = new Map(), arten = new Set(), RANG = ['pos', 'neg', 'unb', 'ruht', 'null', 'aus'];
  sicht.forEach((o) => {
    const unb = /^weiß nicht|^neu,/.test(o.st), ab = o.st === 'abgeschaltet';
    els.push({ group: 'nodes', data: { id: o.id, typ: o.typ, wid: o.wid, art: o.kl, label: o.name + '\n' + o.st, info: `${o.name}: ${o.st}`, such: o.name + ' ' + o.wid }, classes: `kn ${o.kl}${o.z ? ' ja' : ''}${unb ? ' unb' : ''}${ab ? ' aus' : ''}` });
  });
  li.forEach((k) => {
    if (!da.has(k.von) || !da.has(k.nach)) return;
    const text = k.typ === 'nurwenn' ? k.label + (k.n > 1 ? ` (${k.n})` : '') : k.label || (k.typ === 'eingang' ? '' : k.typ === 'tor' ? 'Tor' : '');
    /* Gibt die Kante gerade Punkte? Dann kräftig, sonst blass. */
    const live = k.hid && ((A[k.nach.slice(2)] || {}).hinweise || []).find((b) => b.id === k.hid);
    const jetzt = live ? (live.ruht || !live.punkte ? ' still' : ' wirkt') : '';
    const was = live ? (live.ruht ? ', ruht gerade' : live.punkte ? `, gibt gerade ${pkt(live.punkte)}` : ', gibt gerade nichts') : '';
    els.push({ group: 'edges', data: { id: 'e:' + k.id, source: k.von, target: k.nach, label: text, hid: k.hid || '', typ: k.typ, breite: nzBreite(k.p), info: text ? `Verbindung: ${text}${was}` : '' }, classes: `ka ${k.typ}${k.p < 0 ? ' neg' : k.p > 0 ? ' pos' : ''}${k.aus ? ' aus' : ''}${jetzt}` });
  });
  if (!aus.has('sensor')) sicht.forEach((o) => {
    if (!o.punkte.length) return;
    o.punkte.forEach((p) => { p.art = sensorArt(p.e, Q[p.e]); arten.add(p.art); });
    if (N.einzeln || N.auf.includes(o.id)) {
      o.punkte.forEach((p, i) => {
        const sid = 's:' + p.e, name = (Q[p.e] && Q[p.e].name) || p.e;
        /* Ein Sensor für mehrere Knoten steht nur einmal da; seine Füllung zeigt das Stärkste, was er gerade gibt. */
        const alt = sensorDa.get(sid), kl = (c) => `sensor ${p.art} ${c}`;
        if (!alt) { const n = { group: 'nodes', data: { id: sid, typ: 'sensor', e: p.e, art: p.art, hid: p.k.hid || '', label: name, info: `${SENSOR_ARTEN[p.art][0]}: ${p.titel}`, such: name + ' ' + p.e, cls: p.cls }, classes: kl(p.cls) }; sensorDa.set(sid, n); els.push(n); }
        else if (RANG.indexOf(p.cls) < RANG.indexOf(alt.data.cls)) { alt.data.cls = p.cls; alt.classes = kl(p.cls); alt.data.info += '; ' + p.titel; }
        else alt.data.info += '; ' + p.titel;
        const wirkt = p.cls === 'pos' || p.cls === 'neg' ? ' wirkt' : ' still';
        els.push({ group: 'edges', data: { id: `se:${o.id}:${i}`, source: sid, target: o.id, label: p.k.label || '', hid: p.k.hid || '', typ: 'sensor', breite: nzBreite(p.k.p), info: p.titel }, classes: `sk ${p.cls}${p.k.typ === 'loslassen' ? ' loslassen' : ''}${wirkt}` });
      });
    } else {
      const n = (c) => o.punkte.filter((p) => p.cls === c).length, teile = [n('pos') && `${n('pos')} dafür`, n('neg') && `${n('neg')} dagegen`].filter(Boolean).join(', ');
      const zeichen = Object.keys(SENSOR_ARTEN).map((a) => SENSOR_ARTEN[a][2].repeat(o.punkte.filter((p) => p.art === a).length)).join('').slice(0, 12);
      els.push({ group: 'nodes', data: { id: 'b:' + o.id, typ: 'buendel', ziel: o.id, label: `${o.punkte.length} Sensor${o.punkte.length > 1 ? 'en' : ''}\n${zeichen}`, hids: ' ' + o.punkte.map((p) => p.k.hid || '').join(' ') + ' ', such: o.punkte.map((p) => ((Q[p.e] && Q[p.e].name) || '') + ' ' + p.e).join(' '), info: `${o.punkte.length} Sensoren für „${o.name}“${teile ? ' (' + teile + ')' : ''}. Anklicken zeigt sie einzeln.` }, classes: `buendel${n('pos') ? ' pos' : ''}${n('neg') ? ' neg' : ''}` });
      els.push({ group: 'edges', data: { id: 'be:' + o.id, source: 'b:' + o.id, target: o.id, label: '', hid: '', typ: 'buendel', breite: 1, info: '' }, classes: `bk${n('pos') || n('neg') ? ' wirkt' : ' still'}` });
    }
  });
  els.forEach((e) => { if (e.data.typ === 'sensor' && els.filter((x) => x.data.source === e.data.id).length > 1) e.data.hid = ''; });
  return { els, arten, knoten: liste.length, sichtbar: sicht.length, verbindungen: li.length, sensoren: liste.reduce((s, o) => s + o.punkte.length, 0) };
}
function vNetz(D, U) {
  const N = nzZust(U), vorschau = U.vorschau ? '<p class="hinweis">Vorschau des Vorschlags aus dem KI-Dialog, noch nicht übernommen. Neue Knoten zeigen noch keine Antwort.</p><div class="knoepfe"><button class="k haupt" data-a="vorschau-ende">Zurück zum Gespräch</button></div>' : '';
  const g = netzElemente(D, U);
  if (!g.knoten) return `<section class="karte">${leer('Das Regelwerk ist leer. Unter „KI-Dialog“ lässt sich ein Anfang finden.')}</section>`;
  const w = U.vorschau ? null : U.wahl, knotenGewaehlt = w && (w.typ === 'knoten' || w.typ === 'merkmal');
  const art = NZ_ARTEN.map(([id, t]) => `<button class="nz-art nz-${id}" data-a="nz-art" data-id="${id}" aria-pressed="${!N.aus.includes(id)}">${t}</button>`).join('');
  const leiste = `<div class="nz-leiste">
      <input type="search" id="nz-suche" data-nz="suche" value="${esc(N.suche)}" placeholder="Knoten oder Sensor suchen" aria-label="Im Netz suchen">
      <span class="nz-gruppe" role="group" aria-label="Zeigen">${art}</span>
      <span class="nz-gruppe"><button class="k" data-a="nz-sensoren">${N.einzeln ? 'Sensoren bündeln' : 'Sensoren einzeln'}</button>
      <button class="k${N.fokus ? ' haupt' : ''}" data-a="nz-fokus"${knotenGewaehlt || N.fokus ? '' : ' disabled'} title="Nur zeigen, worauf der gewählte Knoten aufbaut und was ihn nutzt">${N.fokus ? 'Ganzes Netz' : 'Nur Umfeld'}</button>
      <button class="k" data-a="nz-richtung" title="Leserichtung umschalten">${N.richtung === 'LR' ? 'Von oben nach unten' : 'Von links nach rechts'}</button></span>
      <span class="nz-gruppe nz-zoom"><button class="k" data-a="nz-zoom" data-id="1.25" aria-label="Vergrößern">+</button><button class="k" data-a="nz-zoom" data-id="0.8" aria-label="Verkleinern">−</button><button class="k" data-a="nz-fit">Alles zeigen</button></span></div>`;
  const sensoren = Object.keys(SENSOR_ARTEN).filter((a) => g.arten.has(a)).map((a) => `<span><b class="sz">${SENSOR_ARTEN[a][2]}</b>${esc(SENSOR_ARTEN[a][0])}</span>`).join('');
  const legende = `<div class="legende" aria-label="Legende">
      <div><em>Kästen</em><span><i class="lg-kn lg-frage"></i>Frage</span><span><i class="lg-kn lg-ort"></i>Ort</span><span><i class="lg-kn lg-zust"></i>Gedächtnis</span><span><i class="lg-kn lg-mm"></i>Merkmal</span><span><i class="lg-kn lg-frage lg-ja"></i>kräftig: gerade „Ja“ bzw. sicher</span><span><i class="lg-kn lg-unb"></i>weiß nicht</span></div>
      <div><em>Linien</em><span><i class="lg-pos"></i>stützt</span><span><i class="lg-neg"></i>spricht dagegen</span><span><i class="lg-dick"></i>dicker: mehr Gewicht</span><span><i class="lg-pos lg-still"></i>blass: gibt gerade nichts</span><span><i class="lg-nw"></i>nur wenn</span><span><i class="lg-los"></i>lässt los</span></div>
      ${sensoren ? `<div><em>Sensoren</em>${sensoren}<span><b class="sp sp-pos"></b>dafür</span><span><b class="sp sp-neg"></b>dagegen</span><span><b class="sp sp-null"></b>gibt nichts</span><span><b class="sp sp-unb"></b>weiß nicht</span></div>` : ''}</div>`;
  return `<div class="netz-layout"><section class="karte"><header><h2>Schlussnetz</h2><small>${g.knoten} Knoten${g.sichtbar < g.knoten ? `, ${g.sichtbar} gezeigt` : ''}, ${g.verbindungen} Verbindungen, ${g.sensoren} Sensoren</small></header>
    <div class="karte-in">${vorschau}${leiste}
    <div id="cy-platz" class="nz-graf" role="img" aria-label="Netzgrafik. Ziehen verschiebt, Mausrad oder zwei Finger zoomen. Die Suche mit Eingabetaste fährt zu den Treffern."><p class="leer">Netz wird gezeichnet …</p></div>
    <p class="nz-info klein" id="nz-info" aria-live="polite">Kasten anklicken: Das Bild fährt hin, rechts stehen die Wege zu den Nachbarn. Eine Linie am gewählten Kasten führt weiter. Leerer Grund: wieder das ganze Netz. Zweimal tippen: noch näher.</p>
    ${legende}
    <details class="hilfe" id="netz-hilfe"><summary>So wird gerechnet</summary><p class="klein">Jede Kante gibt Punkte von −10 bis +10: einen Wert, wenn die Quelle zutrifft, und einen, wenn sie nicht zutrifft. „Weiß nicht“ gibt nie Punkte. Die Summe wird zur Wahrscheinlichkeit: 0 Punkte sind 50 %, +3 sind 95 %, −3 sind 5 %. Gestrichelt: zählt nur, wenn der Knoten davor zutrifft.</p></details>
    </div></section>
    ${w ? `<aside class="karte editor" id="editor" aria-label="Einstellungen"><div class="karte-in">${vEditor(D, U, modell(D.netz), kanten(modell(D.netz)))}</div></aside>` : ''}</div>`;
}
function umbruch(text, n) {
  const zeilen = [];
  String(text).split('\n').forEach((absatz) => {
    let z = '';
    absatz.split(' ').forEach((w) => { if (z && (z + ' ' + w).length > n) { zeilen.push(z); z = w; } else z = z ? z + ' ' + w : w; });
    zeilen.push(z);
  });
  return zeilen.join('\n');
}
/* Die Elemente als DOT-Text für Graphviz. Jedes Element bekommt eine Kennung (n3, e7) und seine Klassen fürs Aussehen. */
function netzDot(els, richtung) {
  const q = (t) => '"' + String(t).replace(/\\/g, '\\\\').replace(/"/g, '\\"').replace(/\n/g, '\\n') + '"';
  const z = ['digraph netz {', `graph [rankdir=${richtung === 'TB' ? 'TB' : 'LR'}, splines=spline, nodesep=0.22, ranksep=${richtung === 'TB' ? 0.55 : 0.9}, pad=0.2, bgcolor=transparent, fontname="Helvetica", forcelabels=true];`,
    'node [shape=box, style="rounded,filled", fontname="Helvetica", fontsize=10, margin="0.1,0.05", penwidth=1.3, width=2.6];', 'edge [fontname="Helvetica", fontsize=8.5, arrowsize=0.6];'];
  els.forEach((e, i) => {
    const d = e.data, k = e.classes;
    if (e.group === 'nodes') {
      if (d.typ === 'sensor') { const f = (SENSOR_ARTEN[d.art] || SENSOR_ARTEN.sonst)[1], gr = f === 'star' ? 0.28 : f === 'box' ? 0.16 : 0.2; z.push(`${q(d.id)} [id="n${i}", class=${q(k)}, shape=${f}, width=${gr}, height=${gr}, fixedsize=true, label="", xlabel=${q(umbruch(d.label, 24))}, fontsize=8.5];`); }
      else if (d.typ === 'buendel') z.push(`${q(d.id)} [id="n${i}", class=${q(k)}, label=${q(d.label)}, width=1.0, height=0.3, fontsize=9];`);
      else {
        const art = d.art === 'merkmal' ? ', style=filled, width=2.4' : d.art === 'ortsfrage' ? ', shape=cds' : '';
        z.push(`${q(d.id)} [id="n${i}", class=${q(k)}, label=${q(umbruch(d.label, 30))}${art}];`);
      }
    } else {
      const st = /\bloslassen\b|\baus\b/.test(k) ? ', style=dotted' : /\bnurwenn\b|\btor\b|\beingang\b|\bbk\b/.test(k) ? ', style=dashed' : '';
      z.push(`${q(d.source)} -> ${q(d.target)} [id="e${i}", class=${q(k)}, penwidth=${(d.breite || 1.2).toFixed(1)}${st}${d.label ? ', label=' + q(d.label) : ''}${/\b(bk|sk)\b/.test(k) ? ', weight=10' : ''}];`);
    }
  });
  z.push('}');
  return z.join('\n');
}
function regler(e, text, wert, min, max, step, anz) { return `<div class="regler"><label for="r-${e}">${esc(text)}<output id="o-${e}">${esc(anz)}</output></label><input type="range" id="r-${e}" data-e="${e}" min="${min}" max="${max}" step="${step}" value="${esc(wert)}"></div>`; }
function zahlFeld(e, text, wert, einheit, step) { return `<div class="feld"><label class="fl" for="n-${e}">${esc(text)}</label><span class="mit-einheit"><input type="number" id="n-${e}" data-e="${e}" value="${esc(wert)}" step="${step || 1}">${einheit ? `<span>${esc(einheit)}</span>` : ''}</span></div>`; }
const SCHLUSS = (U) => `<div class="knoepfe"><button class="k haupt" data-a="uebernehmen"${U.laeuft ? ' disabled' : ''}>Übernehmen</button><button class="k" data-a="pruefen"${U.laeuft ? ' disabled' : ''}>${U.laeuft ? 'Rechnet …' : 'Prüfen (Nachrechner, 7 Tage)'}</button><button class="k leise" data-a="schliessen">Schließen</button></div>`;
/* Ein- und Ausgänge eines Knotens als Wegweiser: Ein Tipp fährt zum Nachbarn und wählt ihn.
   Stärkste Verbindungen zuerst; die Farbe sagt, ob sie stützt oder dagegen spricht. */
function kListe(titel, ks, M, raus, Q) {
  if (!ks.length) return '';
  const nm = (id) => { const t = id.slice(0, 1), w = id.slice(2); return t === 'q' ? (Q && Q[w] && Q[w].name) || w : M.namen[w] || w; };
  /* Gleiche Ziele mit gleicher Beschriftung (etwa mehrmals „nur wenn“) nur einmal, mit Anzahl. */
  const je = new Map();
  ks.forEach((k) => { const ziel = raus ? k.nach : k.von, wert = k.label || (k.typ === 'eingang' ? 'Eingang' : k.typ), sch = ziel + '|' + wert, alt = je.get(sch); if (alt) alt.n++; else je.set(sch, { k, ziel, wert, n: 1 }); });
  const sortiert = [...je.values()].sort((a, b) => Math.abs(b.k.p || 0) - Math.abs(a.k.p || 0));
  const zeile = ({ k, ziel, wert: w0, n }) => {
    const sensor = ziel.startsWith('q:'), wert = w0 + (n > 1 ? ` (${n})` : '');
    return `<li><button class="nz-geh" data-a="nz-geh" data-id="${esc(ziel)}" title="Hinfahren und wählen"><span class="pf" aria-hidden="true">${raus ? '→' : '←'}</span><span class="nm">${sensor ? `<b class="sz">${SENSOR_ARTEN[sensorArt(ziel.slice(2), Q && Q[ziel.slice(2)])][2]}</b> ` : ''}${esc(nm(ziel))}</span><span class="gw${k.p > 0 ? ' pos' : k.p < 0 ? ' neg' : ''}">${esc(wert)}</span></button></li>`;
  };
  const vorn = sortiert.slice(0, 6), rest = sortiert.slice(6);
  return `<h4>${titel} (${sortiert.length})</h4><ul class="kliste nav">${vorn.map(zeile).join('')}</ul>${rest.length ? `<details class="mehr"><summary>${rest.length} weitere</summary><ul class="kliste nav">${rest.map(zeile).join('')}</ul></details>` : ''}`;
}
/* Zurück auf dem Weg, den man über die Wegweiser gegangen ist. */
function nzZurueck(U, M, Q) {
  const p = nzZust(U).pfad || [];
  if (!p.length) return '';
  const l = p[p.length - 1], name = l.typ === 'quelle' ? (Q[l.id] && Q[l.id].name) || l.id : M.namen[l.id] || l.id;
  return `<div class="nz-weg"><button class="k leise" data-a="nz-zurueck">← Zurück zu „${esc(name)}“</button><small>${p.length} Schritt${p.length > 1 ? 'e' : ''}</small></div>`;
}
function vEditor(D, U, M, K) {
  const w = U.wahl, Q = (D.netz && D.netz.quellen) || {}, qn = (id) => kiQuelleName(D, id);
  if (!w) return `<h3>Nichts ausgewählt</h3><p class="klein">Ein Zahlenschild an einer Kante anklicken, um das Gewicht zu ändern. Einen Kasten anklicken, um seine Einstellungen zu sehen.</p>
    <h4>So wird gerechnet</h4><p class="klein">Jede Kante gibt Punkte von −10 bis +10: einen Wert, wenn die Quelle zutrifft, und einen, wenn sie nicht zutrifft. „Weiß nicht“ gibt nie Punkte. Die Summe wird zur Wahrscheinlichkeit: 0 Punkte sind 50 %, +3 sind 95 %, −3 sind 5 %.</p>`;
  const json = (o) => `<details class="json"><summary>Als JSON ansehen</summary><pre>${esc(JSON.stringify(o, null, 1))}</pre></details>`;
  const zu = `<div class="knoepfe"><button class="k leise" data-a="schliessen">Schließen</button></div>`;
  const E = U.entwurf, vgl = E && E.vergleich ? `<h4>Nachrechner, letzte 7 Tage</h4>${vergleichTabelle(M, E.vergleich, E.knoten)}` : E && E.fehler ? `<p class="hinweis schlecht">${esc(E.fehler)}</p>` : '';
  const zurueck = nzZurueck(U, M, Q);
  if (w.typ === 'quelle') {
    const q = ((D.netz && D.netz.quellen) || {})[w.id];
    return `${zurueck}<h4>Sensor: ${esc(SENSOR_ARTEN[sensorArt(w.id, q)][0])}</h4><h3 title="${esc(w.id)}">${esc((q && q.name) || w.id)}</h3><p>${q ? 'Zustand: ' + esc(q.zustand) : 'Diese Quelle gibt es in Home Assistant nicht.'}</p>${kListe('Geht ein in', K.filter((k) => k.von === 'q:' + w.id), M, true, Q)}<p class="klein">Gesundheit und Bewertung stehen unter „Messpunkte“.</p>${zu}`;
  }
  if (w.typ === 'kante') {
    const h = M.L('hinweise').find((x) => x.id === w.id);
    if (!h || !E) return `<p>Diese Kante gibt es nicht mehr.</p>${zu}`;
    const f = E.f, gruppen = [...new Set(M.L('hinweise').map((x) => x.gruppe).filter(Boolean))];
    const live = ((((D.netz && D.netz.antworten) || {})[h.frage] || {}).hinweise || []).find((b) => b.id === h.id);
    const zu_ = nachfolger(K, 'k:' + h.frage), wahl = [...M.L('fragen').filter((x) => !zu_.has('k:' + x.id)).map((x) => ['schluss.' + x.id, x.name || x.id]), ...M.L('merkmale').filter((x) => !zu_.has('m:' + x.id)).map((x) => ['merkmal.' + x.id, x.name || x.id])];
    const opt = (v, t) => `<option value="${esc(v)}"${f.nw === v ? ' selected' : ''}>${esc(t)}</option>`;
    const nwFeld = f.nw === null
      ? `<div class="feld"><span class="fl">Zählt nur, wenn</span><div class="chips">${(h.nur_wenn || []).map((b) => `<span class="chip">${esc(nwText(M, b))}</span>`).join('')}</div><p class="klein">Diese Voraussetzung lässt sich hier nur ansehen. Ändern geht über den KI-Dialog.</p></div>`
      : `<div class="feld"><label class="fl" for="s-nw">Voraussetzung: Diese Kante zählt nur, wenn …</label><select id="s-nw" data-e="nw">${opt('', 'immer (keine Voraussetzung)')}${wahl.map(([q, n]) => opt(q + '|on', `„${n}“ zutrifft`) + opt(q + '|off', `„${n}“ nicht zutrifft`)).join('')}</select><p class="klein">So wird aus Knoten ein Netz: Erst wenn der andere Knoten zutrifft, ist dieser Messpunkt interessant. Sonst ruht die Kante. Je sicherer der andere Knoten, desto mehr zählt sie.</p></div>`;
    const weg = U.weg === h.id ? `<div class="rueck"><span>Kante wirklich entfernen?</span><button class="k" data-a="kante-weg" data-id="${esc(h.id)}" data-ja="1">Ja, entfernen</button><button class="k leise" data-a="kante-weg" data-id="">Nein</button></div>` : `<div class="knoepfe"><button class="k leise" data-a="kante-weg" data-id="${esc(h.id)}">Kante entfernen</button></div>`;
    const zahl = h.bedingung && (h.bedingung.art === 'zahl_ueber' || h.bedingung.art === 'zahl_unter');
    return `${zurueck}<h4>Kante</h4><p class="weg">Von <b>${esc(h.name || qn(h.quelle))}</b> nach <b>${esc(M.namen[h.frage] || h.frage)}</b></p><p class="klein" title="${esc(h.quelle)}">Quelle: ${esc(qn(h.quelle))}</p>
      ${regler('punkte', 'Punkte, wenn es zutrifft', f.punkte, -10, 10, 0.5, pkt(f.punkte))}
      ${regler('punkte_nein', 'Punkte, wenn es nicht zutrifft', f.punkte_nein, -10, 10, 0.5, pkt(f.punkte_nein))}
      <div class="feld"><label class="fl" for="t-gruppe">Gruppe (in einer Gruppe zählt nur die stärkste Kante)</label><input type="text" id="t-gruppe" data-e="gruppe" list="gruppen" value="${esc(f.gruppe || '')}" placeholder="keine Gruppe"><datalist id="gruppen">${gruppen.map((g) => `<option value="${esc(g)}">`).join('')}</datalist></div>
      ${zahl ? `<p class="klein">Vergleich: Wert ${h.bedingung.art === 'zahl_ueber' ? 'über' : 'unter'} ${esc(h.bedingung.wert)}. Mit Unschärfe wird die harte Grenze weich: bei ${esc(h.bedingung.wert)} zählt die Kante halb, erst ab der Unschärfe darüber oder darunter voll.</p>${zahlFeld('unschaerfe', 'Unschärfe um den Grenzwert (0 = harte Grenze)', f.unschaerfe, '', 'any')}` : ''}
      ${nwFeld}${live && live.ruht ? '<p class="hinweis">Ruht gerade: Die Voraussetzung trifft nicht zu.</p>' : ''}
      <label class="haken"><input type="checkbox" data-e="aktiv"${f.aktiv ? ' checked' : ''}>Kante zählt (aktiv)</label>
      ${vgl}${SCHLUSS(U)}${weg}${json(h)}`;
  }
  if (w.typ === 'merkmal') {
    const m = M.L('merkmale').find((x) => x.id === w.id);
    if (!m) return `<p>Dieses Merkmal gibt es nicht mehr.</p>${zu}`;
    const s = ((D.netz && D.netz.merkmale) || {})[m.id] || {};
    const ARTEN = { bedingung: 'Bedingung mit Nachwirkung', mindestens: 'Kombination (k von n)', zaehler: 'Zähler', folge: 'Muster: Ablauf in Schritten', uhrzeit: 'Tageszeit' };
    let mitte = '';
    if (m.art === 'folge' || m.art === 'mindestens') mitte += `<div class="feld"><span class="fl">${m.art === 'folge' ? 'Schritte in dieser Reihenfolge' : `Mindestens ${esc(m.anzahl)} davon`}</span><ol class="schritte">${(m.teile || []).map((t) => `<li title="${esc(t.quelle)}">${esc(qn(t.quelle))}</li>`).join('')}</ol></div>`;
    if ((m.ohne || []).length) mitte += `<div class="feld"><span class="fl">Bricht ab bei</span><div class="chips">${m.ohne.map((t) => `<span class="chip" title="${esc(t.quelle)}">${esc(qn(t.quelle))}</span>`).join('')}</div></div>`;
    if (m.art === 'uhrzeit') mitte += `<p>Von ${esc(m.von)} bis ${esc(m.bis)}${(m.tage || []).length ? ', nur an ' + m.tage.map((t) => ['Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa', 'So'][t]).join(', ') : ''}</p>`;
    if (m.innerhalb_s) mitte += `<p class="klein">Zeitfenster: ${dauer(m.innerhalb_s)}</p>`;
    if (m.nachwirkung_s) mitte += `<p class="klein">Wirkt nach: ${dauer(m.nachwirkung_s)}</p>`;
    return `${zurueck}<h4>Merkmal: ${esc(ARTEN[m.art] || m.art)}</h4><h3>${esc(m.name || m.id)}</h3><p class="klein">Kennung <code>${esc(m.id)}</code> · Jetzt: ${esc(s.grund || 'unbekannt')}</p>${mitte}
      ${kListe('Eingänge', K.filter((k) => k.nach === 'm:' + m.id), M, false, Q)}${kListe('Ausgänge: wird verwendet von', K.filter((k) => k.von === 'm:' + m.id), M, true, Q)}${json(m)}${zu}`;
  }
  const n = M.knoten(w.id), art = M.art[w.id];
  if (!n) return `<p>Diesen Knoten gibt es nicht mehr.</p>${zu}`;
  const kopf = `${zurueck}<h4>${art === 'frage' ? 'Frage: Ja oder Nein' : art === 'ortsfrage' ? 'Ortsfrage: in welchem Raum' : 'Zustandsknoten: genau ein Wert gilt'}</h4><h3>${esc(n.name || n.id)}</h3><p class="klein">Kennung <code>${esc(n.id)}</code></p>`;
  const listen = kListe('Eingänge', K.filter((k) => k.nach === 'k:' + n.id), M, false, Q) + kListe('Ausgänge: wird verwendet von', K.filter((k) => k.von === 'k:' + n.id), M, true, Q);
  const wege = listen ? `<div class="wege">${listen}</div>` : '';
  if (art === 'frage' && E) {
    const f = E.f, beide = f.kosten_falsch_ja > 0 && f.kosten_falsch_nein > 0;
    const grenze = beide ? Math.min(98, Math.max(2, Math.round((100 * f.kosten_falsch_ja) / (f.kosten_falsch_ja + f.kosten_falsch_nein) + 5))) : n.kippen_ja;
    return `${kopf}${wege}${regler('startwert', 'Grundannahme ohne jeden Hinweis', f.startwert, -6, 6, 0.5, pkt(f.startwert))}
      <p class="klein">Welcher Fehler ist schlimmer? Sind beide Werte über 0, ergibt sich daraus, ab wann die Antwort auf Ja springt. 0 = feste Grenzen (${esc(n.kippen_ja)} % / ${esc(n.kippen_nein)} %).</p>
      ${regler('kosten_falsch_ja', 'Ein falsches Ja kostet', f.kosten_falsch_ja, 0, 10, 1, zz(f.kosten_falsch_ja))}
      ${regler('kosten_falsch_nein', 'Ein falsches Nein kostet', f.kosten_falsch_nein, 0, 10, 1, zz(f.kosten_falsch_nein))}
      <p class="klein" id="grenze-text">Ja ab ${esc(grenze)} %.</p>
      ${zahlFeld('mindestdauer_ja_s', 'Springt auf Ja, wenn es so lange gilt', f.mindestdauer_ja_s ?? f.mindestdauer_s, 'Sekunden', 1)}
      ${zahlFeld('mindestdauer_s', 'Springt auf Nein, wenn es so lange gilt', f.mindestdauer_s, 'Sekunden', 5)}
      ${vgl}${SCHLUSS(U)}${verknFeld(M, K, n.id)}${json(n)}`;
  }
  if (art === 'zustand' && E) {
    const wege = Object.keys(n.wege || {}).map((von) => `<span class="chip">${esc(von)} → ${esc((n.wege[von] || []).join(', ') || 'nirgends')}</span>`).join('');
    return `${kopf}${wege}<div class="feld"><span class="fl">Werte</span><div class="chips">${(n.werte || []).map((x) => `<span class="chip">${esc(x)}</span>`).join('')}</div></div>
      ${wege ? `<div class="feld"><span class="fl">Erlaubte Wege</span><div class="chips">${wege}</div></div>` : ''}
      ${(n.tore || []).length ? `<div class="feld"><span class="fl">Tore (Weg nur offen, wenn die Quelle zutrifft)</span><div class="chips">${n.tore.map((t) => `<span class="chip">${esc(t.von)} → ${esc(t.nach)}: ${esc(qn(t.quelle))}</span>`).join('')}</div></div>` : ''}
      ${(n.loslassen || []).length || n.verfall_s ? `<div class="feld"><span class="fl">Loslassen (die Erinnerung wird gelöscht)</span><div class="chips">${(n.loslassen || []).map((x) => `<span class="chip los">${esc(x.name || qn(x.quelle))}: danach ${esc(x.nach ? wertText(M, x.nach) : 'weiß nicht')}</span>`).join('')}${n.verfall_s ? `<span class="chip los">verblasst ohne Bestätigung in etwa ${esc(dauer(n.verfall_s))}</span>` : ''}</div></div>` : ''}
      ${(n.ursachen || []).length ? `<div class="feld"><span class="fl">Verborgene Ursachen</span><div class="chips">${n.ursachen.map((u) => `<span class="chip">${esc(u.name || u.id)}</span>`).join('')}</div></div>` : ''}
      <h4>Beobachtungen</h4><p class="klein">„Trifft“: wie oft die Quelle anschlägt, wenn der Wert stimmt. „Sonst“: wie oft sie anschlägt, wenn ein anderer Wert stimmt.</p>
      ${E.f.beobachtungen.map((b, i) => `<div class="beob"><b>${esc(b.quelle ? qn(b.quelle) : b.name || b.id)}</b><small>spricht für ${esc(b.wert)}${b.ursache ? ', nur wenn „' + esc(b.ursache) + '“ zutrifft' : ''}</small>
        ${regler(`b:${i}:trifft`, 'Trifft', b.trifft, 0.01, 0.99, 0.01, Math.round(b.trifft * 100) + ' %')}${regler(`b:${i}:sonst`, 'Sonst', b.sonst, 0.01, 0.99, 0.01, Math.round(b.sonst * 100) + ' %')}</div>`).join('') || leer('Keine Beobachtungen.')}
      ${vgl}${SCHLUSS(U)}${json(n)}`;
  }
  return `${kopf}${wege}<p class="klein">Diese Knotenart lässt sich hier ansehen. Ändern geht über den KI-Dialog oder das Regelwerk.</p>${json(n)}${zu}`;
}
/* Einen anderen Knoten als Quelle anhängen: So entsteht das Netz von Hand. */
function verknFeld(M, K, id) {
  const zu = nachfolger(K, 'k:' + id), da = new Set(K.filter((k) => k.nach === 'k:' + id && k.typ === 'hinweis').map((k) => k.von));
  const wahl = [...M.L('fragen').filter((x) => !zu.has('k:' + x.id) && !da.has('k:' + x.id)).map((x) => ['schluss.' + x.id, 'Antwort: ' + (x.name || x.id)]), ...M.L('merkmale').filter((x) => !da.has('m:' + x.id) && !zu.has('m:' + x.id)).map((x) => ['merkmal.' + x.id, 'Merkmal: ' + (x.name || x.id)])];
  if (!wahl.length) return '';
  return `<div class="feld"><label class="fl" for="verkn">Auf einem anderen Knoten aufbauen</label><select id="verkn"><option value="">Knoten wählen …</option>${wahl.map(([q, n]) => `<option value="${esc(q)}">${esc(n)}</option>`).join('')}</select><div class="knoepfe"><button class="k" data-a="verknuepfen" data-id="${esc(id)}">Verknüpfen</button></div><p class="klein">Legt eine Kante von dem gewählten Knoten hierher an (+2, wenn er zutrifft). Das Gewicht stellst du danach ein.</p></div>`;
}
function verknEintrag(M, frage, quelle) {
  const z = quelle.split('.')[1] || 'knoten', da = new Set(M.L('hinweise').map((h) => h.id));
  let id = ('netz_' + z + '_' + frage).slice(0, 50).replace(/_+$/, '');
  for (let i = 2; da.has(id); i++) id = id.slice(0, 46) + '_' + i;
  return { id, frage, name: (quelle.startsWith('merkmal.') ? '' : 'Antwort: ') + (M.namen[z] || z), quelle, bedingung: { art: 'zustand_ist', wert: 'on' }, punkte: 2, punkte_nein: 0, herkunft: 'von Hand' };
}
/* Voraussetzung einer Kante als Auswahlwert („schluss.x|on“); null = zu besonders für die Auswahl. */
function nwKode(M, h) {
  const n = h.nur_wenn || [];
  if (!n.length) return '';
  if (n.length > 1) return null;
  const z = ziel(n[0].quelle) || '', id = z.slice(2), bd = n[0].bedingung || { art: 'zustand_ist', wert: 'on' }, w = String(bd.wert);
  if (!(z.startsWith('m:') || (z.startsWith('k:') && M.art[id] === 'frage')) || !['zustand_ist', 'zustand_nicht'].includes(bd.art) || !['on', 'off'].includes(w) || bd.attribut) return null;
  return (z.startsWith('m:') ? 'merkmal.' : 'schluss.') + id + '|' + ((w === 'on') === (bd.art === 'zustand_ist') ? 'on' : 'off');
}
/* Entwurf des Regelwerks aus der offenen Bearbeitung (für den Nachrechner) und die Änderung zum Speichern. */
function entwurfAenderung(D, U) {
  const E = U.entwurf, M = modell(D.netz);
  if (!E) return null;
  const rw = klon(M.rw);
  if (E.typ === 'kante') {
    const felder = { punkte: E.f.punkte, punkte_nein: E.f.punkte_nein, gruppe: E.f.gruppe ? E.f.gruppe : null, aktiv: !!E.f.aktiv };
    const alt = (rw.hinweise || []).find((h) => h.id === E.id) || {};
    if (alt.bedingung && E.f.unschaerfe !== undefined) felder.bedingung = { ...alt.bedingung, unschaerfe: Math.max(0, E.f.unschaerfe || 0) };
    if (typeof E.f.nw === 'string' && E.f.nw !== nwKode(M, alt)) { const [q, wert] = E.f.nw.split('|'), nid = q.split('.')[1]; felder.nur_wenn = E.f.nw ? [{ name: `${M.namen[nid] || nid} ${wert === 'on' ? 'trifft zu' : 'trifft nicht zu'}`, quelle: q, bedingung: { art: 'zustand_ist', wert } }] : []; }
    Object.assign(alt, felder);
    return { art: 'hinweis', eintrag_id: E.id, felder, regelwerk: rw, grund: 'Panel: Kante geändert' };
  }
  if (E.typ === 'frage') {
    const felder = { startwert: E.f.startwert, kosten_falsch_ja: E.f.kosten_falsch_ja, kosten_falsch_nein: E.f.kosten_falsch_nein, mindestdauer_s: E.f.mindestdauer_s, mindestdauer_ja_s: E.f.mindestdauer_ja_s ?? null };
    Object.assign((rw.fragen || []).find((h) => h.id === E.id) || {}, felder);
    return { art: 'frage', eintrag_id: E.id, felder, regelwerk: rw, grund: 'Panel: Frage geändert' };
  }
  const felder = { beobachtungen: klon(E.f.beobachtungen) };
  Object.assign((rw.zustaende || []).find((h) => h.id === E.id) || {}, felder);
  return { art: 'zustand', eintrag_id: E.id, felder, regelwerk: rw, grund: 'Panel: Beobachtungen geändert' };
}
function waehle(D, U, typ, id) {
  const M = modell(D.netz);
  U.wahl = { typ, id }; U.entwurf = null; U.weg = null;
  if (typ === 'kante') { const h = M.L('hinweise').find((x) => x.id === id); if (h) U.entwurf = { typ, id, knoten: h.frage, f: { punkte: h.punkte, punkte_nein: h.punkte_nein || 0, gruppe: h.gruppe || '', aktiv: h.aktiv !== false, nw: nwKode(M, h) } }; if (h && h.bedingung && /^zahl_/.test(h.bedingung.art)) U.entwurf.f.unschaerfe = h.bedingung.unschaerfe || 0; }
  else if (typ === 'knoten') {
    const n = M.knoten(id);
    if (n && M.art[id] === 'frage') U.entwurf = { typ: 'frage', id, knoten: id, f: { startwert: n.startwert || 0, kosten_falsch_ja: n.kosten_falsch_ja || 0, kosten_falsch_nein: n.kosten_falsch_nein || 0, mindestdauer_s: n.mindestdauer_s || 0, mindestdauer_ja_s: n.mindestdauer_ja_s ?? null } };
    else if (n && M.art[id] === 'zustand') U.entwurf = { typ: 'zustand', id, knoten: id, f: { beobachtungen: klon(n.beobachtungen || []) } };
  }
}

/* ---------- Ansicht: Messen ---------- */
function vMessen(D, U) {
  const M = modell(D.netz), N = D.nach, P = D.pruef;
  let kz;
  if (!N) kz = leer(U.laeuft === 'nach' ? 'Der Nachrechner läuft …' : 'Noch nicht nachgerechnet. Der Nachrechner lässt das Regelwerk über die aufgezeichneten letzten 7 Tage laufen.');
  else {
    const ids = Object.keys(N.kennzahlen || {});
    kz = ids.length ? `<div class="rollen"><table style="min-width:640px"><thead><tr><th>Knoten</th><th class="r">Treffer an Prüfpunkten</th><th class="r">Wechsel pro Tag</th><th class="r">Flattern</th><th class="r">Verzug bis richtig</th><th class="r">„unbekannt“</th></tr></thead><tbody>${ids.map((k) => { const x = N.kennzahlen[k]; return `<tr><td>${esc(M.namen[k] || k)}</td><td class="r">${x.pruefpunkte ? `${esc(x.treffer)} von ${esc(x.pruefpunkte)} (${proz(x.treffer_anteil)})` : 'keine Prüfpunkte'}</td><td class="r">${zz(x.wechsel_pro_tag)}</td><td class="r">${esc(x.flattern)}</td><td class="r">${x.verzug_s === null || x.verzug_s === undefined ? '–' : dauer(x.verzug_s)}</td><td class="r">${proz(x.unbekannt_anteil)}</td></tr>`; }).join('')}</tbody></table></div><p class="klein rand">${esc(N.meldungen)} aufgezeichnete Meldungen, ${esc(N.rechnungen)} Rechnungen${N.abgebrochen ? ', vorzeitig abgebrochen (zu viele Rechnungen)' : ''}. Flattern: Antworten, die kürzer als 2 Minuten hielten.</p>` : leer('Der Nachrechner hat keine Knoten gefunden.');
  }
  const punkte = ((P && P.pruefpunkte) || []).slice(-30).reverse();
  const quote = (P && P.je_knoten) || {};
  const qz = Object.keys(quote).map((k) => `<tr><td>${esc(M.namen[k] || k)}</td><td class="r">${esc(quote[k].treffer)} von ${esc(quote[k].anzahl)}</td><td class="r">${proz(quote[k].anzahl ? quote[k].treffer / quote[k].anzahl : null)}</td></tr>`).join('');
  const anker = M.L('anker');
  return `<div class="stapel">
    <section class="karte"><header><h2>Kennzahlen je Knoten</h2><small>Nachrechner über die letzten 7 Tage</small></header><div class="karte-in"><div class="knoepfe"><button class="k haupt" data-a="nachrechnen"${U.laeuft ? ' disabled' : ''}>${U.laeuft === 'nach' ? 'Rechnet …' : 'Nachrechnen (7 Tage)'}</button></div></div>${kz}</section>
    <div class="zwei">
     <section class="karte"><header><h2>Trefferquote</h2><small>Rückmeldungen und sichere Momente zusammen</small></header>${qz ? `<div class="rollen"><table><thead><tr><th>Knoten</th><th class="r">Richtig</th><th class="r">Anteil</th></tr></thead><tbody>${qz}</tbody></table></div>` : leer('Noch keine Prüfpunkte.')}</section>
     <section class="karte"><header><h2>Sichere Momente</h2><small>Ereignisse, bei denen die Wahrheit feststeht</small></header>${anker.length ? `<div class="rollen"><table><thead><tr><th>Ereignis</th><th>Dann gilt sicher</th><th></th></tr></thead><tbody>${anker.map((a) => `<tr><td>${esc(a.name || a.id)}<br><code>${esc(a.quelle)}</code></td><td>${esc(M.namen[a.knoten] || a.knoten)}: ${esc(wertText(M, a.wert))}</td><td>${a.aktiv === false ? marke('neutral', 'aus') : a.wirkt === false ? marke('neutral', 'misst nur') : marke('blau', 'wirkt')}</td></tr>`).join('')}</tbody></table></div>` : leer('Noch keine sicheren Momente eingerichtet. Ohne sie lässt sich nicht messen, ob eine Änderung besser ist.')}</section>
    </div>
    <section class="karte"><header><h2>Letzte Prüfpunkte</h2><small>was HomeBrain unmittelbar davor meinte</small></header>${punkte.length ? `<div class="rollen"><table style="min-width:560px"><thead><tr><th>Wann</th><th>Woher</th><th>Knoten</th><th>HomeBrain meinte</th><th>Richtig war</th><th></th></tr></thead><tbody>${punkte.map((p) => `<tr><td>${zeit(p.zeit)}</td><td>${esc(String(p.quelle || 'meldung').replace('anker:', 'sicherer Moment: ').replace(/^meldung$/, 'Rückmeldung'))}</td><td>${esc(M.namen[p.knoten] || p.knoten)}</td><td>${esc(wertText(M, p.vermutung))}${p.sicherheit === undefined ? '' : ' ' + esc(p.sicherheit) + ' %'}</td><td>${esc(wertText(M, p.richtig))}</td><td>${marke(p.treffer ? 'gut' : 'schlecht', p.treffer ? 'richtig' : 'falsch')}</td></tr>`).join('')}</tbody></table></div>` : leer('Noch keine Prüfpunkte.')}</section></div>`;
}

/* ---------- Ansicht: Messpunkte ---------- */
function ampel(g) {
  if (!g.verfuegbar) return ['rot', 'nicht erreichbar'];
  if ((g.widerspruch || 0) >= 0.25) return ['gelb', 'widerspricht oft'];
  if ((g.alter_s || 0) > 172800) return ['gelb', 'lange still'];
  return ['gruen', 'in Ordnung'];
}
function vMesspunkte(D, U) {
  const M = modell(D.netz), B = D.bew;
  const kopf = `<section class="karte"><header><h2>Messpunkte bewerten</h2><small>Maßstab sind die Prüfpunkte der letzten 7 Tage</small></header><div class="karte-in"><p class="klein">Welche Quellen und Kanten tragen, welche schaden, welche fehlen? Die Weglass-Probe rechnet jede Kante einmal ohne sie nach und dauert länger.</p><div class="knoepfe"><button class="k haupt" data-a="bewerten"${U.laeuft ? ' disabled' : ''}>${U.laeuft === 'bew' ? 'Rechnet …' : 'Bewerten'}</button><button class="k" data-a="bewerten-abl"${U.laeuft ? ' disabled' : ''}>Mit Weglass-Probe</button></div>${B && B.hinweis ? `<p class="hinweis">${esc(B.hinweis)}</p>` : ''}</div></section>`;
  if (!B) return `<div class="stapel">${kopf}</div>`;
  const ges = (B.gesundheit || []).map((g) => { const a = ampel(g); return `<tr><td><span class="ampel ${a[0]}"><i></i>${a[1]}</span></td><td><code>${esc(g.quelle)}</code></td><td class="r">${g.alter_s === null || g.alter_s === undefined ? '–' : 'vor ' + dauer(g.alter_s)}</td><td class="r">${g.widerspruch === null || g.widerspruch === undefined ? '–' : proz(g.widerspruch)}</td><td class="r">${(g.kanten || []).length}</td></tr>`; }).join('');
  const abl = {}; (B.ablation || []).forEach((a) => (abl[a.knoten + '|' + a.kante] = a));
  const hatAbl = !!(B.ablation && B.ablation.length);
  const bew = (B.bewertung || []).map((k) => {
    const a = abl[k.knoten + '|' + k.kante];
    const h = k.art === 'hinweis' ? M.L('hinweise').find((x) => x.id === k.kante) : null;
    const weg = h && h.aktiv !== false && (['schadet', 'stumm'].includes(k.urteil) || (a && a.urteil === 'schadet'));
    return `<tr><td>${esc(M.namen[k.knoten] || k.knoten)}</td><td>${esc((h && h.name) || k.kante)}${h && h.aktiv === false ? ' ' + marke('neutral', 'aus') : ''}</td><td class="r">${esc(k.n)}</td><td class="r">${esc(k.richtig)}</td><td class="r">${esc(k.falsch)}</td><td class="r">${esc(k.still)}</td><td>${urteilMarke(k.urteil)}</td>${hatAbl ? `<td class="r">${a ? `${esc(a.treffer_mit)} → ${esc(a.treffer_ohne)}` : '–'}</td><td>${a ? urteilMarke(a.urteil) : ''}</td>` : ''}<td>${weg ? `<button class="k" data-a="abschalten" data-id="${esc(k.kante)}">Abschalten</button>` : ''}</td></tr>`;
  }).join('');
  const kand = (B.kandidaten || []).map((k, i) => `<tr><td><code>${esc(k.quelle)}</code></td><td>${esc(k.zustand)}</td><td>${esc(M.namen[k.knoten] || k.knoten)}: ${esc(wertText(M, k.wert))}</td><td class="r">${proz(k.trifft_bei_wahr)}</td><td class="r">${proz(k.trifft_sonst)}</td><td class="r">${esc(k.n)}</td><td class="r">${pkt(k.wert === 'off' ? -k.vorschlag_punkte : k.vorschlag_punkte)}</td><td>${M.art[k.knoten] === 'frage' ? `<button class="k" data-a="kandidat" data-i="${i}">Als Kante vorschlagen</button>` : '<span class="klein">über den KI-Dialog einbauen</span>'}</td></tr>`).join('');
  return `<div class="stapel">${kopf}
    <section class="karte"><header><h2>Bewertung je Kante</h2><small>${esc(B.pruefpunkte)} Prüfpunkte</small></header>${bew ? `<div class="rollen"><table style="min-width:720px"><thead><tr><th>Knoten</th><th>Kante</th><th class="r">Prüfpunkte</th><th class="r">Sprach richtig</th><th class="r">Sprach falsch</th><th class="r">Still</th><th>Urteil</th>${hatAbl ? '<th class="r">Treffer mit → ohne</th><th>Weglass-Probe</th>' : ''}<th></th></tr></thead><tbody>${bew}</tbody></table></div><p class="klein rand">„trägt“: sprach an mindestens 3 von 4 Prüfpunkten für die Wahrheit. „schadet“: meist dagegen. „stumm“: hat nie etwas beigetragen.</p>` : leer('Noch keine Prüfpunkte mit Kanten-Werten. Sie entstehen bei sicheren Momenten und Rückmeldungen.')}</section>
    <section class="karte"><header><h2>Gesundheit der Quellen</h2><small>${(B.gesundheit || []).length} Quellen im Netz</small></header>${ges ? `<div class="rollen"><table style="min-width:560px"><thead><tr><th>Gesundheit</th><th>Quelle</th><th class="r">Letzte Meldung</th><th class="r" title="Anteil der Zeit, in der die Quelle etwas anderes sagt als die Antwort">Widerspricht</th><th class="r">Kanten</th></tr></thead><tbody>${ges}</tbody></table></div>` : leer('Das Netz nutzt noch keine Quellen.')}</section>
    <section class="karte"><header><h2>Kandidaten: Quellen, die noch fehlen</h2><small>noch nicht genutzt, passten an den Prüfpunkten gut zur Wahrheit</small></header>${kand ? `<div class="rollen"><table style="min-width:760px"><thead><tr><th>Quelle</th><th>Zustand</th><th>Spricht für</th><th class="r">Liegt an, wenn es stimmt</th><th class="r">Liegt sonst an</th><th class="r">Prüfpunkte</th><th class="r">Vorschlag</th><th></th></tr></thead><tbody>${kand}</tbody></table></div><p class="klein rand">Ein Vorschlag, kein Beweis: Bei wenigen Prüfpunkten kann der Zusammenhang Zufall sein. Nach dem Anlegen im Nachrechner prüfen.</p>` : leer(B.kandidaten ? 'Keine Kandidaten gefunden. Es braucht mindestens 8 Prüfpunkte je Knoten.' : 'Kandidaten wurden nicht gesucht.')}</section></div>`;
}
function kandidatEintrag(M, k) {
  const slug = (k.quelle.split('.')[1] || 'quelle').replace(/[^a-z0-9_]/g, '_');
  let id = ('kand_' + slug + '_' + String(k.zustand).toLowerCase().replace(/[^a-z0-9_]/g, '_')).slice(0, 50).replace(/_+$/, '');
  const da = new Set(M.L('hinweise').map((h) => h.id));
  for (let i = 2; da.has(id); i++) id = id.slice(0, 46) + '_' + i;
  return { id, frage: k.knoten, name: `${k.quelle} ist ${k.zustand}`, quelle: k.quelle, bedingung: { art: 'zustand_ist', wert: k.zustand }, punkte: k.wert === 'off' ? -k.vorschlag_punkte : k.vorschlag_punkte, herkunft: 'Kandidat' };
}

/* ---------- Ansicht: KI-Dialog ---------- */
const KI_AKT = { hinzufuegen: 'neu', aendern: 'geändert', entfernen: 'entfernt' };
/* Eine Runde der KI als Text: So steht sie in der nächsten Anfrage im Gespräch. */
function kiText(d) {
  const E = d.E || {}, t = [];
  if (E.rueckfrage) t.push(E.rueckfrage);
  if (E.erklaerung) t.push(E.erklaerung);
  if ((E.aenderungen || []).length) t.push('Vorgeschlagen: ' + E.aenderungen.map((a) => `${KI_AKT[a.aktion] || a.aktion} ${a.art} ${a.id}`).join(', ') + '.');
  if ((E.fehler || []).length) t.push('Das ging in diesem Vorschlag nicht: ' + E.fehler.join('; '));
  if (E.abgeschnitten) t.push('Deine Antwort war zu lang und wurde abgeschnitten: Nur der Anfang ist angekommen.');
  if (d.uebernommen) t.push('Der Bewohner hat diesen Vorschlag übernommen.');
  return t.join(' ') || 'Kein Vorschlag.';
}
/* Der letzte Entwurf, der noch nicht übernommen ist: Darauf baut die nächste Runde auf. Auch mit Fehlern:
   Die KI bekommt ihn samt Fehlerliste und bessert aus, statt alles neu (und wieder falsch) zu bauen. */
function kennung(text) { return String(text || '').toLowerCase().replace(/ä/g, 'ae').replace(/ö/g, 'oe').replace(/ü/g, 'ue').replace(/ß/g, 'ss').replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 40); }
function neueKennung(name, rw) {
  const belegt = new Set();
  ['fragen', 'hinweise', 'raeume', 'ortsfragen', 'orthinweise', 'merkmale', 'zustaende', 'anker', 'gewohnheiten'].forEach((l) => (rw[l] || []).forEach((e) => belegt.add(e.id)));
  let s = kennung(name); if (s.length < 2) s = 'frage_neu'; if (/^[0-9]/.test(s)) s = 'k_' + s;
  let k = s, i = 2; while (belegt.has(k)) k = `${s.slice(0, 46)}_${i++}`; return k;
}
function kiBasis(K) {
  for (let i = K.dialog.length - 1; i >= 0; i--) { const d = K.dialog[i]; if (d.rolle !== 'ki') continue; if (d.uebernommen) return null; if (d.E.entwurf) return d.E.entwurf; }
  return K.fokusBasis || null; /* eine eben angelegte Frage: noch kein Vorschlag, aber schon im Entwurf */
}
function kiNachricht(K, type, mitNeu) {
  const runden = K.dialog.map((d) => (d.rolle === 'nutzer' ? { rolle: 'nutzer', text: d.text, vorschlaege: d.vorschlaege || [] } : { rolle: 'ki', text: kiText(d) }));
  if (mitNeu && K.text.trim()) runden.push({ rolle: 'nutzer', text: K.text.trim(), vorschlaege: K.vorschlaege });
  if (!runden.length) return null;
  const msg = { type, ziel: runden[0].text.slice(0, 2000), vorschlaege: runden[0].vorschlaege || [], dialog: runden.slice(1), mit_netz: K.mitNetz, mit_daten: K.mitDaten };
  const basis = kiBasis(K); if (basis) msg.basis = basis;
  if (K.fokus) msg.fokus = K.fokus.id;
  return msg;
}
function kiQuelleName(D, id) { const M = modell(D.netz); if (id.startsWith('schluss.')) return 'Antwort „' + (M.namen[id.slice(8)] || id.slice(8)) + '“'; if (id.startsWith('merkmal.')) return 'Merkmal „' + (M.namen[id.slice(8)] || id.slice(8)) + '“'; const q = ((D.katalog || []).find((x) => x.entity_id === id)) || ((D.netz && D.netz.quellen) || {})[id]; return (q && q.name) || id; }
function kiTreffer(D, K) {
  if (!D.katalog) return '<p class="klein">Lädt die Liste der Sensoren …</p>';
  const w = K.suche.trim().toLowerCase().split(/\s+/).filter(Boolean);
  if (!w.length) return `<p class="klein">Tippe einen Teil des Namens, zum Beispiel „Sofa“ oder „Tür“. Es gibt ${D.katalog.length} Sensoren und Geräte. Auch eine andere Antwort oder ein Merkmal aus dem Netz lässt sich wählen: So bauen Fragen aufeinander auf.</p>`;
  const M = modell(D.netz), eigene = [...[...M.L('fragen'), ...M.L('ortsfragen'), ...M.L('zustaende')].map((e) => ({ entity_id: 'schluss.' + e.id, name: 'Antwort: ' + (e.name || e.id), zustand: null, netz: true })), ...M.L('merkmale').map((e) => ({ entity_id: 'merkmal.' + e.id, name: 'Merkmal: ' + (e.name || e.id), zustand: null, netz: true }))];
  const passt = [...eigene, ...D.katalog].filter((q) => !K.vorschlaege.includes(q.entity_id) && w.every((x) => (q.name + ' ' + q.entity_id).toLowerCase().includes(x)));
  if (!passt.length) return '<p class="klein">Nichts gefunden. Versuche ein anderes Wort oder einen Teil der Entität.</p>';
  return `<ul class="treffer">${passt.slice(0, 12).map((q) => `<li><button class="tr" data-a="ki-vor" data-id="${esc(q.entity_id)}"><span><b>${esc(q.name)}</b><code>${esc(q.entity_id)}</code></span><span class="klein">${q.zustand !== null && q.zustand !== undefined ? 'jetzt: ' + esc(q.zustand) + (q.einheit ? ' ' + esc(q.einheit) : '') : ''}${q.netz ? 'aus dem Netz: eine Frage baut auf der anderen auf' : q.im_regelwerk ? ' · schon im Netz' : ''}</span></button></li>`).join('')}</ul>${passt.length > 12 ? `<p class="klein">${passt.length - 12} weitere. Tippe mehr, um einzugrenzen.</p>` : ''}`;
}
function kiRunde(D, U, M, d, i, letzte) {
  if (d.rolle === 'nutzer') return `<div class="rede ich"><small>Du</small><p>${esc(d.text)}</p>${(d.vorschlaege || []).length ? `<div class="chips">${d.vorschlaege.map((v) => `<span class="chip">Messgröße: ${esc(kiQuelleName(D, v))}</span>`).join('')}</div>` : ''}</div>`;
  const E = d.E, li = (xs) => xs.map((x) => `<li>${esc(x)}</li>`).join(''), liste = (t, kl, xs) => (xs && xs.length ? `<h4>${t}</h4><ul class="punkte ${kl}">${li(xs.slice(0, 5))}</ul>${xs.length > 5 ? `<details class="mehr"><summary>${xs.length - 5} weitere</summary><ul class="punkte ${kl}">${li(xs.slice(5))}</ul></details>` : ''}` : '');
  const gut = E.entwurf && !(E.fehler || []).length, aus = U.laeuft ? ' disabled' : '';
  let fuss = '';
  if (d.uebernommen) fuss = `<p>${marke('gut', 'Übernommen')} Dieser Vorschlag gilt jetzt. Rücknahme unter „Verlauf“.</p>`;
  else if (!letzte) fuss = gut ? '<p class="klein">Älterer Vorschlag. Der neueste steht weiter unten.</p>' : '';
  else if (gut) fuss = `${d.vergleich ? `<h4>Nachrechner: jetzt gegen Vorschlag</h4>${vergleichTabelle(modell({ regelwerk: E.entwurf }), d.vergleich)}` : ''}<div class="knoepfe"><button class="k" data-a="ki-nachrechnen" data-i="${i}"${aus}>${U.laeuft === 'ki-nach' ? 'Rechnet …' : 'Nachrechnen'}</button><button class="k" data-a="ki-vorschau" data-i="${i}"${aus}>Im Netz ansehen</button><button class="k haupt" data-a="ki-uebernehmen" data-i="${i}"${aus}>Übernehmen</button></div><p class="klein">Passt etwas noch nicht? Schreib es unten, die KI ändert den Vorschlag.</p><details class="json" id="ki-json-${i}"><summary>Vorschlag als JSON ansehen</summary><pre>${esc(JSON.stringify(E.entwurf, null, 1))}</pre></details>`;
  else if ((E.fehler || []).length) fuss = `<p class="hinweis schlecht">Der Vorschlag hat noch Fehler und lässt sich so nicht übernehmen. ${E.entwurf ? 'Was ging, ist gemerkt: Die KI bekommt ihren Entwurf und genau diese Fehler und bessert nur aus.' : 'Die KI bekommt die Fehler und versucht es anders.'}</p><div class="knoepfe"><button class="k haupt" data-a="ki-korrektur"${aus}>KI um Korrektur bitten</button></div>`;
  const kurz = E.abgeschnitten ? `<p class="hinweis">Die Antwort der KI war zu lang und wurde abgeschnitten. Angekommen ist nur der Anfang. ${letzte && !d.uebernommen ? `Die KI kann dort weitermachen.</p><div class="knoepfe"><button class="k" data-a="ki-weiter"${aus}>KI weitermachen lassen</button></div><p class="klein">Auf Dauer hilft: beim KI-Dienst eine längere Antwort erlauben (in Home Assistant beim AI Task „Maximum tokens“ höher stellen) oder ein stärkeres Modell wählen.` : ''}</p>` : '';
  return `<div class="rede ki"><small>KI</small>
    ${E.rueckfrage ? `<p><b>${esc(E.rueckfrage)}</b></p>` : ''}${E.erklaerung ? `<p>${esc(E.erklaerung)}</p>` : ''}${E.nachgebessert ? `<p class="klein">HomeBrain hat die KI ${E.nachgebessert === 1 ? 'einmal' : E.nachgebessert + '-mal'} selbst nachbessern lassen.</p>` : ''}
    ${(E.aenderungen || []).length ? `<h4>Änderungen am Netz</h4><ul class="punkte">${E.aenderungen.map((a) => `<li>${marke('blau', KI_AKT[a.aktion] || a.aktion)} ${a.text ? esc(a.text) : `${esc(a.art)}${a.name && a.name !== a.id ? ` „${esc(a.name)}“` : ''}`} <code class="klein">${esc(a.id)}</code></li>`).join('')}</ul>` : E.rueckfrage || E.erklaerung ? '' : '<p>Die KI schlägt keine Änderung vor.</p>'}
    ${liste('Das ging nicht', 'schlecht', E.fehler)}${liste('Zum Prüfen (kein Fehler, der Vorschlag gilt trotzdem)', 'warn', E.warnungen)}${liste('Diese Messpunkte fehlen laut KI', '', E.messpunkte_fehlen)}${kurz}${fuss}</div>`;
}
function vKi(D, U) {
  const K = U.ki, M = modell(D.netz), n = K.dialog.length, wartet = n && K.dialog[n - 1].rolle === 'nutzer';
  const denkt = U.laeuft === 'ki-senden' || U.laeuft === 'ki-antwort';
  const letzteKi = K.dialog.map((d) => d.rolle).lastIndexOf('ki');
  const knoten = [...M.rw.fragen || [], ...M.rw.ortsfragen || [], ...M.rw.zustaende || []].slice(0, 8);
  const start = n ? '' : `<div class="ki-start"><p>Schreib unten, was HomeBrain wissen oder besser können soll. Die KI fragt nach, schlägt Änderungen am Netz vor, und du kannst so lange weiterreden, bis es passt. Übernommen wird erst, wenn du „Übernehmen“ drückst.</p>${knoten.length ? `<div class="knoepfe">${knoten.map((k) => `<button class="k" data-a="ki-start" data-id="${esc(k.id)}">„${esc(k.name || k.id)}“ verbessern</button>`).join('')}</div>` : ''}</div>`;
  const faden = K.dialog.map((d, i) => kiRunde(D, U, M, d, i, i === letzteKi)).join('');
  const uebern = K.dialog.some((d) => d.uebernommen);
  const fokus = K.fokus ? `<p class="hinweis">${K.fokus.art === 'zustand' ? 'Neues Gedächtnis' : 'Neue Frage'} „${esc(K.fokus.name)}“: ${uebern ? 'jetzt im Netz.' : 'noch nicht im Netz. Sie kommt erst mit „Übernehmen“ hinein; vorher kannst du sie nachrechnen und im Netz ansehen.'}</p>` : '';
  const nf = n ? '' : `<section class="karte"><header><h2>Neue Frage anlegen</h2><small>und mit der KI ins Netz einbauen</small></header><div class="karte-in">
      <p class="klein">Gib der Frage einen Namen und schreib in einem Satz, was sie erkennen soll. Die KI schlägt vor, woraus sie schließt und welche anderen Knoten sie nutzen. Ein Gedächtnis merkt sich einen Wert, bis etwas dagegen spricht oder ein Auslöser ihn loslässt.</p>
      <div class="feld"><label class="fl" for="nf-art">Art</label><select id="nf-art" data-ki="nfArt"><option value="frage"${K.nfArt === 'frage' ? ' selected' : ''}>Ja/Nein-Frage</option><option value="zustand"${K.nfArt === 'zustand' ? ' selected' : ''}>Gedächtnis (mehrere Werte)</option></select></div>
      <div class="feld"><label class="fl" for="nf-name">Name</label><input type="text" id="nf-name" data-ki="nfName" value="${esc(K.nfName)}" placeholder="zum Beispiel: Jemand liest" autocomplete="off"></div>
      <div class="feld"><label class="fl" for="nf-was">Was soll sie erkennen?</label><textarea id="nf-was" data-ki="nfWas" rows="2" placeholder="zum Beispiel: Ich sitze abends mit Licht auf dem Sofa und lese.">${esc(K.nfWas)}</textarea></div>
      <div class="feld"><label class="fl" for="nf-werte">Nur für ein Gedächtnis: mögliche Werte, durch Komma getrennt</label><input type="text" id="nf-werte" data-ki="nfWerte" value="${esc(K.nfWerte)}" placeholder="zum Beispiel: daheim, fort" autocomplete="off"></div>
      <div class="knoepfe"><button class="k haupt" data-a="nf-anlegen"${U.laeuft ? ' disabled' : ''}>Anlegen und mit der KI einbauen</button></div></div></section>`;
  const offen = denkt ? `<div class="rede ki denkt"><small>KI</small><p>Die KI denkt nach … Das kann eine Minute dauern.</p></div>` : wartet ? `<div class="rede ki"><small>Noch keine Antwort</small>${K.keinDienst ? `<p class="hinweis">${esc(K.keinDienst)}</p>` : '<p>Auf deine letzte Nachricht gibt es noch keine Antwort.</p>'}<div class="knoepfe"><button class="k haupt" data-a="ki-nochmal"${U.laeuft ? ' disabled' : ''}>Noch einmal senden</button></div><p class="klein">Du kannst unter „Einstellungen“ einen anderen KI-Dienst wählen oder unter „Was geht an die KI?“ die Anfrage kopieren und die Antwort von Hand einfügen.</p></div>` : '';
  const chips = K.vorschlaege.length ? `<div class="chips">${K.vorschlaege.map((v) => `<span class="chip">Messgröße: ${esc(kiQuelleName(D, v))}<button class="x" data-a="ki-vor-weg" data-id="${esc(v)}" aria-label="${esc(kiQuelleName(D, v))} entfernen">×</button></span>`).join('')}</div>` : '';
  const sucher = K.sucheOffen ? `<div class="sucher"><div class="feld"><label class="fl" for="ki-suche">Welche Messgröße soll helfen? Suche nach Name oder Entität</label><input type="text" id="ki-suche" data-ki="suche" value="${esc(K.suche)}" placeholder="zum Beispiel: Sofa" autocomplete="off"></div><div id="ki-treffer">${kiTreffer(D, K)}</div></div>` : '';
  const X = D.dienste || {}, A = K.anfrage;
  const ohne = A ? (A.legende || []).filter((l) => !l.bezeichnung).length : 0;
  const leg = A ? [...(A.legende || [])].sort((x, y) => (y.weggelassen || []).length - (x.weggelassen || []).length) : [];
  return `<div class="stapel">${nf}
    <section class="karte"><header><h2>Gespräch mit der KI</h2>${n ? `<small><button class="k leise" data-a="ki-neu"${U.laeuft ? ' disabled' : ''}>Neues Gespräch</button></small>` : '<small>Netz beginnen, erweitern, verbessern</small>'}</header><div class="karte-in">
      ${fokus}${start}${n || denkt ? `<div class="gespraech">${faden}${offen}</div>` : ''}<span id="ki-ende"></span>
      <div class="verfasser">${chips}
        <div class="feld"><label class="fl" for="ki-text">${n ? 'Deine Antwort oder dein nächster Wunsch' : 'Was soll HomeBrain wissen oder besser können?'}</label><textarea id="ki-text" data-ki="text" rows="3" placeholder="${n ? 'Zum Beispiel: Nimm dafür lieber die Zone am Sofa. Oder: Das stimmt nachts nicht.' : 'Zum Beispiel: Ich möchte wissen, ob gerade jemand am Schreibtisch arbeitet.'}">${esc(K.text)}</textarea></div>
        ${sucher}
        <div class="knoepfe"><button class="k" data-a="ki-suche-auf" aria-expanded="${K.sucheOffen}">${K.sucheOffen ? 'Suche schließen' : 'Messgröße dazunehmen'}</button><span class="rechts"><button class="k haupt" data-a="ki-senden"${U.laeuft || wartet ? ' disabled' : ''}>${denkt ? 'Die KI denkt nach …' : 'Senden'}</button></span></div>
        <p class="klein">Die KI bekommt keine Namen: Personen, Räume und Geräte gehen als Schlüssel hinaus. Senden geht auch mit Strg+Eingabe (Mac: ⌘+Eingabe).</p>
      </div></div></section>
    <section class="karte"><div class="karte-in">
      <details class="json" id="ki-einst"><summary>Einstellungen: KI-Dienst und was mitgeht</summary><div class="innen">
        ${dienstBlock(D, U)}
        <label class="haken"><input type="checkbox" data-ki="mitNetz"${K.mitNetz ? ' checked' : ''}>bestehendes Netz mitgeben (zum Verbessern und Erweitern)</label>
        <label class="haken"><input type="checkbox" data-ki="mitDaten"${K.mitDaten ? ' checked' : ''}>Datenauszug mitgeben (Prüfpunkte, Kennzahlen, Bewertung der Messpunkte, Kandidaten)</label></div></details>
      <details class="json" id="ki-sicht"><summary>Was geht an die KI? Ansehen, kopieren, von Hand arbeiten</summary><div class="innen">
        <p class="klein">Hier siehst du genau den Text, der hinausginge, mit deiner Nachricht aus dem Feld oben. Zu jedem Sensor bekommt die KI Art, Raum (als Schlüssel) und eine Beschreibung aus harmlosen Wörtern wie „Zone“, „Sofa“, „Tür“. Alles andere aus dem Namen bleibt im Haus.</p>
        <div class="knoepfe"><button class="k" data-a="ki-anfrage"${U.laeuft ? ' disabled' : ''}>${U.laeuft === 'ki-anfrage' ? 'Lädt …' : 'Zeigen, was an die KI geht'}</button>${A ? `<button class="k" data-a="ki-kopieren">Anfrage kopieren</button>` : ''}</div>
        ${A ? `<details class="json" id="ki-anf"><summary>Anfrage (${esc(A.zeichen)} Zeichen, ${esc(A.schluessel)} Schlüssel)</summary><pre id="ki-anfrage-text">${esc(A.anfrage)}</pre></details>
        <details class="json" id="ki-leg"><summary>Was weiß die KI über welchen Sensor? (${leg.length} Sensoren, ${ohne} ohne Beschreibung)</summary>
          <p class="klein">Spalte „bleibt im Haus“: Wörter aus dem Namen, die nicht hinausgehen. Steht dort ein harmloses Wort, das der KI helfen würde (etwa der Name einer Zone), kannst du es unten erlauben.</p>
          <div class="rollen hoch"><table><thead><tr><th>Schlüssel</th><th>Name</th><th>Das sieht die KI</th><th>Bleibt im Haus</th></tr></thead><tbody>${leg.map((l) => `<tr><td><code>${esc(l.schluessel)}</code></td><td>${esc(l.name)}<br><code>${esc(l.klartext)}</code></td><td>${l.bezeichnung ? esc(l.bezeichnung) : '<span class="klein">nur Art und Raum</span>'}</td><td class="klein">${esc((l.weggelassen || []).join(', '))}</td></tr>`).join('')}</tbody></table></div></details>` : ''}
        <div class="feld"><label class="fl" for="ki-woerter">Diese Wörter dürfen zusätzlich an die KI (durch Komma getrennt, keine Namen von Personen)</label><textarea id="ki-woerter" data-ki="woerterText" rows="2" placeholder="zum Beispiel: leseecke, hochbett">${esc(K.woerterText === null ? (X.woerter || []).join(', ') : K.woerterText)}</textarea></div>
        <div class="knoepfe"><button class="k" data-a="ki-woerter"${U.laeuft || K.woerterText === null ? ' disabled' : ''}>Wörter speichern</button></div>
        <h4>Ohne KI-Dienst arbeiten</h4>
        <p class="klein">Anfrage zeigen und kopieren, einer KI deiner Wahl geben, ihre Antwort hier einfügen.</p>
        <div class="feld"><label class="fl" for="ki-antwort">Antwort der KI einfügen</label><textarea id="ki-antwort" data-ki="antwortText" rows="4">${esc(K.antwortText)}</textarea></div>
        <div class="knoepfe"><button class="k" data-a="ki-antwort"${U.laeuft ? ' disabled' : ''}>Eingefügte Antwort lesen</button></div></div></details>
    </div></section></div>`;
}

/* ---------- Ansicht: Verlauf ---------- */
function vVerlauf(D, U) {
  const M = modell(D.netz), W = (D.netz && D.netz.warnungen) || [], V = D.verlauf || [];
  const AKT = { setzen: 'Ganzes Regelwerk ersetzt', aendern: 'Geändert', hinzufuegen: 'Neu', entfernen: 'Entfernt', zuruecknehmen: 'Zurückgenommen' };
  return `<div class="stapel">
    <section class="karte"><header><h2>Warnungen der Prüfung</h2><small>${W.length} offen</small></header>${W.length ? W.map((w) => `<div class="posten">${marke('warn', 'Warnung')}<p>${esc(w)}</p></div>`).join('') : leer('Keine Warnungen. Das Regelwerk ist in Ordnung.')}</section>
    <section class="karte"><header><h2>Verlauf</h2><small>${V.length} Einträge, Version ${esc(M.rw.version === undefined ? '–' : M.rw.version)}</small></header>
    ${V.length ? V.map((v) => `<div class="verlauf-zeile"><span class="klein">${zeit(v.zeit)}${v.wer ? '<br>' + esc(v.wer) : ''}</span><span class="vt"><b>${esc(AKT[v.aktion] || v.aktion)}</b>${v.art && v.art !== 'regelwerk' ? ` ${esc(v.art)} <code>${esc(v.id)}</code>` : ''}${v.grund ? `<br><span class="klein">${esc(v.grund)}</span>` : ''}</span><button class="k" data-a="zurueck" data-nr="${esc(v.nr)}"${U.laeuft ? ' disabled' : ''}>Zurücknehmen</button></div>`).join('') : leer('Noch keine Änderungen.')}</section></div>`;
}

/* ---------- KI-Dienste ---------- */
function dienstAktuell(D, K) { return K.dienst || (D.dienste && D.dienste.standard) || 'ha'; }
function dienstBlock(D, U) {
  const K = U.ki, X = { ha: [], eigene: [], standard: 'ha', ha_verfuegbar: false, ...(D.dienste || {}) }, akt = dienstAktuell(D, K), N = K.neu;
  const opts = [['ha', 'Home Assistant (dort eingestellter KI-Dienst)' + (X.ha_verfuegbar ? '' : ', nicht eingerichtet')], ...X.ha.map((h) => ['ha:' + h.entity_id, 'Home Assistant: ' + h.name]), ...X.eigene.map((e) => ['eigen:' + e.id, 'Eigener Dienst: ' + (e.name || e.id)])];
  const ARTEN = { anthropic: 'Anthropic (Claude)', openai: 'OpenAI-kompatibel (auch lokale Dienste)' };
  const zeilen = X.eigene.map((e) => `<tr><td>${esc(e.name || e.id)}<br><code>${esc(e.id)}</code></td><td>${esc(ARTEN[e.art] || e.art)}</td><td>${esc(e.modell)}</td><td>${e.token_gesetzt ? marke('gut', 'Token gespeichert') : marke('neutral', 'ohne Token')}</td><td><button class="k" data-a="kd-loeschen" data-id="${esc(e.id)}">Löschen</button></td></tr>`).join('');
  const tf = (f, text, typ, platz) => `<div class="feld"><label class="fl" for="kd-${f}">${esc(text)}</label><input type="${typ || 'text'}" id="kd-${f}" data-kd="${f}" value="${esc(N[f] || '')}" placeholder="${esc(platz || '')}" autocomplete="off"></div>`;
  return `<div class="feld"><label class="fl" for="ki-dienst">Welcher KI-Dienst soll antworten?</label><select id="ki-dienst" data-ki="dienst">${opts.map(([v, t]) => `<option value="${esc(v)}"${v === akt ? ' selected' : ''}>${esc(t)}</option>`).join('')}</select></div>
    <details class="json"><summary>Eigene KI-Dienste verwalten (${X.eigene.length})</summary>
      ${zeilen ? `<table><thead><tr><th>Dienst</th><th>Art</th><th>Modell</th><th>Token</th><th></th></tr></thead><tbody>${zeilen}</tbody></table>` : '<p class="klein">Noch kein eigener Dienst eingetragen.</p>'}
      <h4>Dienst eintragen oder ändern</h4>
      <p class="klein">Das Token bleibt in Home Assistant gespeichert und wird hier nie wieder angezeigt. Ein leeres Token-Feld lässt ein gespeichertes Token stehen. Auch ein eigener Dienst bekommt nur die umgeschlüsselte Anfrage.</p>
      ${tf('kennung', 'Kennung (klein, ohne Leerzeichen)', 'text', 'mein_dienst')}${tf('name', 'Name', 'text', 'Mein KI-Dienst')}
      <div class="feld"><label class="fl" for="kd-art">Art</label><select id="kd-art" data-kd="art">${Object.keys(ARTEN).map((a) => `<option value="${a}"${N.art === a ? ' selected' : ''}>${esc(ARTEN[a])}</option>`).join('')}</select></div>
      ${tf('url', 'Adresse (nur bei OpenAI-kompatibel)', 'text', 'https://…/v1')}${tf('modell', 'Modell', 'text', 'claude-opus-5-5')}${tf('token', 'Token (API-Schlüssel)', 'password', '')}
      <div class="knoepfe"><button class="k" data-a="kd-speichern"${U.laeuft ? ' disabled' : ''}>Dienst speichern</button></div>
    </details>`;
}

/* ---------- Ansicht: Auffälliges und Nachfragen ---------- */
const AUFF = { unklar: 'Antwort unklar', schwach: 'Antwort unsicher', widerspruch: 'Sensoren widersprechen sich', flattern: 'Antwort springt hin und her', quelle_aus: 'Sensor ausgefallen', trifft_selten: 'Antwort ist oft falsch' };
function auffListe(D, nurMassiv) {
  const L = ((D.auff && D.auff.liste) || []).map((x, i) => ({ ...x, i })).filter((x) => !nurMassiv || x.massiv);
  return L.map((x) => `<div class="verlauf-zeile"><span>${marke(x.massiv ? 'schlecht' : 'warn', AUFF[x.art] || x.art)}</span><span class="vt"><b>${esc(x.name)}</b><br><span class="klein">${esc(x.text)} · seit ${x.dauer_min >= 90 ? Math.round(x.dauer_min / 60) + ' Stunden' : x.dauer_min + ' Minuten'}${x.nachgefragt ? ' · nachgefragt' : ''}</span></span><button class="k" data-a="auff-ki" data-i="${x.i}">Mit KI ansehen</button></div>`).join('');
}
function vAuff(D, U) {
  const A = { liste: [], einstellungen: {}, notify_dienste: [], ...(D.auff || {}) }, E = U.es || A.einstellungen || {};
  const haken = (f, t) => `<label class="haken"><input type="checkbox" data-es="${f}"${E[f] ? ' checked' : ''}>${esc(t)}</label>`;
  const zahl = (f, t, einheit) => `<div class="feld"><label class="fl" for="es-${f}">${esc(t)}</label><span class="mit-einheit"><input type="number" id="es-${f}" data-es="${f}" value="${esc(E[f])}" min="0"><span>${esc(einheit)}</span></span></div>`;
  const uhr = (f, t) => `<div class="feld"><label class="fl" for="es-${f}">${esc(t)}</label><input type="time" id="es-${f}" data-es="${f}" value="${esc(E[f] || '')}"></div>`;
  const dienste = ['', ...(A.notify_dienste || [])];
  if (E.notify && !dienste.includes(E.notify)) dienste.push(E.notify);
  return `<div class="stapel">
    <section class="karte"><header><h2>Was gerade auffällt</h2><small>${A.liste.length === 1 ? '1 Eintrag' : A.liste.length + ' Einträge'}, geprüft wird jede Minute</small></header>${auffListe(D) || leer('Nichts Auffälliges. Alle Antworten sind klar genug, kein Sensor ist ausgefallen.')}
      <div class="karte-in"><p class="klein">„Mit KI ansehen“ öffnet den KI-Dialog mit dieser Auffälligkeit als Ziel, samt Netz und Datenauszug. Gesendet wird erst, wenn du es dort auslöst.</p></div></section>
    <section class="karte"><header><h2>Melden und nachfragen</h2><small>HomeBrain schaltet nichts. Es kann nur Bescheid geben und fragen.</small></header><div class="karte-in">
      ${haken('melden', 'Massive Auffälligkeiten als Mitteilung in Home Assistant anzeigen')}
      ${haken('nachfragen_unklar', 'Bei unklarer oder unsicherer Antwort einmal nachfragen')}
      ${haken('nachfragen_widerspruch', 'Bei langem Widerspruch der Sensoren einmal nachfragen')}
      <div class="feld"><label class="fl" for="es-notify">Wohin geht die Nachfrage? (Benachrichtigung mit Antwort-Knöpfen)</label><select id="es-notify" data-es="notify">${dienste.map((d) => `<option value="${esc(d)}"${(E.notify || '') === d ? ' selected' : ''}>${d ? esc(d) : 'nirgends (keine Nachfrage)'}</option>`).join('')}</select></div>
      ${zahl('unklar_nach_min', 'Unklar oder unsicher gilt als auffällig nach', 'Minuten')}${zahl('widerspruch_nach_min', 'Widerspruch gilt als auffällig nach', 'Minuten')}
      ${zahl('schwach_unter', 'Unsicher heißt: Sicherheit unter', '%')}${zahl('hoechstens_pro_tag', 'Höchstens so viele Nachfragen am Tag', 'Stück')}
      ${uhr('ruhe_von', 'Ruhezeit von (keine Nachfragen)')}${uhr('ruhe_bis', 'Ruhezeit bis')}
      <p class="klein">Gefragt wird je Auffälligkeit nur einmal. Deine Antwort zählt wie „Stimmt nicht“: Sie wird Rückmeldung und Prüfpunkt. Für eigene Wege (zum Beispiel Sprachausgabe) gibt es das Ereignis <code>homebrain_nachfrage</code>.</p>
      <div class="knoepfe"><button class="k haupt" data-a="es-speichern"${U.laeuft || !U.es ? ' disabled' : ''}>Einstellungen speichern</button></div></div></section></div>`;
}

const REITER = [['antworten', 'Antworten'], ['netz', 'Netz'], ['messen', 'Messen'], ['messpunkte', 'Messpunkte'], ['auffaellig', 'Auffälliges'], ['ki', 'KI-Dialog'], ['verlauf', 'Verlauf']];
const ANSICHT = { antworten: vAntworten, netz: vNetz, messen: vMessen, messpunkte: vMesspunkte, auffaellig: vAuff, ki: vKi, verlauf: vVerlauf };
const neuerZustand = () => ({ reiter: 'antworten', offen: new Set(), rueck: null, wahl: null, vorschau: null, entwurf: null, laeuft: null, ki: { text: '', vorschlaege: [], suche: '', sucheOffen: false, woerterText: null, mitNetz: true, mitDaten: false, dialog: [], anfrage: null, antwortText: '', keinDienst: false, dienst: '', nfArt: 'frage', nfName: '', nfWas: '', nfWerte: '', fokus: null, fokusBasis: null, neu: { kennung: '', name: '', art: 'anthropic', url: '', modell: '', token: '' } }, es: null });

const STIL = `
:host{--hb-akzent:var(--hw18-info,var(--primary-color,#0277bd));--hb-fokus:var(--accent-color,var(--hb-akzent));--hb-karte:var(--hw18-l1,var(--card-background-color,#fff));--hb-element:var(--hw18-l3,var(--card-background-color,#fff));--hb-bg:var(--hw18-l0,var(--primary-background-color,#f1f3f6));--hb-flaeche:var(--hw18-l2,var(--secondary-background-color,#edf0f4));--hb-text:var(--hw18-text,var(--primary-text-color,#1a1f25));--hb-text2:var(--hw18-text-2,var(--secondary-text-color,#5a6671));--hb-linie:var(--hw18-edge,var(--divider-color,#dce1e7));--hb-gut:var(--hw18-ok,var(--success-color,#2e7d32));--hb-warn:var(--hw18-warn,var(--warning-color,#a86400));--hb-schlecht:var(--hw18-bad,var(--error-color,#c62828));--hb-gegen:var(--accent-color,#c8772a);--hb-auf:var(--hw18-on-solid,var(--text-primary-color,#fff));
 --hb-erhaben:var(--hw18-raised,0 1px 3px rgba(0,0,0,.16),0 0 0 1px var(--hb-linie));--hb-erhaben-s:var(--hw18-raised-s,0 1px 2px rgba(0,0,0,.14),0 0 0 1px var(--hb-linie));--hb-erhaben-hi:var(--hw18-raised-hi,0 4px 14px rgba(0,0,0,.22));--hb-gedrueckt:var(--hw18-pressed,inset 0 2px 4px rgba(0,0,0,.2));--hb-mulde:var(--hw18-well,inset 0 1px 3px rgba(0,0,0,.14));--hb-mono:ui-monospace,"SF Mono","Roboto Mono",Menlo,Consolas,monospace;
 display:block;min-height:100vh;background:var(--hb-bg);color:var(--hb-text);font-family:var(--paper-font-body1_-_font-family,Roboto,"Segoe UI",system-ui,sans-serif);font-size:14px;line-height:1.45;font-variant-numeric:tabular-nums}
*{box-sizing:border-box}
.seite{max-width:1280px;margin:0 auto;padding:16px 16px 40px;display:flex;flex-direction:column;gap:16px}.seite.breit{max-width:none}
h1,h2,h3,h4,p{margin:0}h2{font-size:20px;font-weight:500}h3{font-size:16px;font-weight:500}
h4{font-size:12px;font-weight:500;color:var(--hb-text2);text-transform:uppercase;letter-spacing:.06em}
code{font-family:var(--hb-mono);font-size:11.5px;color:var(--hb-text2);overflow-wrap:anywhere}
small,.klein{font-size:12px;color:var(--hb-text2)}.rand{padding:8px 16px 12px}
:focus-visible{outline:3px solid var(--hb-fokus);outline-offset:2px}
.kopf{display:flex;flex-wrap:wrap;align-items:center;gap:6px 12px}.kopf h1{font-size:19px;font-weight:500}
.kopf .stand{color:var(--hb-text2);font-size:12.5px}.kopf .rechts{margin-left:auto}
.menue{display:none;background:none;border:0;color:var(--hb-text);font-size:22px;line-height:1;padding:4px 8px;cursor:pointer}
:host(.schmal) .menue{display:block}
.reiter{display:flex;gap:8px;overflow-x:auto;scrollbar-width:none;padding:4px}
.reiter button{flex:none;background:var(--hb-element);border:0;border-radius:99px;box-shadow:var(--hb-erhaben-s);color:var(--hb-text2);font:inherit;font-weight:500;padding:8px 16px;cursor:pointer;white-space:nowrap}
.reiter button[aria-selected="true"]{color:var(--hb-text);box-shadow:var(--hb-gedrueckt);background:color-mix(in srgb,var(--hb-akzent) 14%,var(--hb-element))}
.karte{background:var(--hb-karte);border:0;border-radius:16px;box-shadow:var(--hb-erhaben);min-width:0}
.karte>header{display:flex;flex-wrap:wrap;align-items:baseline;gap:4px 12px;padding:16px 16px 0}.karte>header small{margin-left:auto}
.karte-in{padding:12px 16px 14px;display:flex;flex-direction:column;gap:10px}
.stapel{display:flex;flex-direction:column;gap:12px}
.zwei{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,340px),1fr));gap:12px;align-items:start}
.k{font:inherit;font-weight:500;font-size:14px;color:var(--hb-akzent);background:var(--hb-element);border:0;border-radius:12px;box-shadow:var(--hb-erhaben-s);padding:8px 14px;cursor:pointer;white-space:nowrap}
.k:hover{box-shadow:var(--hb-erhaben)}.k:active{box-shadow:var(--hb-gedrueckt)}.k.haupt{background:var(--hb-akzent);color:var(--hb-auf)}
.k:disabled{opacity:.45;cursor:default}.k.leise{color:var(--hb-text2)}
.knoepfe{display:flex;flex-wrap:wrap;gap:8px}.rollen{overflow-x:auto;min-width:0}
table{border-collapse:collapse;width:100%}th,td{text-align:left;padding:7px 10px;border-bottom:1px solid var(--hb-linie);vertical-align:middle}
th{font-size:11px;font-weight:500;color:var(--hb-text2);text-transform:uppercase;letter-spacing:.05em;white-space:nowrap}
tr:last-child td{border-bottom:0}td.r,th.r{text-align:right}
.marke{display:inline-flex;font-size:12px;border-radius:99px;padding:1px 9px;border:1px solid currentColor;white-space:nowrap}
.marke.gut{color:var(--hb-gut)}.marke.warn{color:var(--hb-warn)}.marke.schlecht{color:var(--hb-schlecht)}.marke.neutral{color:var(--hb-text2)}.marke.blau{color:var(--hb-akzent)}
.ampel{display:inline-flex;align-items:center;gap:6px;white-space:nowrap;font-size:12.5px}.ampel i{width:10px;height:10px;border-radius:50%;background:var(--hb-gut)}
.ampel.gelb i{background:var(--hb-warn);border-radius:2px}.ampel.rot i{background:var(--hb-schlecht);border-radius:0;transform:rotate(45deg)}
.leer{color:var(--hb-text2);padding:14px 16px}
.hinweis{font-size:12.5px;color:var(--hb-warn);border:1px dashed var(--hb-warn);border-radius:8px;padding:6px 10px}.hinweis.schlecht{color:var(--hb-schlecht);border-color:var(--hb-schlecht)}
.antw-liste{list-style:none;margin:0;padding:0}.antw{border-bottom:1px solid var(--hb-linie);padding:12px 16px}.antw:last-child{border-bottom:0}
.antw-kopf{display:grid;grid-template-columns:minmax(0,1.5fr) minmax(0,1.1fr) 110px auto;gap:6px 16px;align-items:center}
.antw-frage{display:flex;flex-direction:column;min-width:0}.antw-frage b{font-weight:500;font-size:14.5px}
.antw-wert{display:flex;flex-direction:column;gap:3px;min-width:0}.wert{font-size:17px;font-weight:500}
.sicher{display:flex;align-items:center;gap:8px;font-size:12px;color:var(--hb-text2);white-space:nowrap}
.mess{flex:1;max-width:120px;height:6px;background:var(--hb-flaeche);border-radius:3px;overflow:hidden}.mess i{display:block;height:100%;background:var(--hb-akzent)}
.antw-seit{color:var(--hb-text2);font-size:12.5px}
@media (max-width:760px){.antw-kopf{grid-template-columns:minmax(0,1fr) auto}.antw-frage,.antw-kopf .knoepfe{grid-column:1/-1}}
.rueck{margin-top:10px;padding:10px 12px;background:var(--hb-flaeche);border-radius:12px;display:flex;flex-wrap:wrap;align-items:center;gap:8px}
.warum{margin-top:10px;padding:10px 12px;background:var(--hb-flaeche);box-shadow:var(--hb-mulde);border-radius:12px;display:flex;flex-direction:column;gap:6px}
.bz{display:grid;grid-template-columns:minmax(0,1fr) 110px 48px;gap:2px 10px;align-items:center}.bz-t{display:flex;flex-direction:column;min-width:0}
.bz-p{text-align:right;font-weight:500}.bz.aus{opacity:.55}
.balken{position:relative;height:8px;background:var(--hb-flaeche);border-radius:2px}
.balken:not(.ganz)::after{content:"";position:absolute;left:50%;top:-2px;bottom:-2px;width:1px;background:var(--hb-text2)}
.balken i{position:absolute;top:0;bottom:0}.balken i.pos{left:50%;background:var(--hb-akzent)}.balken i.neg{right:50%;background:var(--hb-gegen)}.balken.ganz i.pos{left:0}
@media (max-width:480px){.bz{grid-template-columns:minmax(0,1fr) 48px}.bz-t{grid-column:1/-1}}
.summe{font-size:12.5px;border-top:1px dashed var(--hb-linie);padding-top:6px}
.legende{display:flex;flex-wrap:wrap;gap:4px 14px;font-size:12px;color:var(--hb-text2)}.legende span{display:inline-flex;align-items:center;gap:5px}.legende i{width:14px;height:8px;border-radius:2px;display:inline-block}
.netz-layout{display:block}
.hilfe>summary{cursor:pointer;color:var(--hb-akzent);font-size:13px}.hilfe>p{margin-top:6px;max-width:90ch}
.netz{position:relative}.netz-svg{position:absolute;inset:0;overflow:visible}
.spalte-kopf{position:absolute;top:0;font-size:11px;font-weight:500;color:var(--hb-text2);text-transform:uppercase;letter-spacing:.06em;white-space:nowrap}
.kn{position:absolute;text-align:left;background:var(--hb-karte);color:var(--hb-text);border:1px solid var(--hb-linie);border-radius:8px;padding:4px 8px;display:flex;flex-direction:column;justify-content:center;gap:2px;font:inherit;cursor:pointer;overflow:hidden}
.kn:hover{border-color:var(--hb-akzent)}.kn-quelle{background:var(--hb-flaeche)}.kn-frage,.kn-ortsfrage,.kn-zustand{border-width:2px}.kn-zustand{border-radius:22px;padding-inline:14px}
.kn-antwort{background:color-mix(in srgb,var(--hb-akzent) 14%,var(--hb-karte));border-color:transparent}
.kn-n{font-size:15px;line-height:19px;font-weight:500;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
.kn-s{font-size:13px;line-height:17px;color:var(--hb-text2);display:flex;align-items:baseline;gap:6px}.kn-s .punkt{transform:translateY(-1px)}
.punkt{flex:none;width:8px;height:8px;border-radius:50%;border:1.5px solid var(--hb-text2)}.punkt.z-ja{background:var(--hb-akzent);border-color:var(--hb-akzent)}.punkt.z-unb{background:var(--hb-warn);border-color:var(--hb-warn);border-radius:1px}
.kn.sel{border-color:var(--hb-akzent);box-shadow:0 0 0 3px color-mix(in srgb,var(--hb-akzent) 25%,transparent)}
.netz.hat-wahl .kn:not(.an){opacity:.4}
.ka{fill:none;stroke:var(--hb-text2);stroke-width:1.1;opacity:.75}.ka-eingang{stroke-dasharray:3 3}.ka-tor{stroke-dasharray:7 3}.ka.aus{stroke-dasharray:1 4}
.ka.an{stroke:var(--hb-akzent);stroke-width:2;opacity:1}.netz.hat-wahl .ka:not(.an){opacity:.15}
.pille{cursor:pointer}.pille rect{fill:var(--hb-element);stroke:var(--hb-text2)}.pille text{font-size:11px;fill:var(--hb-text);font-family:inherit}
.pille.gr rect{stroke:var(--hb-akzent);stroke-dasharray:3 2}.pille.aus{opacity:.5}.pille:hover rect{stroke:var(--hb-akzent)}
.pille.sel rect{fill:var(--hb-akzent);stroke:var(--hb-akzent)}.pille.sel text{fill:var(--hb-auf)}.netz.hat-wahl .pille:not(.an){opacity:.3}
.gk{position:absolute;display:flex;flex-direction:column;background:var(--hb-element);border:0;border-radius:12px;box-shadow:var(--hb-erhaben-s);overflow:hidden}
.gk:hover{box-shadow:var(--hb-erhaben)}.gk-merkmal{background:var(--hb-flaeche);box-shadow:var(--hb-mulde)}.gk-zustand{border-radius:24px}.gk-ortsfrage{border-radius:12px 24px 24px 12px}
.gk.sel{background:color-mix(in srgb,var(--hb-akzent) 14%,var(--hb-element));box-shadow:var(--hb-gedrueckt),0 0 0 3px var(--hb-fokus)}.netz.hat-wahl .gk:not(.an){opacity:.4}
.gk-kopf{flex:1;min-height:40px;text-align:left;background:none;border:0;color:var(--hb-text);font:inherit;cursor:pointer;padding:6px 10px;display:flex;flex-direction:column;justify-content:center;gap:2px;min-width:0;border-radius:inherit}
.gk-zustand .gk-kopf,.gk-zustand .gk-punkte{padding-inline:16px}
.gk-punkte{display:flex;flex-wrap:wrap;gap:3px;padding:0 9px 6px}
.sp{flex:none;width:14px;height:14px;padding:0;border-radius:50%;border:1.5px solid var(--hb-text2);background:var(--hb-element);cursor:pointer;display:inline-block}
.sp:hover,.sp.sel{box-shadow:0 0 0 3px var(--hb-fokus)}
.sp-pos{background:var(--hb-akzent);border-color:var(--hb-akzent)}.sp-neg{background:var(--hb-gegen);border-color:var(--hb-gegen)}
.sp-ruht{border-style:dashed}.sp-unb{background:var(--hb-warn);border-color:var(--hb-warn);border-radius:2px}.sp-aus{opacity:.35}
.legende b.sp{width:11px;height:11px;cursor:default}.legende i.lg-nw{width:22px;height:0;border-top:2px dashed var(--hb-text2);border-radius:0}
.ka.pos{stroke:var(--hb-akzent)}.ka.neg{stroke:var(--hb-gegen)}.ka-nurwenn{stroke-dasharray:6 4}.ka-loslassen{stroke-dasharray:2 3}
.legende i.lg-los{width:22px;height:0;border-top:2px dotted var(--hb-gegen);border-radius:0}.chip.los{border-color:var(--hb-gegen)}
.ka.spitze{fill:var(--hb-text2);stroke-width:1!important;stroke-dasharray:none}.ka.spitze.pos{fill:var(--hb-akzent)}.ka.spitze.neg{fill:var(--hb-gegen)}.ka.spitze.an{fill:var(--hb-akzent)}
.pille-nurwenn rect{stroke-dasharray:4 3}
.editor{position:fixed;z-index:5;top:16px;right:16px;bottom:16px;width:min(400px,calc(100vw - 32px));overflow:auto;box-shadow:var(--hb-erhaben-hi)}
:host(.schmal) .editor{top:auto;left:8px;right:8px;bottom:8px;width:auto;max-height:52vh}
.regler{display:flex;flex-direction:column;gap:2px}.regler label,.fl{display:flex;justify-content:space-between;gap:8px;font-size:12.5px;color:var(--hb-text2)}
.regler output{color:var(--hb-text);font-weight:500;font-size:14px}input[type=range]{width:100%;accent-color:var(--hb-akzent);margin:2px 0}
.feld{display:flex;flex-direction:column;gap:3px;min-width:0}
input[type=text],input[type=number],textarea{font:inherit;color:var(--hb-text);background:var(--hb-flaeche);border:0;box-shadow:var(--hb-mulde);border-radius:12px;padding:8px 10px;min-width:0;width:100%}
textarea{resize:vertical}.mit-einheit{display:flex;align-items:center;gap:8px}.mit-einheit span{color:var(--hb-text2);font-size:12.5px;white-space:nowrap}
.chips{display:flex;flex-wrap:wrap;gap:5px}.chip{font-size:12px;background:var(--hb-flaeche);border-radius:99px;padding:2px 10px}
.schritte{margin:0;padding-left:20px}.beob{display:flex;flex-direction:column;gap:4px;border-top:1px solid var(--hb-linie);padding-top:8px}.beob b{font-weight:500}
.kliste{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:4px}.kliste li{display:flex;justify-content:space-between;gap:10px;font-size:13px;background:var(--hb-flaeche);border-radius:12px;padding:6px 10px}.kliste li span:last-child{color:var(--hb-text2);white-space:nowrap}
pre{margin:0;font-family:var(--hb-mono);font-size:11.5px;background:var(--hb-flaeche);border-radius:8px;padding:10px;overflow:auto;max-height:320px;white-space:pre-wrap;overflow-wrap:anywhere}
details.json>summary{cursor:pointer;color:var(--hb-akzent);font-size:12.5px}details.json>pre{margin-top:6px}
select,input[type=time],input[type=password]{font:inherit;color:var(--hb-text);background:var(--hb-flaeche);border:0;box-shadow:var(--hb-mulde);border-radius:12px;padding:8px 10px;min-width:0;width:100%}
.haken{display:flex;align-items:center;gap:6px;font-size:13px}.haken input{accent-color:var(--hb-akzent)}
.posten{border-bottom:1px solid var(--hb-linie);padding:12px 16px;display:flex;flex-direction:column;gap:6px;align-items:flex-start}.posten:last-child{border-bottom:0}
.verlauf-zeile{display:grid;grid-template-columns:104px minmax(0,1fr) auto;gap:4px 12px;align-items:center;padding:9px 16px;border-bottom:1px solid var(--hb-linie)}.verlauf-zeile:last-child{border-bottom:0}.verlauf-zeile b{font-weight:500}
@media (max-width:560px){.verlauf-zeile{grid-template-columns:minmax(0,1fr) auto}.verlauf-zeile .vt{grid-column:1/-1;grid-row:2}}
.gespraech{display:flex;flex-direction:column;gap:8px}.rede{border-radius:8px;padding:8px 12px;background:var(--hb-flaeche);max-width:72ch}.rede.ich{align-self:flex-end;background:color-mix(in srgb,var(--hb-akzent) 14%,var(--hb-karte))}
.rede{display:flex;flex-direction:column;gap:6px}.rede.ki{align-self:flex-start;max-width:min(100%,86ch)}.rede.ki:has(table){align-self:stretch;max-width:100%}.rede.denkt{color:var(--hb-text2)}.rede>small{font-weight:500}
.ki-start{display:flex;flex-direction:column;gap:10px}.verfasser{display:flex;flex-direction:column;gap:8px;border-top:1px solid var(--hb-linie);padding-top:12px}
.knoepfe .rechts{margin-left:auto}.innen{display:flex;flex-direction:column;gap:10px;padding-top:10px}.rollen.hoch{max-height:360px;overflow:auto}
.chip .x{font:inherit;background:none;border:0;color:var(--hb-text2);cursor:pointer;padding:0 0 0 6px;line-height:1}.chip .x:hover{color:var(--hb-schlecht)}
.sucher{display:flex;flex-direction:column;gap:6px;background:var(--hb-flaeche);border-radius:12px;padding:10px 12px}.sucher input[type=text]{background:var(--hb-karte)}
.treffer{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:4px;max-height:300px;overflow:auto}
.tr{width:100%;display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:2px 12px;text-align:left;font:inherit;color:var(--hb-text);background:var(--hb-element);border:0;box-shadow:var(--hb-erhaben-s);border-radius:12px;padding:8px 12px;cursor:pointer}
.tr:hover{box-shadow:var(--hb-erhaben)}.tr span:first-child{display:flex;flex-direction:column;min-width:0}.tr b{font-weight:500}
.punkte{margin:0;padding-left:18px;display:flex;flex-direction:column;gap:4px}.punkte.schlecht{color:var(--hb-schlecht)}.punkte.warn{color:var(--hb-warn)}
#meldung{position:fixed;left:50%;transform:translateX(-50%);bottom:18px;background:var(--hb-text);color:var(--hb-bg);border-radius:8px;padding:9px 16px;font-size:13px;max-width:calc(100vw - 32px);opacity:0;pointer-events:none;transition:opacity .2s;z-index:10}
.nz-leiste{display:flex;flex-wrap:wrap;gap:8px;align-items:center}.nz-leiste input[type=search]{flex:1 1 220px;max-width:340px;font:inherit;color:var(--hb-text);background:var(--hb-flaeche);border:0;box-shadow:var(--hb-mulde);border-radius:12px;padding:8px 10px}
.nz-gruppe{display:inline-flex;flex-wrap:wrap;gap:6px}.nz-zoom .k{min-width:42px}
.nz-art{font:inherit;font-size:13px;border:0;border-radius:99px;padding:6px 12px;cursor:pointer;background:var(--hb-element);color:var(--hb-text2);box-shadow:var(--hb-erhaben-s);text-decoration:line-through}
.nz-art[aria-pressed="true"]{color:var(--hb-text);text-decoration:none;background:color-mix(in srgb,var(--hb-akzent) 14%,var(--hb-element));box-shadow:var(--hb-gedrueckt)}
.nz-graf{width:100%;height:max(420px,calc(100vh - 330px));background:var(--hb-flaeche);box-shadow:var(--hb-mulde);border-radius:12px;overflow:hidden;position:relative}
.gv{touch-action:none;cursor:grab;user-select:none;-webkit-user-select:none;--nz-frage:#2f6fdb;--nz-ort:#12917f;--nz-zust:#8b52d6;--nz-mm:#a3712a;--nz-pos:var(--hb-gut);--nz-neg:var(--hb-gegen)}.gv.zieht{cursor:grabbing}.gv svg{position:absolute;left:0;top:0;transform-origin:0 0;overflow:visible}
.gv g.node,.gv g.edge{cursor:pointer}.gv text{fill:var(--hb-text)}
.gv g.node path,.gv g.node polygon,.gv g.node polyline,.gv g.node ellipse{fill:var(--hb-element);stroke:var(--hb-text2);stroke-width:1.3px}
.gv g.node.kn{--f:var(--nz-frage)}.gv g.node.ortsfrage{--f:var(--nz-ort)}.gv g.node.zustand{--f:var(--nz-zust)}.gv g.node.merkmal{--f:var(--nz-mm)}
.gv g.node.kn path,.gv g.node.kn polygon{stroke:var(--f);stroke-width:1.6px;fill:color-mix(in srgb,var(--f) 10%,var(--hb-element))}.gv g.node.zustand path{stroke-width:2.8px}
.gv g.node.kn.ja path,.gv g.node.kn.ja polygon{fill:color-mix(in srgb,var(--f) 34%,var(--hb-element))}
.gv g.node.kn.unb path,.gv g.node.kn.unb polygon{stroke-dasharray:5 3}.gv g.node.aus{opacity:.5}
.gv g.node.buendel path,.gv g.node.buendel polygon{fill:var(--hb-flaeche);stroke-dasharray:4 3;stroke-width:1px}.gv g.node.buendel text{fill:var(--hb-text2)}
.gv g.node.buendel.pos path,.gv g.node.buendel.pos polygon{stroke:var(--nz-pos);stroke-dasharray:none}.gv g.node.buendel.neg path,.gv g.node.buendel.neg polygon{stroke:var(--nz-neg)}
.gv g.node.sensor text{fill:var(--hb-text2)}.gv g.node.sensor :is(ellipse,polygon){stroke-width:1.4px}
.gv g.node.sensor.pos :is(ellipse,polygon){fill:var(--nz-pos);stroke:var(--nz-pos)}.gv g.node.sensor.neg :is(ellipse,polygon){fill:var(--nz-neg);stroke:var(--nz-neg)}
.gv g.node.sensor.unb :is(ellipse,polygon){fill:var(--hb-warn);stroke:var(--hb-warn)}.gv g.node.sensor.ruht :is(ellipse,polygon){stroke-dasharray:3 2}.gv g.node.sensor.aus{opacity:.4}
.gv g.edge path{stroke:var(--hb-text2);fill:none;opacity:.8}.gv g.edge polygon{fill:var(--hb-text2);stroke:var(--hb-text2)}
.gv g.edge.pos path{stroke:var(--nz-pos)}.gv g.edge.pos polygon{fill:var(--nz-pos);stroke:var(--nz-pos)}
.gv g.edge.neg path,.gv g.edge.loslassen path{stroke:var(--nz-neg)}.gv g.edge.neg polygon,.gv g.edge.loslassen polygon{fill:var(--nz-neg);stroke:var(--nz-neg)}
.gv g.edge.wirkt path{opacity:1}.gv g.edge.still path,.gv g.edge.still polygon{opacity:.3}.gv g.edge.bk.still path{opacity:.35}.gv g.edge.aus{opacity:.35}
.gv g.edge text{paint-order:stroke;stroke:var(--hb-flaeche);stroke-width:3px;stroke-linejoin:round}.gv g.edge.still text{fill:var(--hb-text2)}
.gv.mittel g.edge.still:not(.an) text,.gv.mittel g.edge.sk:not(.an) text{display:none}
.gv.fern g.edge text,.gv.fern g.node.sensor text{display:none}.gv.fern g.edge.an text{display:inline}.gv.fern g.edge.still:not(.an){opacity:.45}
.gv .blass{opacity:.13}.gv .blass.edge.still{opacity:.06}.gv g.node.sel path,.gv g.node.sel polygon,.gv g.node.sel ellipse{stroke:var(--hb-fokus);stroke-width:4px}
.gv g.edge.sel path{stroke:var(--hb-fokus);stroke-width:4px;opacity:1}.gv g.edge.an path,.gv g.edge.an polygon{opacity:1}
.gv g.node.treffer path,.gv g.node.treffer polygon,.gv g.node.treffer ellipse{stroke:var(--hb-warn);stroke-width:4px;stroke-dasharray:none}
.nz-info{min-height:1.45em}
.legende{flex-direction:column;gap:6px;--nz-frage:#2f6fdb;--nz-ort:#12917f;--nz-zust:#8b52d6;--nz-mm:#a3712a;--nz-pos:var(--hb-gut);--nz-neg:var(--hb-gegen)}.legende>div{display:flex;flex-wrap:wrap;gap:4px 14px;align-items:center}.legende em{font-style:normal;font-weight:600;min-width:74px;color:var(--hb-text)}
.legende i.lg-kn{--f:var(--nz-frage);width:16px;height:11px;border:1.6px solid var(--f);border-radius:3px;background:color-mix(in srgb,var(--f) 10%,var(--hb-element))}.legende i.lg-ort{--f:var(--nz-ort);border-radius:3px 8px 8px 3px}.legende i.lg-zust{--f:var(--nz-zust);border-radius:7px;border-width:2.6px}
.legende i.lg-mm{--f:var(--nz-mm);border-radius:0}.legende i.lg-ja{background:color-mix(in srgb,var(--f) 34%,var(--hb-element))}.legende i.lg-unb{border-color:var(--hb-text2);border-style:dashed}
.legende i.lg-dick{width:22px;height:0;border-top:5px solid var(--hb-text2);border-radius:0}.legende i.lg-still{opacity:.35}.legende b.sz{font-weight:400;font-size:13px;line-height:1;color:var(--hb-text2)}
.legende .sp-pos{background:var(--nz-pos);border-color:var(--nz-pos)}.legende .sp-neg{background:var(--nz-neg);border-color:var(--nz-neg)}
.nz-art.nz-frage[aria-pressed="true"]{background:color-mix(in srgb,#2f6fdb 16%,var(--hb-element))}.nz-art.nz-ortsfrage[aria-pressed="true"]{background:color-mix(in srgb,#12917f 16%,var(--hb-element))}.nz-art.nz-zustand[aria-pressed="true"]{background:color-mix(in srgb,#8b52d6 16%,var(--hb-element))}.nz-art.nz-merkmal[aria-pressed="true"]{background:color-mix(in srgb,#a3712a 16%,var(--hb-element))}
.kliste.nav li{padding:0;background:none}.nz-geh{all:unset;box-sizing:border-box;width:100%;display:flex;align-items:center;gap:8px;font-size:13px;background:var(--hb-flaeche);border-radius:12px;padding:7px 10px;cursor:pointer}
.nz-geh:hover{background:color-mix(in srgb,var(--hb-akzent) 12%,var(--hb-flaeche))}.nz-geh:focus-visible{outline:2px solid var(--hb-fokus);outline-offset:1px}
.nz-geh .pf{color:var(--hb-text2);flex:none}.nz-geh .nm{flex:1;min-width:0}.nz-geh .gw{color:var(--hb-text2);white-space:nowrap}.nz-geh .gw.pos{color:var(--hb-gut)}.nz-geh .gw.neg{color:var(--hb-gegen)}.nz-geh b.sz{font-weight:400;color:var(--hb-text2)}
.wege details.mehr,.rede details.mehr{margin-top:4px}.wege details.mehr>summary,.rede details.mehr>summary{cursor:pointer;color:var(--hb-akzent);font-size:13px;padding:4px 2px}.wege details.mehr>ul,.rede details.mehr>ul{margin-top:4px}
.nz-weg{display:flex;align-items:center;gap:10px;margin-bottom:6px}.nz-weg small{color:var(--hb-text2)}.wege{margin:4px 0 10px}
.legende i.lg-pos{width:22px;height:0;border-top:2.5px solid var(--nz-pos);border-radius:0}.legende i.lg-neg{width:22px;height:0;border-top:2.5px solid var(--nz-neg);border-radius:0}
#meldung.da{opacity:1}@media (prefers-reduced-motion:reduce){#meldung{transition:none}}
`;

/* ---------- Element ---------- */
const Basis = typeof HTMLElement === 'undefined' ? class {} : HTMLElement;
class HomeBrainPanel extends Basis {
  constructor() {
    super();
    this.D = { netz: null, pruef: null, nach: null, bew: null, verlauf: [] };
    this.U = neuerZustand();
    this._geladen = false;
  }
  set hass(h) { this._hass = h; if (!this._geladen && this.isConnected !== false) { this._geladen = true; this._start(); } }
  set narrow(v) { this._narrow = !!v; if (this.classList) this.classList.toggle('schmal', this._narrow); }
  set panel(p) { this._panel = p; }
  connectedCallback() {
    if (!this.shadowRoot) {
      const s = this.attachShadow({ mode: 'open' });
      s.innerHTML = `<style>${STIL}</style><div class="seite" id="seite"><div class="kopf"><button class="menue" data-a="menue" aria-label="Menü">☰</button><h1>HomeBrain</h1><span class="stand" id="stand"></span><span class="rechts"><button class="k" data-a="neu-laden">Aktualisieren</button></span></div><div class="reiter" role="tablist" id="reiter"></div><main id="inhalt"><p class="leer">Lädt …</p></main></div><div id="meldung" role="status" aria-live="polite"></div>`;
      s.addEventListener('click', (ev) => this._klick(ev));
      s.addEventListener('keydown', (ev) => { const g = ev.target.closest && ev.target.closest('g.pille'); if (g && (ev.key === 'Enter' || ev.key === ' ')) { ev.preventDefault(); this._aktion(g.dataset); } });
      s.addEventListener('keydown', (ev) => { if (ev.target && ev.target.id === 'nz-suche' && ev.key === 'Enter') { ev.preventDefault(); this._netzSuchen(); } });
      s.addEventListener('keydown', (ev) => { if (ev.target && ev.target.id === 'ki-text' && ev.key === 'Enter' && (ev.metaKey || ev.ctrlKey)) { ev.preventDefault(); this._aktion({ a: 'ki-senden' }); } });
      s.addEventListener('keydown', (ev) => { if (ev.key === 'Escape' && this.U.wahl) { ev.preventDefault(); this._aktion({ a: 'schliessen' }); } });
      s.addEventListener('input', (ev) => this._eingabe(ev));
      s.addEventListener('change', (ev) => { if (ev.target && ev.target.tagName === 'SELECT' && ev.target.dataset.e) this._eingabe(ev); });
    }
    if (this.classList) this.classList.toggle('schmal', !!this._narrow);
    this._takt = setInterval(() => this._auto(), 30000);
    /* Netz neu legen, wenn sich die Breite deutlich ändert (Fenster, Seitenleiste, Drehen). */
    if (typeof ResizeObserver !== 'undefined' && !this._ro) this._ro = new ResizeObserver(() => { clearTimeout(this._rt); this._rt = setTimeout(() => { const b = this._breite(); if (this.U.reiter === 'netz' && Math.abs(b - (this.U.breite || 0)) > 40) this.zeichne(); }, 200); });
    if (this._ro) this._ro.observe(this);
    if (this._hass && !this._geladen) { this._geladen = true; this._start(); }
  }
  disconnectedCallback() { clearInterval(this._takt); if (this._ro) this._ro.disconnect(); }
  /* Netzbild in den Platzhalter legen. Graphviz rechnet nur neu, wenn sich Knoten, Verbindungen oder die Richtung ändern;
     sonst wird das letzte Bild wieder eingesetzt, Zoom und Lage bleiben. */
  async _netzBau() {
    const platz = this.$('#cy-platz');
    if (!platz || typeof document === 'undefined' || !document.createElement) return;
    const nr = (this._gvNr = (this._gvNr || 0) + 1), U = this.U, N = nzZust(U), g = netzElemente(this.D, U);
    const sig = N.richtung + '|' + g.els.map((e) => e.data.id).join('|'), neu = sig !== this._gvSig;
    if (neu) {
      let gv;
      try { gv = await ladeGv(); } catch (err) { platz.innerHTML = leer('Die Netzgrafik ließ sich nicht laden: ' + ((err && err.message) || err)); return; }
      if (nr !== this._gvNr) return;
      try { this._gvText = gv.dot(netzDot(g.els, N.richtung), 'svg'); } catch (err) { platz.innerHTML = leer('Graphviz konnte das Netz nicht legen: ' + ((err && err.message) || err)); return; }
      this._gvSig = sig;
    }
    if (nr !== this._gvNr || !platz.isConnected) return;
    this._gvEls = g.els;
    platz.innerHTML = this._gvText.slice(this._gvText.indexOf('<svg'));
    platz.classList.add('gv');
    const svg = platz.querySelector('svg'), vb = svg.viewBox.baseVal;
    svg.setAttribute('width', vb.width); svg.setAttribute('height', vb.height);
    this._cyDiv = platz; this._gvSvg = svg;
    /* Je Element: Kennung → Daten; Graphviz' eigene Titel durch lesbare Hinweise ersetzen. */
    this._gvG = {};
    platz.querySelectorAll('g.node, g.edge').forEach((el) => {
      const e = g.els[+el.id.slice(1)];
      if (!e) return;
      this._gvG[e.data.id] = el; el._hb = e.data;
      const t = el.querySelector('title'); if (t) t.textContent = e.data.info || '';
    });
    this._gvNachbarn = {};
    g.els.forEach((e) => { if (e.group === 'edges') [e.data.source, e.data.target].forEach((n) => (this._gvNachbarn[n] = this._gvNachbarn[n] || []).push(e.data)); });
    this._gvEreignisse(platz);
    this._netzMarke();
    /* Der Fokus folgt der Auswahl: Wählen fährt auf den Knoten und seine Nachbarn, passend zur freien Fläche;
       nichts gewählt zeigt wieder das ganze Netz. Ändert sich die Fläche (Fenster, Blatt, Drehen), passt sich der Ausschnitt an. */
    const w = U.vorschau ? null : U.wahl, key = w ? w.typ + ':' + w.id : '', mass = platz.clientWidth + 'x' + platz.clientHeight;
    const ziel = this._gvNachLegen; this._gvNachLegen = null;
    if (neu || !this._gv) { this._gv = { x: 0, y: 0, s: 1 }; this._gvZeige(null, 0, false); } else this._gvSetze(false);
    if (key && (key !== this._gvWahl || neu || mass !== this._gvMass)) this._gvHin(key === this._gvWahl ? 'still' : neu ? 'hin' : 'flug');
    else if (!key && ziel && this._gvG[ziel]) this._gvHin('still', [this._gvG[ziel]].concat(this._gvNahe(ziel)));
    else if (!key && this._gvWahl && !neu) this._gvZeige(null, 0, 0.6);
    this._gvWahl = key; this._gvMass = mass;
  }
  /* Den Fokus setzen: der gewählte Knoten (oder die übergebenen Elemente) mit seinen direkten Nachbarn, im freien Teil
     neben dem Einstellungsblatt (am Handy über ihm). Die Schrift bleibt lesbar; passt das Umfeld nicht, steht der Knoten
     in der Mitte. flug: über einen Überblick hinfahren, wenn das Ziel weit weg ist; still: ohne Bewegung;
     nah: noch näher heran (zweimal tippen). */
  _gvHin(modus, liste) {
    const platz = this._cyDiv, v = this._gv;
    if (!platz || !v) return;
    const ed = this.$('#editor'), breit = ed && !this._narrow ? ed.offsetWidth + 32 : 0, rand = platz.clientWidth - breit >= 420 ? breit : 0, schmal = platz.clientWidth - rand < 600;
    const pr = platz.getBoundingClientRect(), er = ed && this._narrow ? ed.getBoundingClientRect() : null, unten = er && er.top > pr.top + 120 && er.top < pr.bottom ? pr.bottom - er.top : 0;
    const kern = liste ? liste.slice(0, 1) : [...platz.querySelectorAll('g.node.sel, g.edge.sel')];
    const sel = this._gvBox(kern), box = this._gvBox(liste || kern.concat(this._gvNahe()));
    if (!sel || !box) return;
    const W = platz.clientWidth - rand, H = platz.clientHeight - unten, P = 28;
    const passt = Math.min((W - 2 * P) / box.w, (H - 2 * P) / box.h);
    /* Lesegröße je nach Fläche: am Handy näher heran, damit die Schrift reicht. */
    const lesbar = modus === 'nah' ? 1.05 : schmal ? 0.85 : 0.62, hoch = modus === 'nah' ? 1.6 : 1.3;
    const s = Math.max(lesbar, Math.min(hoch, passt)), m = passt >= lesbar && modus !== 'nah' ? box : sel;
    const ziel = { s, x: W / 2 - s * (m.x + m.w / 2), y: H / 2 - s * (m.y + m.h / 2) }, nr = (this._gvFlugNr = (this._gvFlugNr || 0) + 1);
    const setze = (z, t) => { this._gv = { ...z }; this._gvSetze(t); };
    if (modus !== 'flug') { setze(ziel, modus === 'still' ? 0 : 0.45); return; }
    /* Flug: Liegt das Ziel weit weg, erst so weit zurück, dass alter und neuer Ort im Bild sind, dann hinein. */
    const sicht = { x: -v.x / v.s, y: -v.y / v.s, w: W / v.s, h: H / v.s }, zs = { x: -ziel.x / s, y: -ziel.y / s, w: W / s, h: H / s };
    const x1 = Math.min(sicht.x, zs.x), y1 = Math.min(sicht.y, zs.y), x2 = Math.max(sicht.x + sicht.w, zs.x + zs.w), y2 = Math.max(sicht.y + sicht.h, zs.y + zs.h);
    const weit = (x2 - x1) > Math.max(sicht.w, zs.w) * 1.35 || (y2 - y1) > Math.max(sicht.h, zs.h) * 1.35;
    if (!weit) { setze(ziel, 0.5); return; }
    const su = Math.min(W / (x2 - x1), H / (y2 - y1));
    setze({ s: su, x: W / 2 - su * (x1 + x2) / 2, y: H / 2 - su * (y1 + y2) / 2 }, 0.4);
    setTimeout(() => { if (nr === this._gvFlugNr) setze(ziel, 0.55); }, 430);
  }
  /* Die direkten Nachbarknoten eines Knotens (Vorgabe: der gewählte), für ein lesbares Umfeld. Bei einer gewählten Linie ihre Enden. */
  _gvNahe(id) {
    const G = this._gvG || {}, alle = Object.values(G);
    if (!id) {
      const kn = alle.find((el) => el.classList.contains('sel') && el.classList.contains('node'));
      if (!kn) return alle.filter((el) => el.classList.contains('sel') && el.classList.contains('edge')).flatMap((el) => [G[el._hb.source], G[el._hb.target]]).filter(Boolean);
      id = kn._hb.id;
    }
    const nah = new Set();
    (this._gvNachbarn[id] || []).forEach((k) => { nah.add(k.source); nah.add(k.target); });
    nah.delete(id);
    return [...nah].map((n) => G[n]).filter(Boolean);
  }
  /* Rahmen (in Bildpunkten des ungezoomten Bildes) um einige Elemente. */
  _gvBox(liste) {
    if (!this._gvSvg || !liste || !liste.length) return null;
    let x1 = Infinity, y1 = Infinity, x2 = -Infinity, y2 = -Infinity;
    [...liste].forEach((el) => {
      if (!el || !el.getBBox) return;
      const b = el.getBBox(), m = el.getCTM();
      if (!m) return;
      x1 = Math.min(x1, m.a * b.x + m.e); y1 = Math.min(y1, m.d * b.y + m.f); x2 = Math.max(x2, m.a * (b.x + b.width) + m.e); y2 = Math.max(y2, m.d * (b.y + b.height) + m.f);
    });
    return x1 === Infinity ? null : { x: x1, y: y1, w: Math.max(1, x2 - x1), h: Math.max(1, y2 - y1) };
  }
  /* Lage setzen; animiert ist true (0,3 s) oder eine Dauer in Sekunden. Die Zoomstufe bestimmt, wie viel beschriftet ist. */
  _gvSetze(animiert) {
    const v = this._gv, svg = this._gvSvg;
    if (!svg || !v) return;
    const t = animiert === true ? 0.3 : animiert || 0;
    svg.style.transition = t ? `transform ${t}s ease-in-out` : '';
    svg.style.transform = `translate(${v.x}px,${v.y}px) scale(${v.s})`;
    this._cyDiv.classList.toggle('fern', v.s < 0.5);
    this._cyDiv.classList.toggle('mittel', v.s >= 0.5 && v.s < 0.95);
  }
  /* Ganz zeigen (box = null) oder einen Ausschnitt, rechts optional Platz für das Einstellungsblatt lassen. */
  _gvZeige(box, rand, animiert, unten) {
    const R = this._cyDiv, svg = this._gvSvg;
    if (!R || !svg) return;
    const b = box || { x: 0, y: 0, w: svg.viewBox.baseVal.width, h: svg.viewBox.baseVal.height }, W = Math.max(120, R.clientWidth - (rand || 0)), H = Math.max(120, R.clientHeight - (unten || 0)), P = 24;
    const s = Math.max(0.05, Math.min(box ? 1.3 : 1, (W - 2 * P) / b.w, (H - 2 * P) / b.h));
    this._gv = { s, x: W / 2 - s * (b.x + b.w / 2), y: H / 2 - s * (b.y + b.h / 2) };
    this._gvSetze(animiert);
  }
  _gvZoom(f, px, py) {
    const v = this._gv;
    if (!v) return;
    const s = Math.min(3, Math.max(0.05, v.s * f));
    v.x = px - ((px - v.x) * s) / v.s; v.y = py - ((py - v.y) * s) / v.s; v.s = s;
    this._gvSetze(false);
  }
  /* Ziehen verschiebt, Mausrad und zwei Finger zoomen, ein Tipp ohne Bewegung wählt. */
  _gvEreignisse(R) {
    const zeiger = new Map();
    let start = null, bewegt = false, abstand = 0;
    const lage = (ev) => { const r = R.getBoundingClientRect(); return { x: ev.clientX - r.left, y: ev.clientY - r.top }; };
    R.addEventListener('wheel', (ev) => { ev.preventDefault(); const p = lage(ev); this._gvZoom(Math.exp(-ev.deltaY * (ev.ctrlKey ? 0.01 : 0.0015)), p.x, p.y); }, { passive: false });
    R.addEventListener('pointerdown', (ev) => {
      zeiger.set(ev.pointerId, lage(ev));
      if (zeiger.size === 1) { start = { p: lage(ev), x: this._gv.x, y: this._gv.y, ziel: ev.target }; bewegt = false; }
      if (zeiger.size === 2) { const [a, b] = [...zeiger.values()]; abstand = Math.hypot(a.x - b.x, a.y - b.y); bewegt = true; }
    });
    R.addEventListener('pointermove', (ev) => {
      if (!zeiger.has(ev.pointerId)) return;
      const p = lage(ev); zeiger.set(ev.pointerId, p);
      if (zeiger.size === 2) { const [a, b] = [...zeiger.values()], d = Math.hypot(a.x - b.x, a.y - b.y); if (abstand) this._gvZoom(d / abstand, (a.x + b.x) / 2, (a.y + b.y) / 2); abstand = d; return; }
      if (!start) return;
      if (!bewegt && Math.hypot(p.x - start.p.x, p.y - start.p.y) > 5) { bewegt = true; R.classList.add('zieht'); try { R.setPointerCapture(ev.pointerId); } catch (err) { /* egal */ } }
      if (bewegt) { this._gv.x = start.x + p.x - start.p.x; this._gv.y = start.y + p.y - start.p.y; this._gvSetze(false); }
    });
    const ende = (ev) => {
      if (!zeiger.has(ev.pointerId)) return;
      zeiger.delete(ev.pointerId); R.classList.remove('zieht');
      if (zeiger.size) return;
      const z = start && start.ziel; start = null;
      if (bewegt || ev.type === 'pointercancel') return;
      const el = z && z.closest && z.closest('g.node, g.edge'), jetzt = Date.now(), id = el && el._hb ? el._hb.id : '', zweit = this._gvTipp && this._gvTipp.id === id && jetzt - this._gvTipp.t < 450;
      this._gvTipp = zweit ? null : { id, t: jetzt };
      /* Zweimal tippen: auf einen Kasten heranzoomen, auf den leeren Grund alles zeigen. */
      if (zweit && (!id || (el._hb.typ !== 'buendel' && el.classList.contains('node')))) { if (id) this._gvHin('nah'); else this._gvZeige(null, 0, 0.4); return; }
      if (!el || !el._hb) { if (this.U.wahl) this._aktion({ a: 'schliessen' }); return; }
      if (el.classList.contains('edge')) {
        /* Eine Linie am gewählten Knoten führt zum Knoten am anderen Ende (wie die Wegweiser); sonst öffnet sie das Gewicht. */
        const w = this.U.wahl, hier = w && w.typ !== 'kante' ? (w.typ === 'quelle' ? 's:' : w.typ === 'merkmal' ? 'm:' : 'k:') + w.id : '', d = el._hb;
        const dort = hier && (d.source === hier ? d.target : d.target === hier ? d.source : '');
        if (dort && !this.U.vorschau) {
          if (dort.startsWith('b:')) { this._netzTipp({ typ: 'buendel', ziel: dort.slice(2) }); return; }
          this._aktion({ a: 'nz-geh', id: dort.startsWith('s:') ? 'q:' + dort.slice(2) : dort }); return;
        }
        if (d.hid && !this.U.vorschau) this._aktion({ a: 'wahl', typ: 'kante', id: d.hid }); return;
      }
      this._netzTipp(el._hb);
    };
    R.addEventListener('pointerup', ende); R.addEventListener('pointercancel', ende);
    R.addEventListener('mouseover', (ev) => { const el = ev.target.closest && ev.target.closest('g.node, g.edge'), i = this.$('#nz-info'); if (el && el._hb && el._hb.info && i) i.textContent = el._hb.info; });
  }
  _netzTipp(d) {
    const N = nzZust(this.U);
    if (d.typ === 'buendel') { N.auf = N.auf.includes(d.ziel) ? N.auf.filter((x) => x !== d.ziel) : [...N.auf, d.ziel]; this._gvNachLegen = d.ziel; this.zeichne(); return; }
    if (this.U.vorschau) return;
    if (d.typ === 'sensor') { this._aktion(d.hid ? { a: 'wahl', typ: 'kante', id: d.hid } : { a: 'wahl', typ: 'quelle', id: d.e }); return; }
    this._aktion({ a: 'wahl', typ: d.typ, id: d.wid });
  }
  /* Auswahl und Suchtreffer hervorheben, ohne neu zu legen. */
  _netzMarke() {
    const G = this._gvG, U = this.U, N = nzZust(U);
    if (!G) return;
    const w = U.vorschau ? null : U.wahl, s = String(N.suche || '').trim().toLowerCase(), alle = Object.values(G);
    alle.forEach((el) => el.classList.remove('blass', 'an', 'sel', 'treffer'));
    const an = new Set(), sel = new Set();
    const umKnoten = (id) => { an.add(id); (this._gvNachbarn[id] || []).forEach((k) => { an.add(k.id); an.add(k.source); an.add(k.target); }); };
    if (w && w.typ === 'kante') {
      (this._gvEls || []).forEach((e) => {
        if (e.group === 'edges' && e.data.hid === w.id) { sel.add(e.data.id); an.add(e.data.id); an.add(e.data.source); an.add(e.data.target); }
        if (e.data.typ === 'buendel' && String(e.data.hids || '').includes(' ' + w.id + ' ')) { sel.add(e.data.id); umKnoten(e.data.id); }
      });
    } else if (w) {
      const id = w.typ === 'quelle' ? 's:' + w.id : (w.typ === 'merkmal' ? 'm:' : 'k:') + w.id;
      if (G[id]) { sel.add(id); umKnoten(id); }
    }
    if (an.size) alle.forEach((el) => el.classList.add(an.has(el._hb.id) ? 'an' : 'blass'));
    sel.forEach((id) => G[id] && G[id].classList.add('sel'));
    if (s.length >= 2) alle.forEach((el) => { if (el.classList.contains('node') && String(el._hb.such || '').toLowerCase().includes(s)) el.classList.add('treffer'); });
  }
  /* Eingabetaste in der Suche: zu den Treffern fahren; ist es genau ein Knoten, ihn gleich wählen. */
  _netzSuchen() {
    const R = this._cyDiv;
    if (!R || !this._gvSvg) return;
    const t = [...R.querySelectorAll('g.node.treffer')];
    if (!t.length) { this.melde('Nichts gefunden.'); return; }
    this._gvZeige(this._gvBox(t), 0, true);
    if (t.length === 1 && ['knoten', 'merkmal'].includes(t[0]._hb.typ) && !this.U.vorschau) this._netzTipp(t[0]._hb);
  }
  _breite() { const i = this.$('#inhalt'); return i ? i.clientWidth : 0; }
  $(s) { return this.shadowRoot.querySelector(s); }
  async ws(msg) { return this._hass.callWS(msg); }
  melde(t) { const m = this.$('#meldung'); if (!m) return; m.textContent = t; m.classList.add('da'); clearTimeout(this._mt); this._mt = setTimeout(() => m.classList.remove('da'), 4000); }
  fehler(err) { this.melde('Das hat nicht geklappt: ' + ((err && err.message) || err)); }

  async _start() { await this.lade(); this.zeichne(); }
  async lade() {
    try {
      const [netz, pruef, verlauf] = await Promise.all([this.ws({ type: 'homebrain/netz' }), this.ws({ type: 'homebrain/pruefpunkte' }), this.ws({ type: 'homebrain/verlauf' })]);
      Object.assign(this.D, { netz, pruef, verlauf });
    } catch (err) { this.fehler(err); }
    try { const [dienste, auff] = await Promise.all([this.ws({ type: 'homebrain/ki/dienste' }), this.ws({ type: 'homebrain/auffaellig' })]); Object.assign(this.D, { dienste, auff }); } catch (err) { /* ältere Version der Integration */ }
  }
  async _auto() {
    const U = this.U, a = this.shadowRoot && this.shadowRoot.activeElement;
    if (!this._hass || U.reiter !== 'antworten' || U.rueck || U.laeuft || (a && /INPUT|TEXTAREA/.test(a.tagName))) return;
    try { this.D.netz = await this.ws({ type: 'homebrain/netz' }); try { this.D.auff = await this.ws({ type: 'homebrain/auffaellig' }); } catch (err) { /* ältere Version */ } this.zeichne(); } catch (err) { /* nächster Takt */ }
  }
  zeichne() {
    if (!this.shadowRoot) return;
    const U = this.U, D = this.D;
    const auf = [...this.shadowRoot.querySelectorAll('details[id][open]')].map((x) => x.id);
    this.$('#reiter').innerHTML = REITER.map(([id, t]) => `<button role="tab" aria-selected="${U.reiter === id}" data-a="reiter" data-id="${id}">${t}</button>`).join('');
    const rw = D.netz && D.netz.regelwerk, seite = this.$('#seite');
    if (seite && seite.classList) seite.classList.toggle('breit', U.reiter === 'netz');
    U.breite = this._breite();
    this.$('#stand').textContent = rw ? `Regelwerk Version ${rw.version}` : '';
    this.$('#inhalt').innerHTML = D.netz ? ANSICHT[U.reiter](D, U) : '<p class="leer">HomeBrain antwortet nicht. Bitte „Aktualisieren“ versuchen.</p>';
    if (U.reiter === 'netz' && D.netz) this._netzBau();
    auf.forEach((id) => { const x = this.shadowRoot.getElementById(id); if (x) x.open = true; });
  }
  /* Nach einer neuen Runde: ans Ende des Gesprächs rollen, Eingabefeld bereit. */
  _kiUnten(feld) { const e = this.$('#ki-ende'); if (e && e.scrollIntoView) e.scrollIntoView({ block: 'center' }); const f = this.$(feld || '#ki-text'); if (f && f.focus) { f.focus({ preventScroll: true }); if (f.setSelectionRange && f.value) f.setSelectionRange(f.value.length, f.value.length); } }
  _klick(ev) { const t = ev.target.closest && ev.target.closest('[data-a]'); if (!t || t.disabled) return; this._aktion(t.dataset); }
  _eingabe(ev) {
    const t = ev.target, U = this.U;
    if (t.dataset && t.dataset.kd) { U.ki.neu[t.dataset.kd] = t.value; return; }
    if (t.dataset && t.dataset.es) { const erst = !U.es; U.es = U.es || { ...((this.D.auff && this.D.auff.einstellungen) || {}) }; U.es[t.dataset.es] = t.type === 'checkbox' ? t.checked : t.type === 'number' ? parseFloat(t.value) : t.value; if (erst) { const k = this.$('[data-a="es-speichern"]'); if (k) k.disabled = false; } return; }
    if (t.dataset && t.dataset.nz === 'suche') { nzZust(U).suche = t.value; this._netzMarke(); return; }
    if (t.dataset && t.dataset.ki === 'suche') { U.ki.suche = t.value; const x = this.$('#ki-treffer'); if (x) x.innerHTML = kiTreffer(this.D, U.ki); return; }
    if (t.dataset && t.dataset.ki === 'woerterText') { const erst = U.ki.woerterText === null; U.ki.woerterText = t.value; if (erst) { const k = this.$('[data-a="ki-woerter"]'); if (k) k.disabled = false; } return; }
    if (t.dataset && t.dataset.ki) { U.ki[t.dataset.ki] = t.type === 'checkbox' ? t.checked : t.value; if (!['antwortText', 'dienst'].includes(t.dataset.ki)) U.ki.anfrage = null; return; }
    const e = t.dataset && t.dataset.e, E = U.entwurf;
    if (!e || !E) return;
    const v = t.type === 'checkbox' ? t.checked : t.type === 'text' || t.tagName === 'SELECT' ? t.value : parseFloat(t.value);
    if (typeof v === 'number' && isNaN(v)) return;
    E.vergleich = null;
    if (e.startsWith('b:')) { const [, i, f] = e.split(':'); E.f.beobachtungen[+i][f] = v; } else E.f[e] = v;
    const o = this.shadowRoot.getElementById('o-' + e);
    if (o && typeof v === 'number') o.textContent = e.startsWith('b:') ? Math.round(v * 100) + ' %' : e.startsWith('kosten') ? zz(v) : pkt(v);
    const g = this.$('#grenze-text');
    if (g && E.typ === 'frage') { const f = E.f; g.textContent = f.kosten_falsch_ja > 0 && f.kosten_falsch_nein > 0 ? `Ja ab ${Math.min(98, Math.max(2, Math.round((100 * f.kosten_falsch_ja) / (f.kosten_falsch_ja + f.kosten_falsch_nein) + 5)))} %.` : 'Es gelten die festen Grenzen.'; }
  }
  /* Nach dem Speichern lädt die Integration neu: kurz warten, dann alles frisch holen. */
  async _gespeichert(text) {
    this.melde(text + ' HomeBrain lädt neu …');
    await new Promise((r) => setTimeout(r, 1500));
    this.D.nach = null; this.D.bew = null;
    await this.lade();
    if (this.U.wahl) waehle(this.D, this.U, this.U.wahl.typ, this.U.wahl.id);
  }
  async _mit(marke, tun) {
    const U = this.U;
    if (U.laeuft) return;
    U.laeuft = marke; this.zeichne();
    try { await tun(); } catch (err) { if (err && (err.code === 'ki_fehler' || (err.code === 'ungueltig' && marke === 'ki-senden'))) U.ki.keinDienst = err.message || 'Der KI-Dienst hat nicht geantwortet.'; else this.fehler(err); }
    U.laeuft = null; this.zeichne();
  }
  async _aktion(d) {
    const U = this.U, D = this.D, K = U.ki, a = d.a;
    /* Eine Runde senden: Die Nachricht steht schon im Gespräch, die Antwort kommt dazu. */
    const kiRunde = (marke, hole) => this._mit(marke, async () => { try { const E = await hole(); K.dialog.push({ rolle: 'ki', E }); K.antwortText = ''; K.anfrage = null; } finally { setTimeout(() => this._kiUnten(), 0); } });
    const kiDienst = async (msg) => { const dienst = dienstAktuell(D, K), E = await this.ws({ ...msg, dienst }); if (D.dienste && D.dienste.standard !== dienst) D.dienste = await this.ws({ type: 'homebrain/ki/dienst_waehlen', standard: dienst }); return E; };
    const kiAblegen = () => { const text = K.text.trim() || (K.vorschlaege.length ? 'Bitte nimm diese Messgröße dazu.' : ''); if (!text) return true; if (text.length < 3) { this.melde('Bitte etwas mehr schreiben.'); return false; } K.dialog.push({ rolle: 'nutzer', text, vorschlaege: K.vorschlaege }); K.text = ''; K.vorschlaege = []; K.sucheOffen = false; K.suche = ''; return true; };
    switch (a) {
      case 'menue': this.dispatchEvent(new CustomEvent('hass-toggle-menu', { bubbles: true, composed: true })); return;
      case 'reiter': U.reiter = d.id; U.vorschau = null; break;
      case 'neu-laden': await this.lade(); this.melde('Aktualisiert.'); break;
      case 'warum': U.offen.has(d.id) ? U.offen.delete(d.id) : U.offen.add(d.id); break;
      case 'rueck': U.rueck = U.rueck === d.id ? null : d.id; break;
      case 'melden': return this._mit('melden', async () => { await this.ws({ type: 'homebrain/melden', knoten: d.id, wert: d.wert }); U.rueck = null; await this.lade(); this.melde('Rückmeldung gespeichert. Sie steht als Prüfpunkt unter „Messen“.'); });
      case 'wahl': if (U.reiter === 'netz' && U.wahl && !(U.wahl.typ === d.typ && U.wahl.id === d.id)) nzSchritt(U); U.reiter = 'netz'; waehle(D, U, d.typ, d.id); this.zeichne(); if (typeof window !== 'undefined' && window.innerWidth <= 980) { const e = this.$('#editor'); if (e && e.scrollIntoView) e.scrollIntoView({ block: 'start' }); } return;
      case 'schliessen': U.wahl = null; U.entwurf = null; U.weg = null; nzZust(U).fokus = false; nzZust(U).pfad = []; break;
      case 'nz-geh': {
        const N = nzZust(U), t = d.id.slice(0, 1), id = d.id.slice(2), typ = t === 'q' ? 'quelle' : t === 'm' ? 'merkmal' : 'knoten', w = U.wahl;
        /* Zu einem Sensor: das Bündel des Knotens öffnen, von dem man kommt, damit der Sensor im Bild steht. */
        if (typ === 'quelle' && w && (w.typ === 'knoten' || w.typ === 'merkmal')) { const von = (w.typ === 'merkmal' ? 'm:' : 'k:') + w.id; if (!N.einzeln && !N.auf.includes(von)) N.auf = [...N.auf, von]; }
        nzSchritt(U); waehle(D, U, typ, id); break;
      }
      case 'nz-zurueck': { const N = nzZust(U), l = (N.pfad || []).pop(); if (l) waehle(D, U, l.typ, l.id); break; }
      case 'nz-art': { const N = nzZust(U); N.aus = N.aus.includes(d.id) ? N.aus.filter((x) => x !== d.id) : [...N.aus, d.id]; break; }
      case 'nz-sensoren': { const N = nzZust(U); if (N.einzeln || N.auf.length) { N.einzeln = false; N.auf = []; } else N.einzeln = true; break; }
      case 'nz-fokus': { const N = nzZust(U); N.fokus = !N.fokus; break; }
      case 'nz-richtung': { const N = nzZust(U); N.richtung = N.richtung === 'LR' ? 'TB' : 'LR'; break; }
      case 'nz-zoom': if (this._cyDiv && this._gv) this._gvZoom(parseFloat(d.id), this._cyDiv.clientWidth / 2, this._cyDiv.clientHeight / 2); return;
      case 'nz-fit': this._gvZeige(null, 0, true); return;
      case 'verknuepfen': { const sel = this.$('#verkn'), q = sel && sel.value; if (!q) { this.melde('Bitte zuerst einen Knoten wählen.'); return; } return this._mit('speichern', async () => { const e = verknEintrag(modell(D.netz), d.id, q); await this.ws({ type: 'homebrain/hinzufuegen', art: 'hinweis', eintrag: e, grund: 'Panel: Knoten verknüpft' }); await this._gespeichert('Verknüpft. Das Gewicht lässt sich jetzt einstellen.'); waehle(D, U, 'kante', e.id); }); }
      case 'kante-weg': { if (!d.ja) { U.weg = d.id || null; break; } return this._mit('speichern', async () => { await this.ws({ type: 'homebrain/entfernen', art: 'hinweis', eintrag_id: d.id, grund: 'Panel: Kante entfernt' }); U.wahl = null; U.entwurf = null; U.weg = null; await this._gespeichert('Kante entfernt. Rücknahme unter „Verlauf“.'); }); }
      case 'pruefen': return this._mit('pruefen', async () => { const x = entwurfAenderung(D, U); if (!x) return; try { const r = await this.ws({ type: 'homebrain/nachrechnen', tage: 7, regelwerk: x.regelwerk }); U.entwurf.vergleich = r.vergleich || {}; U.entwurf.fehler = null; } catch (err) { U.entwurf.fehler = 'Nachrechnen ging nicht: ' + ((err && err.message) || err); } });
      case 'uebernehmen': return this._mit('speichern', async () => { const x = entwurfAenderung(D, U); if (!x) return; await this.ws({ type: 'homebrain/aendern', art: x.art, eintrag_id: x.eintrag_id, felder: x.felder, grund: x.grund }); await this._gespeichert('Übernommen. Rücknahme unter „Verlauf“.'); });
      case 'nachrechnen': return this._mit('nach', async () => { D.nach = await this.ws({ type: 'homebrain/nachrechnen', tage: 7 }); });
      case 'bewerten': case 'bewerten-abl': return this._mit('bew', async () => { D.bew = await this.ws({ type: 'homebrain/bewertung', tage: 7, ablation: a === 'bewerten-abl', kandidaten: true }); });
      case 'abschalten': return this._mit('speichern', async () => { await this.ws({ type: 'homebrain/aendern', art: 'hinweis', eintrag_id: d.id, felder: { aktiv: false }, grund: 'Panel: Kante nach Bewertung abgeschaltet' }); await this._gespeichert('Kante abgeschaltet. Rücknahme unter „Verlauf“.'); });
      case 'kandidat': return this._mit('speichern', async () => { const k = ((D.bew && D.bew.kandidaten) || [])[+d.i]; if (!k) return; await this.ws({ type: 'homebrain/hinzufuegen', art: 'hinweis', eintrag: kandidatEintrag(modell(D.netz), k), grund: 'Panel: Kandidat als Kante angelegt' }); await this._gespeichert('Kante angelegt. Bitte unter „Messen“ nachrechnen.'); });
      case 'zurueck': return this._mit('speichern', async () => { await this.ws({ type: 'homebrain/zuruecknehmen', nr: +d.nr }); await this._gespeichert('Zurückgenommen.'); });
      case 'ki-anfrage': { const msg = kiNachricht(K, 'homebrain/ki/anfrage', true); if (!msg) { this.melde('Bitte zuerst oben schreiben, was HomeBrain wissen soll.'); return; } return this._mit('ki-anfrage', async () => { K.anfrage = await this.ws(msg); }); }
      case 'ki-kopieren': try { await navigator.clipboard.writeText(K.anfrage.anfrage); this.melde('Anfrage kopiert.'); } catch (err) { this.melde('Kopieren ging nicht. Bitte den Text von Hand markieren.'); } return;
      case 'ki-senden': { if (U.laeuft) return; if (!K.text.trim() && !K.vorschlaege.length) { this.melde('Bitte zuerst schreiben, was HomeBrain wissen oder besser können soll.'); return; } if (!kiAblegen()) return; K.keinDienst = false; const msg = kiNachricht(K, 'homebrain/ki/senden', false); return kiRunde('ki-senden', () => kiDienst(msg)); }
      case 'ki-nochmal': { const msg = kiNachricht(K, 'homebrain/ki/senden', false); if (!msg) return; K.keinDienst = false; return kiRunde('ki-senden', () => kiDienst(msg)); }
      case 'ki-korrektur': K.text = 'Bitte behebe genau die Fehler im Entwurf. Lass alles andere, wie es ist.'; return this._aktion({ a: 'ki-senden' });
      case 'ki-weiter': K.text = 'Deine Antwort wurde abgeschnitten. Mach bitte dort weiter, wo der Entwurf aufhört, in kleinen Schritten.'; return this._aktion({ a: 'ki-senden' });
      case 'ki-start': { const k = modell(D.netz).namen[d.id] || d.id; K.text = `Ich möchte die Antwort „${k}“ verbessern. `; this.zeichne(); this._kiUnten(); return; }
      case 'ki-suche-auf': K.sucheOffen = !K.sucheOffen; this.zeichne(); if (K.sucheOffen) { this._kiUnten('#ki-suche'); if (!D.katalog) { try { D.katalog = (await this.ws({ type: 'homebrain/katalog' })).quellen; } catch (err) { this.fehler(err); D.katalog = []; } const x = this.$('#ki-treffer'); if (x) x.innerHTML = kiTreffer(D, K); } } return;
      case 'ki-vor': if (!K.vorschlaege.includes(d.id)) K.vorschlaege.push(d.id); K.suche = ''; K.anfrage = null; this.zeichne(); this._kiUnten('#ki-suche'); return;
      case 'ki-vor-weg': K.vorschlaege = K.vorschlaege.filter((v) => v !== d.id); K.anfrage = null; break;
      case 'ki-woerter': return this._mit('kd', async () => { D.dienste = await this.ws({ type: 'homebrain/ki/woerter', woerter: (K.woerterText || '').split(/[,;\n]+/).map((w) => w.trim()).filter(Boolean) }); K.woerterText = null; K.anfrage = null; this.melde('Wörter gespeichert. Sie gelten ab der nächsten Anfrage.'); });
      case 'kd-speichern': return this._mit('kd', async () => { const n = K.neu, msg = { type: 'homebrain/ki/dienst_speichern', kennung: n.kennung.trim(), name: n.name.trim(), art: n.art, url: n.url.trim(), modell: n.modell.trim() }; if (n.token) msg.token = n.token; D.dienste = await this.ws(msg); K.dienst = 'eigen:' + msg.kennung; K.neu = neuerZustand().ki.neu; this.melde('Dienst gespeichert und ausgewählt.'); });
      case 'kd-loeschen': return this._mit('kd', async () => { D.dienste = await this.ws({ type: 'homebrain/ki/dienst_waehlen', loeschen: d.id }); if (K.dienst === 'eigen:' + d.id) K.dienst = ''; this.melde('Dienst und Token gelöscht.'); });
      case 'es-speichern': return this._mit('es', async () => { const f = { ...U.es }; delete f.knoten; D.auff = await this.ws({ type: 'homebrain/einstellungen', felder: f }); U.es = null; this.melde('Einstellungen gespeichert.'); });
      case 'auff-ki': { const x = ((D.auff && D.auff.liste) || [])[+d.i]; if (!x) return; const dienst = K.dienst; U.ki = neuerZustand().ki; U.ki.dienst = dienst; U.ki.text = `Auffällig ist „${x.name}“: ${AUFF[x.art] || x.art} (${x.text}), seit ${x.dauer_min} Minuten. Bitte sieh dir das Netz und die Daten an und schlage vor, wie es besser wird.`; U.ki.mitDaten = true; U.reiter = 'ki'; break; }
      case 'ki-antwort': { if (!K.antwortText.trim()) { this.melde('Bitte zuerst die Antwort der KI einfügen.'); return; } if (!K.anfrage) { this.melde('Bitte zuerst „Zeigen, was an die KI geht“ drücken. Die Antwort gehört zu genau dieser Anfrage.'); return; } if (!kiAblegen()) return; const text = K.antwortText; return kiRunde('ki-antwort', () => this.ws({ type: 'homebrain/ki/antwort', text })); }
      case 'ki-nachrechnen': { const r0 = K.dialog[+d.i]; if (!r0 || !r0.E) return; return this._mit('ki-nach', async () => { const r = await this.ws({ type: 'homebrain/nachrechnen', tage: 7, regelwerk: r0.E.entwurf }); r0.vergleich = r.vergleich || {}; }); }
      case 'ki-uebernehmen': { const r0 = K.dialog[+d.i]; if (!r0 || !r0.E || !r0.E.entwurf) return; const erste = (K.dialog.find((x) => x.rolle === 'nutzer') || {}).text || ''; return this._mit('speichern', async () => { await this.ws({ type: 'homebrain/regelwerk/setzen', regelwerk: r0.E.entwurf, grund: ('KI-Dialog: ' + erste.trim()).slice(0, 120) }); r0.uebernommen = true; await this._gespeichert('Übernommen.'); }); }
      case 'nf-anlegen': {
        if (U.laeuft) return;
        const name = (K.nfName || '').trim(), was = (K.nfWas || '').trim();
        if (name.length < 3 || was.length < 10) { this.melde('Bitte einen Namen und einen Satz eingeben, was die Frage erkennen soll.'); return; }
        const rw = klon((D.netz && D.netz.regelwerk) || {}), id = neueKennung(name, rw), gedaechtnis = K.nfArt === 'zustand';
        if (gedaechtnis) {
          const werte = [...new Set((K.nfWerte || '').split(/[,;]+/).map(kennung).filter((w) => w.length >= 2 && w !== 'unbekannt'))];
          if (werte.length < 2) { this.melde('Ein Gedächtnis braucht mindestens zwei Werte, zum Beispiel: daheim, fort.'); return; }
          (rw.zustaende = rw.zustaende || []).push({ id, name, beschreibung: was, werte, verweildauer_s: 3600, takt_s: 600, mindestdauer_s: 60 });
        } else (rw.fragen = rw.fragen || []).push({ id, name, beschreibung: was });
        K.fokus = { id, name, art: gedaechtnis ? 'zustand' : 'frage' }; K.fokusBasis = rw;
        K.text = `${gedaechtnis ? 'Neues Gedächtnis' : 'Neue Frage'} „${name}“: ${was} Bitte baue ${gedaechtnis ? 'es' : 'sie'} ins Netz ein: woraus ${gedaechtnis ? 'es' : 'sie'} schließt und welche anderen Knoten ${gedaechtnis ? 'es' : 'sie'} nutzen sollen.`;
        K.nfName = K.nfWas = K.nfWerte = '';
        return this._aktion({ a: 'ki-senden' });
      }
      case 'ki-vorschau': { const r0 = K.dialog[+d.i]; if (!r0 || !r0.E || !r0.E.entwurf) return; U.vorschau = r0.E.entwurf; U.reiter = 'netz'; break; }
      case 'vorschau-ende': U.vorschau = null; U.reiter = 'ki'; break;
      case 'ki-neu': { const dienst = K.dienst; U.ki = neuerZustand().ki; U.ki.dienst = dienst; break; }
      default: return;
    }
    this.zeichne();
  }
}
if (typeof customElements !== 'undefined' && !customElements.get('homebrain-panel')) customElements.define('homebrain-panel', HomeBrainPanel);
if (typeof globalThis !== 'undefined' && globalThis.__HOMEBRAIN_TEST__) globalThis.__HOMEBRAIN_TEST__ = { kiNachricht, kiBasis, kiText, ANSICHT, neuerZustand, waehle, entwurfAenderung, kandidatEintrag, modell, kanten, netzGraf, netzElemente, netzDot, verknEintrag, nwKode, nwText, HomeBrainPanel };
