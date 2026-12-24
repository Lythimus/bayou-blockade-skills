#!/usr/bin/env node
/**
 * Refinery fenceline benzene (40 CFR 63.658, EPA Method 325A/B passive tubes), read sampler by
 * sampler and period by period from EPA's Benzene Fenceline Monitoring Dashboard.
 *
 * The dashboard (awsedap.epa.gov/public/extensions/Fenceline_Monitoring/) is a Qlik Sense mashup
 * on EPA's Qlik Cloud Government tenant. It has no download API, but the page exposes its open
 * Qlik app as `window.app`, and the Qlik capability API can build a hypercube over the app's own
 * fields (State, Standardized_FacilityName, SamplerName, PeriodStartDate, BenzeneAmt, ...). This
 * harness loads the page headless, selects the scope, builds that cube and pages through it.
 * The engine returns at most ~10,000 cells per page, so rows are fetched in pages and the total
 * is checked against the cube's row count.
 *
 * A refinery that resubmits a quarter appears twice, under two WebFIRE report IDs, sometimes under
 * two facility names. Rows are kept once per CEDRI facility ID, sampler and period, from the
 * highest report ID, and every report ID that
 * carried the row is listed in `extra.report_ids`.
 *
 * Output is the shared schema in skills/public-air-monitors/references/reference-data-schema.md
 * (the same header aqs.py writes). Values are carried as published, with no recomputed Δc.
 *
 * Usage:
 *   node fenceline.js --list-facilities [--state LA]
 *   node fenceline.js --state LA --out la-fenceline.csv [--raw la-fenceline.json]
 *   node fenceline.js --facility "Norco" [--from 2024-01-01] [--to 2024-12-31] --out norco.csv
 *   node fenceline.js --frs 110070057846 --out norco.csv
 *   node fenceline.js --print-header
 *   node fenceline.js --normalize raw.json            # offline: a saved --raw file to CSV
 *
 * Exit status: 0 rows written, 2 bad arguments, 3 nothing matched, 5 the dashboard could not be read.
 */

const fs = require('fs');

const PAGE = 'https://awsedap.epa.gov/public/extensions/Fenceline_Monitoring/Fenceline_Monitoring.html';

const SCHEMA = [
  'source', 'network', 'site_id', 'poc', 'monitor_id', 'site_name', 'latitude', 'longitude',
  'datum', 'parameter_code', 'parameter', 'method_code', 'method_type', 'method_name',
  'sample_start_local', 'sample_start_utc', 'sample_end_local', 'duration', 'statistic',
  'value', 'value_text', 'unit', 'mdl', 'uncertainty', 'qualifier', 'validity', 'event_type',
  'sample_type', 'observation_count', 'report_id', 'frs_id', 'date_of_last_change',
  'retrieved', 'extra',
];

// Qlik field names, as listed by the app's FieldList on 2026-12-08.
const FIELDS = [
  'Standardized_FacilityName', 'FRS Site ID', 'State', 'SamplerName', 'SamplerType', 'Latitude',
  'Longitude', 'PeriodStartDate', 'PeriodEndDate', 'BenzeneAmt', 'CorrectedBenzeneAmt',
  'CorrectedBenzene_Y/N', 'BdlFlag', 'BdlAmt', 'OutlierFlag', 'SkippedFlag', 'PeriodAvg',
  'AnnualAvg', 'Report ID', 'Submission Time', 'CEDRI_ID', 'ResultsComments', 'SSMP_Y/N', 'Status',
];

const CAVEAT = [
  'EPA on this data: the benzene action level (9 ug/m3, rolling annual average delta-c) is not an',
  'ambient air standard; an exceedance is not a violation of the regulation but requires a root',
  'cause analysis and corrective action; and the program should not be used to monitor or assess',
  'emergency releases, since the two-week results are not immediately available.',
].join('\n');

