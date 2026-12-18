#!/usr/bin/env node
/**
 * verify_lage_page.js — Node-vm-Harness der neuen System-Lage (Startseite).
 * Fuehrt den Inline-Script-Block von src/content/index.html mit DOM-Stubs aus,
 * liefert overview_small.json + lage_small.json und prueft die gerenderten
 * Lage-Bloecke (Hero, Entscheidung, Automatik, Autonomie, Beobachten).
 *
 * Run: node tests/verify_lage_page.js  -> alle PASS / exit 1 bei FAIL
 */
'use strict';

const fs = require('fs');
const path = require('path');
const vm = require('vm');

const SRC = path.join(__dirname, '..', 'src', 'content', 'index.html');
const FIX_O = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures', 'overview_small.json'), 'utf8'));
const FIX_L = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures', 'lage_small.json'), 'utf8'));

let PASS = 0, FAIL = 0;
function check(name, cond, detail) {
  if (cond) { PASS++; console.log('  PASS  ' + name); }
  else { FAIL++; console.log('  FAIL  ' + name + (detail ? '  [' + detail + ']' : '')); }
}

// Inline-Script extrahieren (wie verify_overview_charts.js)
const raw = fs.readFileSync(SRC, 'utf8');
const blocks = [];
let pos = 0;
while (true) {
  const i = raw.indexOf('<script', pos);
  if (i < 0) break;
  const gt = raw.indexOf('>', i);
  const end = raw.indexOf('</script>', gt);
  if (gt < 0 || end < 0) break;
  blocks.push({ attrs: raw.slice(i + 7, gt), body: raw.slice(gt + 1, end) });
  pos = end + 9;
}
const pageBlocks = blocks.filter((b) => !/\bsrc=/.test(b.attrs) && b.body.trim().length > 0);
check('genau 1 ausfuehrbarer inline <script>-Block', pageBlocks.length === 1, 'gefunden: ' + pageBlocks.length);

function makeEl(key) {
  return {
    key, id: key, tagName: 'DIV',
    innerHTML: '', textContent: '', className: '',
    style: {}, dataset: {}, children: [],
    clientWidth: 800, clientHeight: 300, open: false,
    insertAdjacentHTML(p, h) { this._adjacent = (this._adjacent || '') + h; },
    appendChild(c) { this.children.push(c); return c; },
    remove() {},
    addEventListener() {},
    querySelector() { return makeEl(key + '>' + arguments[0]); },
    querySelectorAll() { return []; },
  };
}
const byId = new Map();
const documentStub = {
  getElementById(id) {
    if (!byId.has(id)) byId.set(id, makeEl('#' + id));
    return byId.get(id);
  },
  querySelector(sel) { return makeEl(sel); },
  querySelectorAll() { return []; },
  addEventListener() {},
  createElement(tag) { return makeEl('<' + tag + '>'); },
};
const windowStub = {
  location: { origin: 'https://hermes.local' },
  addEventListener() {},
  lucide: { createIcons() {} },
};
const fetchCalls = [];
function fetchStub(url) {
  fetchCalls.push(url);
  const data = String(url).includes('/api/lage/lage.json') ? FIX_L : FIX_O;
  return Promise.resolve({ ok: true, status: 200, json() { return Promise.resolve(data); } });
}

const sandbox = {
  document: documentStub, window: windowStub, lucide: windowStub.lucide,
  fetch: fetchStub, setInterval: () => 0, clearInterval: () => {}, console,
};
vm.createContext(sandbox);
let threw = null;
try {
  vm.runInContext(pageBlocks[0].body, sandbox, { filename: 'index.html:inline' });
} catch (e) { threw = e; }

setTimeout(() => {
  console.log('\nverify_lage_page.js — System-Lage');
  console.log('='.repeat(60));
  check('(a) Script ohne Exception ausgefuehrt', threw === null,
    threw ? (threw.stack || String(threw)).split('\n').slice(0, 2).join(' | ') : '');
  check('(a) beide Quellen abgerufen', fetchCalls.length >= 2 &&
    fetchCalls.some((u) => String(u).includes('/api/overview/overview.json')) &&
    fetchCalls.some((u) => String(u).includes('/api/lage/lage.json')));

  const hl = byId.get('hero-headline').textContent;
  check('(b) Hero-Headline aus Lage-Status', hl === FIX_L.status.headline, hl);
  check('(b) Hero-Ampel gelb', byId.get('hero-amp').className.indexOf('status-yellow') >= 0,
    byId.get('hero-amp').className);
  check('(b) Hero-Summary gesetzt', byId.get('hero-summary').textContent.indexOf('Betrieb läuft automatisch') >= 0,
    byId.get('hero-summary').textContent);
  check('(b) Hero-Fakten enthalten Echtgeld', byId.get('hero-facts').innerHTML.indexOf('3.733 €') >= 0);

  const dec = byId.get('lage-decisions').innerHTML;
  check('(c) Entscheidung: Klartext-Titel', dec.indexOf('bot9: Halter #751 durch #1088 ersetzen?') >= 0);
  check('(c) Entscheidung: Empfehlung markiert', dec.indexOf('is-rec') >= 0 && dec.indexOf('Ja, freigeben') >= 0);
  check('(c) Entscheidung: Evidenz + Konsequenz', dec.indexOf('Gewinnfaktor 0,62') >= 0 &&
    dec.indexOf('Wenn du nichts tust') >= 0 && dec.indexOf('bleibt im Platz') >= 0);
  check('(c) Entscheidung: Antwort-Hinweis mit Themen-ID',
    dec.indexOf('Antworte im Chat') >= 0 &&
    dec.indexOf('lg-topic') >= 0 &&
    dec.indexOf('data-topic="' + FIX_L.decisions[0].topic + '"') >= 0 &&
    dec.indexOf(FIX_L.decisions[0].topic + ': A') >= 0);
  check('(c) Entscheidung: Themen-ID sichtbar', dec.indexOf('Thema ' + FIX_L.decisions[0].topic) >= 0);
  check('(c) Entscheidung: Ueberlegungen sichtbar',
    dec.indexOf('lg-cons') >= 0 && dec.indexOf('Überlegungen') >= 0 &&
    dec.indexOf('Achtung Risiko') >= 0 && dec.indexOf('Gegenlicht') >= 0);

  const auto = byId.get('lage-auto').innerHTML;
  check('(d) Automatik: Demo-Platz besetzt', auto.indexOf('Platz neu besetzt') >= 0);
  check('(d) Automatik: Shadow + Fabrik + Schutz', auto.indexOf('Shadow') >= 0 &&
    auto.indexOf('Strategie-Fabrik') >= 0 && auto.indexOf('zurückgehalten') >= 0);
  check('(d) Automatik: naechster Schritt', byId.get('lage-next').textContent.indexOf('Wochen-Board') >= 0,
    byId.get('lage-next').textContent);

  const aut = byId.get('lage-autonomy').innerHTML;
  check('(e) Autonomie: beide Listen', aut.indexOf('ohne Rückfrage') >= 0 &&
    aut.indexOf('Nur mit deiner Freigabe') >= 0);

  const w = byId.get('lage-watch').innerHTML;
  check('(f) Beobachten: Verschleiss + TCA', w.indexOf('Verschleiß') >= 0 &&
    w.indexOf('Ausführungsqualität') >= 0);

  // Detailanalyse laeuft weiter (alter Pfad)
  check('(g) Detailanalyse: Gate-Markt gerendert', byId.get('gate-market').innerHTML.indexOf('offen') >= 0);
  check('(g) Detailanalyse: Befunde gerendert', byId.get('findings').innerHTML.length > 0);

  console.log('\n' + '='.repeat(60));
  console.log('LAGE-PAGE: ' + PASS + ' PASS / ' + FAIL + ' FAIL');
  console.log('='.repeat(60));
  process.exit(FAIL ? 1 : 0);
}, 120);