function parseArgs(argv) {
  const a = { state: null, facility: null, frs: null, from: null, to: null, out: null, raw: null,
    list: false, header: false, normalize: null };
  for (let i = 0; i < argv.length; i++) {
    const k = argv[i];
    const v = () => { if (i + 1 >= argv.length) throw new Error(`${k} needs a value`); return argv[++i]; };
    if (k === '--state') a.state = v().toUpperCase();
    else if (k === '--facility') a.facility = v();
    else if (k === '--frs') a.frs = v();
    else if (k === '--from') a.from = v();
    else if (k === '--to') a.to = v();
    else if (k === '--out') a.out = v();
    else if (k === '--raw') a.raw = v();
    else if (k === '--list-facilities') a.list = true;
    else if (k === '--print-header') a.header = true;
    else if (k === '--normalize') a.normalize = v();
    else throw new Error(`unknown argument ${k}`);
  }
  for (const d of [a.from, a.to]) if (d && !/^\d{4}-\d{2}-\d{2}$/.test(d)) throw new Error(`dates are YYYY-MM-DD: ${d}`);
  return a;
}

const isNull = (s) => s === undefined || s === null || s === '' || s === '-';
const clean = (s) => (isNull(s) ? '' : String(s).trim());

function isoDate(mdy) {
  const m = /^(\d{1,2})\/(\d{1,2})\/(\d{4})$/.exec(clean(mdy));
  if (!m) return clean(mdy);
  return `${m[3]}-${m[1].padStart(2, '0')}-${m[2].padStart(2, '0')}`;
}

/** Qlik serial day number (days since 1899-12-30) to ISO; other text passes through. */
function serialDate(s) {
  const t = clean(s);
  if (!/^\d{5}$/.test(t)) return t;
  return new Date(Date.UTC(1899, 11, 30) + Number(t) * 86400000).toISOString().slice(0, 10);
}

function days(a, b) {
  const t0 = Date.parse(`${a}T00:00:00Z`);
  const t1 = Date.parse(`${b}T00:00:00Z`);
  return Number.isFinite(t0) && Number.isFinite(t1) ? Math.round((t1 - t0) / 86400000) : null;
}

function numText(s) {
  const t = clean(s).replace(/^</, '').trim();
  return t !== '' && Number.isFinite(Number(t)) ? String(Number(t)) : '';
}

/** Raw cube rows ({F, rows}) to deduplicated shared-schema records. */
function normalize(raw, retrieved) {
  const idx = Object.fromEntries(raw.F.map((f, i) => [f, i]));
  for (const f of FIELDS) if (!(f in idx)) throw new Error(`raw data lacks field ${f}`);
  const groups = new Map();
  for (const r of raw.rows) {
    const g = (f) => r[idx[f]];
    const start = isoDate(g('PeriodStartDate'));
    const end = isoDate(g('PeriodEndDate'));
    // Keyed on the CEDRI facility ID, which stays put when a refinery is renamed or sold and
    // across the several FRS IDs one refinery files under (P66 Alliance and Harvest Alliance
    // filed the same quarter twice). The name is the fallback when CEDRI_ID is blank.
    const site = clean(g('CEDRI_ID')) || clean(g('Standardized_FacilityName'));
    const key = [site, clean(g('SamplerName')), start, end].join('|');
    const rid = clean(g('Report ID'));
    const prev = groups.get(key);
    if (!prev) { groups.set(key, { row: r, ids: new Set([rid]) }); continue; }
    prev.ids.add(rid);
    if ((Number(rid) || 0) > (Number(clean(prev.row[idx['Report ID']])) || 0)) prev.row = r;
  }
  const out = [];
  for (const { row: r, ids } of groups.values()) {
    const g = (f) => r[idx[f]];
    const start = isoDate(g('PeriodStartDate'));
    const end = isoDate(g('PeriodEndDate'));
    const vt = clean(g('BenzeneAmt'));
    const bdl = clean(g('BdlFlag')).toLowerCase() === 'yes' || vt.startsWith('<');
    const flags = [];
    if (clean(g('OutlierFlag')).toLowerCase() === 'yes') flags.push('outlier');
    if (clean(g('SkippedFlag')).toLowerCase() === 'yes') flags.push('skipped');
    if (clean(g('CorrectedBenzene_Y/N')).toUpperCase().startsWith('Y')) flags.push('corrected');
    const coord = (f) => (numText(g(f)) === '' ? '' : clean(g(f)));
    if (coord('Latitude') === '' || coord('Longitude') === '') flags.push('no_coordinates');
    const extra = {
      period_delta_c: clean(g('PeriodAvg')), annual_delta_c: clean(g('AnnualAvg')),
      corrected_value: clean(g('CorrectedBenzeneAmt')), ssmp: clean(g('SSMP_Y/N')),
      cedri_id: clean(g('CEDRI_ID')), status: clean(g('Status')),
      report_ids: [...ids].filter(Boolean).sort((x, y) => Number(x) - Number(y)),
      comments: clean(g('ResultsComments')),
    };
    for (const k of Object.keys(extra)) if (extra[k] === '' || (Array.isArray(extra[k]) && !extra[k].length)) delete extra[k];
    const n = days(start, end);
    const frs = clean(g('FRS Site ID'));
    const rec = Object.fromEntries(SCHEMA.map((c) => [c, '']));
    Object.assign(rec, {
      source: 'epa-fenceline-dashboard', network: 'refinery-fenceline-63.658',
      site_id: frs, monitor_id: clean(g('SamplerName')), site_name: clean(g('Standardized_FacilityName')),
      latitude: coord('Latitude'), longitude: coord('Longitude'),
      parameter_code: '45201', parameter: 'Benzene', method_type: 'Method 325A/B',
      sample_start_local: start, sample_end_local: end, duration: n === null ? '' : `${n} DAY`,
      statistic: 'sample', value: numText(vt), value_text: vt, unit: 'ug/m3',
      mdl: clean(g('BdlAmt')), qualifier: bdl ? 'BDL' : '', validity: flags.join(';'),
      sample_type: clean(g('SamplerType')), observation_count: '1', report_id: clean(g('Report ID')),
      frs_id: frs, date_of_last_change: clean(g('Submission Time')), retrieved,
      extra: JSON.stringify(extra, Object.keys(extra).sort()),
    });
    out.push(rec);
  }
  out.sort((x, y) => (x.site_name + x.monitor_id + x.sample_start_local).localeCompare(y.site_name + y.monitor_id + y.sample_start_local));
  return out;
}

function csvCell(s) {
  const t = String(s ?? '');
  return /[",\n\r]/.test(t) ? `"${t.replace(/"/g, '""')}"` : t;
}

function toCsv(records) {
  const lines = [SCHEMA.join(',')];
  for (const r of records) lines.push(SCHEMA.map((c) => csvCell(r[c])).join(','));
  return lines.join('\n') + '\n';
}

async function withApp(fn) {
  const { chromium } = require('playwright');
  const browser = await chromium.launch({ headless: true });
  try {
    const page = await browser.newPage();
    await page.goto(PAGE, { waitUntil: 'domcontentloaded', timeout: 120000 });
    await page.waitForFunction(() => window.app && window.app.model, null, { timeout: 120000 });
    return await fn(page);
  } finally {
    await browser.close();
  }
}

/** Runs in the page: select a scope, build a cube over `fields`, page through it. */
async function pullCube(page, scope, fields) {
  return page.evaluate(async ({ scope, fields }) => {
    const app = window.app;
    await app.clearAll(true);
    for (const [field, values] of Object.entries(scope)) {
      if (values && values.length) await app.field(field).selectValues(values.map((v) => ({ qText: String(v) })), false, true);
    }
    const cube = await app.createCube({
      qDimensions: fields.map((f) => ({ qDef: { qFieldDefs: [f] }, qNullSuppression: false })),
      qMeasures: [],
    });
    const n = (await cube.getLayout()).qHyperCube.qSize.qcy;
    const h = Math.floor(9000 / fields.length);
    const rows = [];
    for (let top = 0; top < n; top += h) {
      const pg = await cube.getHyperCubeData('/qHyperCubeDef', [{ qTop: top, qLeft: 0, qWidth: fields.length, qHeight: Math.min(h, n - top) }]);
      for (const r of pg[0].qMatrix) rows.push(r.map((c) => (c.qIsNull ? '' : c.qText)));
    }
    return { F: fields, n, rows };
  }, { scope, fields });
}

async function listFacilities(page, state) {
  const F = ['Standardized_FacilityName', 'FRS Site ID', 'State', 'max_annualavg', 'FacilityTotalAnnAvgExceedances', 'maxperiodenddate', 'SSMP_Y/N'];
  const res = await pullCube(page, state ? { State: [state] } : {}, F);
  if (res.rows.length !== res.n) throw new Error(`fetched ${res.rows.length} of ${res.n} rows`);
  return res.rows.map((r) => Object.fromEntries(F.map((f, i) => [f, r[i]])));
}

async function main() {
  let a;
  try { a = parseArgs(process.argv.slice(2)); } catch (e) { console.error(e.message); process.exit(2); }
  const retrieved = new Date().toISOString().slice(0, 10);
  if (a.header) { console.log(SCHEMA.join(',')); return 0; }
  if (a.normalize) {
    const recs = normalize(JSON.parse(fs.readFileSync(a.normalize, 'utf8')), retrieved);
    process.stdout.write(toCsv(recs));
    return recs.length ? 0 : 3;
  }
  if (!a.list && !a.state && !a.facility && !a.frs) {
    console.error('give --state, --facility, --frs or --list-facilities (a national pull is several hundred thousand rows)');
    return 2;
  }
  try {
    return await withApp(async (page) => {
      if (a.list) {
        const fac = await listFacilities(page, a.state);
        if (!fac.length) { console.error('no facilities match'); return 3; }
        const byName = new Map();
        for (const f of fac) {
          const k = `${f.State}|${f.Standardized_FacilityName}`;
          const e = byName.get(k) || { ...f, frs: new Set() };
          e.frs.add(f['FRS Site ID']);
          byName.set(k, e);
        }
        console.log('State  max annual dc  annual-avg exceedances  last period end  SSMP  facility  [FRS IDs]');
        for (const f of [...byName.values()].sort((x, y) => (x.State + x.Standardized_FacilityName).localeCompare(y.State + y.Standardized_FacilityName))) {
          console.log(`${f.State.padEnd(6)} ${f.max_annualavg.padStart(13)}  ${f.FacilityTotalAnnAvgExceedances.padStart(22)}  ${serialDate(f.maxperiodenddate).padStart(15)}  ${f['SSMP_Y/N'].padEnd(4)}  ${f.Standardized_FacilityName}  [${[...f.frs].filter(Boolean).join(', ')}]`);
        }
        console.error('\nNames are as the dashboard standardizes them; one refinery can appear under several names and FRS IDs.');
        console.error(`\n${CAVEAT}`);
        return 0;
      }
      const scope = {};
      if (a.state) scope.State = [a.state];
      if (a.frs) scope['FRS Site ID'] = [a.frs];
      if (a.facility) {
        const fac = await listFacilities(page, a.state);
        const want = a.facility.toLowerCase();
        const names = [...new Set(fac.map((f) => f.Standardized_FacilityName).filter((n) => n.toLowerCase().includes(want)))];
        if (!names.length) { console.error(`no facility name contains "${a.facility}" (try --list-facilities)`); return 3; }
        console.error(`facilities matched: ${names.join('; ')}`);
        scope.Standardized_FacilityName = names;
      }
      const raw = await pullCube(page, scope, FIELDS);
      if (raw.rows.length !== raw.n) throw new Error(`fetched ${raw.rows.length} of ${raw.n} cube rows`);
      if (a.raw) fs.writeFileSync(a.raw, JSON.stringify({ retrieved, scope, ...raw }));
      let recs = normalize(raw, retrieved);
      if (a.from) recs = recs.filter((r) => r.sample_start_local >= a.from);
      if (a.to) recs = recs.filter((r) => r.sample_start_local <= a.to);
      if (!recs.length) { console.error(`no rows (cube had ${raw.n})`); return 3; }
      if (a.out) fs.writeFileSync(a.out, toCsv(recs)); else process.stdout.write(toCsv(recs));
      const fac = new Set(recs.map((r) => r.site_name));
      console.error(`${recs.length} sampler-periods (${raw.n} cube rows before removing resubmissions) from ${fac.size} facilit${fac.size === 1 ? 'y' : 'ies'} -> ${a.out || 'stdout'}`);
      console.error(`\n${CAVEAT}`);
      return 0;
    });
  } catch (e) {
    console.error(`fenceline dashboard error: ${e.message}`);
    return 5;
  }
}

// exitCode, not process.exit(): exit() drops piped stdout that has not flushed yet.
if (require.main === module) main().then((c) => { process.exitCode = c; });

module.exports = { SCHEMA, FIELDS, normalize, toCsv, isoDate, serialDate };
