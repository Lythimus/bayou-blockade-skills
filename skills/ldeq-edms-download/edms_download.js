#!/usr/bin/env node
/**
 * ldeq-edms-download harness — local use only.
 *
 * Drives a real (headful) Chromium through the LDEQ EDMS UI to search,
 * select, and download documents. The download popup always shows a
 * classic reCAPTCHA v2 "I'm not a robot" checkbox (confirmed by reading
 * main.9fa4b2ed48b5f935.js: ngx-recaptcha2's `success` handler sets the
 * token and immediately calls createDownloadRequest() — no separate
 * submit button). This script cannot and does not solve that CAPTCHA;
 * it opens a visible window and waits for a human to click it.
 *
 * Usage:
 *   node edms_download.js --direct --doc 15257395 --doc 14091052 --out ./out
 *   node edms_download.js --direct --ids-file ids/4885.txt --ids-file ids/1738.txt --out ./out
 *   node edms_download.js --ai 26336 --doc 15257395 --doc 15257366 --out ./out   (grid mode)
 *   node edms_download.js --ai 26336 --all --out ./out                         (grid mode)
 *
 * EDMS refuses more than 20 documents per download request ("Max 20 selected"), so every
 * request is split into batches of 20, and each batch needs its own CAPTCHA solve.
 *
 * --direct opens EDMS's own download page, /doc/download?docid=<docIDSecured,...>, for each
 * batch. That is the page the grid's download button opens. It skips the grid entirely, so a
 * batch can hold any 20 IDs from any grid page or AI, and the grid's 2,000-row scan limit does
 * not apply. Grid mode selects rows by position, which only means something within one grid
 * page, so IDs spread over many pages cost one CAPTCHA per page there.
 */

const path = require('path');
const fs = require('fs');
const os = require('os');
const { execFileSync } = require('child_process');
const { chromium } = require('playwright');

const BASE = 'https://edms.deq.louisiana.gov/edmsv2';
// EDMS's stated per-request limit ("Max 20 selected"). Never raise it: the cap is enforced in
// the page's own button handler, and exceeding it would be working around the site's limit.
const BATCH_SIZE = 20;
const MAX_PAGES_TO_SCAN = 20; // safety cap when hunting for --doc ids across result pages

function parseArgs(argv) {
  const args = { doc: [], out: null, ai: null, all: false, direct: false, skipDone: false, batchSize: BATCH_SIZE, timeout: 3600 };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === '--ai') args.ai = argv[++i];
    else if (a === '--doc') args.doc.push(String(argv[++i]));
    else if (a === '--out') args.out = argv[++i];
    else if (a === '--all') args.all = true;
    else if (a === '--direct') args.direct = true;
    else if (a === '--skip-done') args.skipDone = true;
    // Accepted for old command lines; every batch already gets a new tab.
    else if (a === '--new-tab-per-batch') { /* no-op */ }
    else if (a === '--batch-size') args.batchSize = parseInt(argv[++i], 10);
    else if (a === '--ids-file') args.doc.push(...readIdsFile(argv[++i]));
    else if (a === '--timeout') args.timeout = parseInt(argv[++i], 10);
    else if (a === '--help' || a === '-h') { printHelp(); process.exit(0); }
    else { console.error(`Unknown argument: ${a}`); printHelp(); process.exit(1); }
  }
  args.doc = [...new Set(args.doc)];
  if (!(args.batchSize >= 1 && args.batchSize <= BATCH_SIZE)) {
    console.error(`error: --batch-size must be 1-${BATCH_SIZE} (the EDMS per-request limit)`); process.exit(1);
  }
  if (args.direct) {
    if (args.all) { console.error('error: --all needs grid mode (drop --direct)'); process.exit(1); }
    if (args.doc.length === 0) { console.error('error: --direct needs --doc <id> or --ids-file <path>'); process.exit(1); }
    const bad = args.doc.filter((d) => !/^\d+$/.test(d));
    if (bad.length) { console.error(`error: document IDs must be plain numbers: ${bad.join(', ')}`); process.exit(1); }
  } else if (!args.ai) { console.error('error: --ai <AI number> is required (or use --direct)'); process.exit(1); }
  if (!args.all && args.doc.length === 0) {
    console.error('error: pass --all to download every result, or one or more --doc <id>');
    process.exit(1);
  }
  if (!args.out) {
    const stamp = new Date().toISOString().replace(/[:.]/g, '-');
    args.out = path.join(os.homedir(), 'Downloads', `edms-${args.ai || 'direct'}-${stamp}`);
  }
  return args;
}

function printHelp() {
  console.log(`
ldeq-edms-download — download real files from LDEQ EDMS via a headful browser

  --direct            Open EDMS's download page directly for each batch of 20 IDs,
                       skipping the search grid. IDs may come from any AI. --ai is
                       not needed. Recommended for --doc / --ids-file runs.
  --ids-file <path>   File of plain document IDs, one per line (# comments and
                       blank lines ignored). Repeatable; merged with --doc.
  --batch-size <n>    With --direct: documents per batch, 1-20 (default 20). Smaller
                       batches are only useful for testing.
  --skip-done         With --direct: skip IDs already verified in <out>/batches.jsonl
                       from an earlier, interrupted run.
  --ai <number>       AI (Agency Interest) number to search (grid mode only)
  --doc <id>          Document ID to download (the plain numeric "Document ID"
                       column, e.g. 15257395). Repeatable.
  --all               Grid mode: download every result on the first results page
                       (up to 100 docs).
  --out <dir>         Output directory (default: ~/Downloads/edms-<AI|direct>-<ts>)
  --timeout <seconds> Max seconds to wait per batch for the CAPTCHA to be
                       solved and the zip to be assembled (default: 3600)

Every batch holds at most 20 documents, the EDMS limit. A visible Chrome window
will open; when it shows the "I'm not a robot" checkbox, click it (and solve any
image challenge Google shows).
`);
}

function readIdsFile(file) {
  return fs.readFileSync(file, 'utf8')
    .split(/\r?\n/)
    .map((l) => l.replace(/#.*/, '').trim())
    .filter(Boolean);
}

/** EDMS's docIDSecured is the UTF-16LE hex of the decimal document ID (15422657 -> "31003500..."). */
function securedId(docId) {
  return Buffer.from(String(docId), 'utf16le').toString('hex');
}

async function searchByAi(page, ai) {
  await page.goto(`${BASE}/quick-search`, { waitUntil: 'networkidle', timeout: 60000 });
  await page.fill('#aiNumbers', String(ai));
  await page.click('#search');
  await page.waitForSelector('tr.k-master-row', { timeout: 30000 });
  await page.waitForTimeout(500);
}

async function readGridRows(page) {
  // Row N and "Select Row" checkbox N are aligned 1:1 in DOM order (verified
  // against the live grid: both selectors return the same count and the
  // first checkbox toggles the first row).
  return page.evaluate(() => {
    const rows = Array.from(document.querySelectorAll('tr.k-master-row'));
    return rows.map((row, i) => {
      const cells = Array.from(row.querySelectorAll('td')).map((td) => td.innerText.trim());
      return { index: i, docId: cells[1] || null };
    });
  });
}

async function goToNextPage(page) {
  const next = await page.$('[title="Go to the next page"]');
  if (!next) return false;
  const disabled = await next.evaluate((el) => el.classList.contains('k-disabled'));
  if (disabled) return false;
  await next.click();
  await page.waitForTimeout(1500);
  return true;
}

/** Find grid row indices (on whichever page they end up on) matching requested docIds. */
async function locateRowsForDocIds(page, docIds) {
  const remaining = new Set(docIds.map(String));
  const found = []; // { docId, index, pageNum } — index is only valid on grid page pageNum
  let pageNum = 1;
  while (remaining.size > 0 && pageNum <= MAX_PAGES_TO_SCAN) {
    const rows = await readGridRows(page);
    for (const row of rows) {
      if (row.docId && remaining.has(row.docId)) {
        found.push({ docId: row.docId, index: row.index, pageNum });
        remaining.delete(row.docId);
      }
    }
    if (remaining.size === 0) break;
    const advanced = await goToNextPage(page);
    if (!advanced) break;
    pageNum++;
  }
  if (remaining.size > 0) {
    console.error(`warning: could not find these document IDs in the search results: ${[...remaining].join(', ')}`);
  }
  return found; // caller must navigate back to each row's pageNum before selecting by index
}

function chunk(arr, size) {
  const out = [];
  for (let i = 0; i < arr.length; i += size) out.push(arr.slice(i, i + size));
  return out;
}

async function selectRowsByIndex(page, indices) {
  const checkboxes = await page.$$('input[type="checkbox"][aria-label="Select Row"]');
  for (const idx of indices) {
    if (idx >= checkboxes.length) continue;
    await checkboxes[idx].click();
  }
}

/**
 * Click the download button, wait for the popup, walk the user through the CAPTCHA, capture the file.
 *
 * After the CAPTCHA is solved, EDMS does NOT auto-trigger a browser download event — it takes an
 * unpredictable amount of time (confirmed: minutes, growing with document count/size) to gather and
 * zip the requested documents server-side, then swaps in the text "Document has been processed." and
 * reveals `<a id="download-link" href="https://edms.deq.louisiana.gov/app/cache/<uuid>.zip">` (an SVG
 * icon, no text — a `:has-text("Download")` selector will never match it). Confirmed against a live
 * single-doc test (docid 31003500330030003800340035003700): once `#download-link` has a non-empty
 * href, fetching that href with `context.request.get()` (reusing the browser context's cookies) works
 * directly — status 200, valid zip — with no need to click the link or wait for a `download` event at
 * all. This avoids the popup's own click/navigation entirely and is more reliable than relying on
 * Playwright's `download` event, which this endpoint never fires.
 */
async function runDownloadBatch(context, page, outDir, batchLabel, timeoutSeconds) {
  const downloadBtn = await page.$('[title*="Download selected documents"]');
  if (!downloadBtn) throw new Error('Download button not found — selectors may be stale (EDMS UI changed).');

  console.log(`\n[${batchLabel}] opening download window...`);
  const [popup] = await Promise.all([
    context.waitForEvent('page'),
    downloadBtn.click(),
  ]);
  await popup.waitForLoadState('domcontentloaded').catch(() => {});
  return (await waitForZip(context, popup, outDir, batchLabel, timeoutSeconds)).dest;
}

/**
 * Same page the grid's download button opens, built from the IDs instead of grid selections.
 *
 * Each batch gets a fresh tab. The EDMS page skips its CAPTCHA widget for an hour after a success
 * in the same tab, but the server still requires a token on every request and refuses a reused
 * tab with "Recaptcha token is empty", leaving a page with no CAPTCHA to solve.
 */
async function runDirectBatch(context, docIds, outDir, batchLabel, timeoutSeconds) {
  if (docIds.length > BATCH_SIZE) throw new Error(`[${batchLabel}] ${docIds.length} IDs exceeds the EDMS limit of ${BATCH_SIZE}`);
  const url = `${BASE}/doc/download?docid=${docIds.map(securedId).join(',')}`;
  console.log(`\n[${batchLabel}] loading download page for ${docIds.join(', ')}`);
  const tab = await context.newPage();
  await tab.goto(url, { waitUntil: 'domcontentloaded', timeout: 60000 });
  return waitForZip(context, tab, outDir, batchLabel, timeoutSeconds);
}

async function waitForZip(context, popup, outDir, batchLabel, timeoutSeconds) {
  let popupClosed = false;
  const onClose = () => { popupClosed = true; };
  popup.on('close', onClose);

  // The page shows a refusal, but echo it here so it isn't mistaken for slow zip assembly.
  const onResponse = async (resp) => {
    if (!/document\/CreateDownloadRequest/i.test(resp.url())) return;
    const body = await resp.json().catch(() => null);
    if (body && body.hasErrors) {
      console.error(`[${batchLabel}] EDMS refused the request: ${body.errorsMessage || '(no message)'}`);
      console.error(`[${batchLabel}] >>> Follow any prompt in the Chrome window; still waiting until --timeout.`);
    } else if (body) {
      console.log(`[${batchLabel}] EDMS accepted the request; assembling the zip...`);
    }
  };
  popup.on('response', onResponse);

  console.log(`[${batchLabel}] Click the "I'm not a robot" checkbox in the Chrome window (and solve any`);
  console.log(`[${batchLabel}] image challenge). Waiting up to ${timeoutSeconds}s for the CAPTCHA and the zip...`);

  const deadline = Date.now() + timeoutSeconds * 1000;
  let href = null;
  let captchaShown = false;
  while (Date.now() < deadline && !popupClosed) {
    if (!captchaShown) {
      const frame = await popup.$('iframe[src*="recaptcha"]').catch(() => null);
      if (frame && (await frame.isVisible().catch(() => false))) {
        captchaShown = true;
        console.log(`[${batchLabel}] >>> CAPTCHA is showing in the Chrome window — please solve it.`);
      }
    }
    const link = await popup.$('#download-link').catch(() => null);
    if (link) {
      const visible = await link.isVisible().catch(() => false);
      if (visible) {
        href = await link.getAttribute('href').catch(() => null);
        if (href) break;
      }
    }
    await new Promise((r) => setTimeout(r, 1500));
  }

  if (!href) {
    if (popupClosed) {
      throw new Error(`[${batchLabel}] the download window was closed before the file was ready — batch cancelled.`);
    }
    throw new Error(`[${batchLabel}] timed out after ${timeoutSeconds}s waiting for the CAPTCHA to be solved / file to be ready. Re-run with --timeout <n> to allow more time.`);
  }

  console.log(`[${batchLabel}] file ready, fetching ${href}`);
  // Multi-hundred-page zips routinely exceed Playwright's default 30s request timeout.
  const resp = await context.request.get(href, { timeout: 900000 });
  if (!resp.ok()) {
    throw new Error(`[${batchLabel}] fetching ${href} returned HTTP ${resp.status()}`);
  }
  const buf = await resp.body();

  fs.mkdirSync(outDir, { recursive: true });
  const suggested = path.basename(new URL(href).pathname) || `edms-${batchLabel}.zip`;
  const dest = path.join(outDir, suggested);
  fs.writeFileSync(dest, buf);
  console.log(`[${batchLabel}] saved -> ${dest}`);

  popup.off('response', onResponse);
  popup.off('close', onClose);
  await popup.close().catch(() => {});
  return { dest, captchaShown };
}

/**
 * EDMS names each zip entry <docid>.pdf (alongside _README.txt and _INDEX.csv). Comparing those
 * names to the request is the only check that the zip holds what was asked for, since the
 * download page never echoes the IDs back.
 */
function verifyZip(zipPath, wanted) {
  const entries = execFileSync('unzip', ['-Z1', zipPath], { encoding: 'utf8' }).split('\n').filter(Boolean);
  const got = new Set(entries.map((e) => path.basename(e).match(/^(\d+)\.pdf$/i)).filter(Boolean).map((m) => m[1]));
  const want = new Set(wanted.map(String));
  return {
    got: [...got].filter((id) => want.has(id)),
    missing: [...want].filter((id) => !got.has(id)),
    extra: [...got].filter((id) => !want.has(id)),
  };
}

function doneIds(outDir) {
  const manifest = path.join(outDir, 'batches.jsonl');
  if (!fs.existsSync(manifest)) return new Set();
  const ids = new Set();
  for (const line of fs.readFileSync(manifest, 'utf8').split('\n').filter(Boolean)) {
    try { for (const id of JSON.parse(line).got || []) ids.add(String(id)); } catch { /* partial line from a killed run */ }
  }
  return ids;
}

async function runDirect(context, page, args) {
  // Load the app once so the session cookie exists before the first download page opens.
  await page.goto(`${BASE}/quick-search`, { waitUntil: 'networkidle', timeout: 60000 });

  let ids = args.doc;
  if (args.skipDone) {
    const done = doneIds(args.out);
    const before = ids.length;
    ids = ids.filter((id) => !done.has(id));
    console.log(`--skip-done: ${before - ids.length} already downloaded, ${ids.length} left.`);
  }
  const batches = chunk(ids, args.batchSize);
  console.log(`${ids.length} document(s) in ${batches.length} batch(es) of up to ${args.batchSize}.`);
  console.log('Each batch opens its own tab and needs its own CAPTCHA.');

  fs.mkdirSync(args.out, { recursive: true });
  const manifest = path.join(args.out, 'batches.jsonl');
  const saved = [];
  const problems = [];
  let solves = 0;
  for (let i = 0; i < batches.length; i++) {
    const label = `batch ${i + 1}/${batches.length}`;
    const r = await runDirectBatch(context, batches[i], args.out, label, args.timeout);
    const dest = r.dest;
    if (r.captchaShown) solves++;
    const v = verifyZip(dest, batches[i]);
    fs.appendFileSync(manifest, JSON.stringify({ at: new Date().toISOString(), zip: path.basename(dest), captcha: r.captchaShown, requested: batches[i], ...v }) + '\n');
    if (v.missing.length || v.extra.length) {
      const msg = `[${label}] ZIP CONTENTS DIFFER FROM REQUEST — missing: ${v.missing.join(', ') || 'none'}; unexpected: ${v.extra.join(', ') || 'none'}`;
      console.error(msg);
      problems.push(msg);
    } else {
      console.log(`[${label}] verified ${v.got.length}/${batches[i].length} documents in ${path.basename(dest)}`);
    }
    saved.push(dest);
  }
  console.log(`\nCAPTCHAs shown: ${solves} of ${batches.length} batch(es).`);
  return { saved, problems };
}

async function main() {
  const args = parseArgs(process.argv.slice(2));

  const profileDir = path.join(__dirname, '.pw-profile');
  fs.mkdirSync(profileDir, { recursive: true });

  const context = await chromium.launchPersistentContext(profileDir, {
    headless: false,
    acceptDownloads: true,
    viewport: { width: 1280, height: 900 },
  });
  const page = context.pages()[0] || (await context.newPage());

  let saved = [];
  let problems = [];
  try {
    if (args.direct) {
      ({ saved, problems } = await runDirect(context, page, args));
      return;
    }
    console.log(`Searching AI ${args.ai}...`);
    await searchByAi(page, args.ai);

    // Row indices are positions within one grid page, so each batch holds rows from a single page.
    let batches; // { pageNum, indices: number[], docIds: string[] }[]
    if (args.doc.length > 0) {
      const located = await locateRowsForDocIds(page, args.doc);
      if (located.length === 0) throw new Error('None of the requested --doc IDs were found in the search results.');
      const byPage = new Map();
      for (const g of located) byPage.set(g.pageNum, [...(byPage.get(g.pageNum) || []), g]);
      batches = [];
      for (const [pageNum, group] of [...byPage.entries()].sort((a, b) => a[0] - b[0])) {
        for (const c of chunk(group, BATCH_SIZE)) {
          batches.push({ pageNum, indices: c.map((g) => g.index), docIds: c.map((g) => g.docId) });
        }
      }
    } else {
      // --all: current (first) results page only, batched by 20.
      const rows = await readGridRows(page);
      if (rows.length === 0) throw new Error('No search results found for this AI number.');
      console.log(`Found ${rows.length} document(s) on the results page. Downloading in batches of ${BATCH_SIZE}.`);
      batches = chunk(rows, BATCH_SIZE).map((c) => ({ pageNum: 1, indices: c.map((r) => r.index), docIds: c.map((r) => r.docId) }));
    }

    for (let i = 0; i < batches.length; i++) {
      const label = `batch ${i + 1}/${batches.length}`;
      // Locating --doc rows may have paginated past this batch's page, and the popup from the
      // previous batch may have disturbed the grid, so re-search and walk to the batch's page.
      // Then confirm the rows at those indices are the requested IDs before selecting: selecting
      // by index on the wrong page silently downloads unrelated documents.
      await searchByAi(page, args.ai);
      for (let p = 1; p < batches[i].pageNum; p++) {
        if (!(await goToNextPage(page))) throw new Error(`could not reach grid page ${batches[i].pageNum}`);
      }
      const onPage = (await readGridRows(page)).filter((r) => batches[i].indices.includes(r.index)).map((r) => r.docId);
      const want = batches[i].docIds.slice().sort();
      if (JSON.stringify(onPage.slice().sort()) !== JSON.stringify(want)) {
        throw new Error(`[${label}] row/ID mismatch on grid page ${batches[i].pageNum}: wanted ${want.join(', ')}, grid has ${onPage.join(', ')}. Results order may have changed; re-run.`);
      }
      console.log(`[${label}] grid page ${batches[i].pageNum}: selecting ${onPage.join(', ')}`);
      await selectRowsByIndex(page, batches[i].indices);
      const dest = await runDownloadBatch(context, page, args.out, label, args.timeout);
      saved.push(dest);
    }
  } finally {
    await context.close().catch(() => {});
    console.log('\nSaved files:');
    for (const f of saved) console.log(f);
    if (problems.length) {
      console.error(`\n${problems.length} batch(es) did not match the request (details in batches.jsonl):`);
      for (const m of problems) console.error(m);
      process.exitCode = 2;
    }
  }
}

main().catch((e) => {
  console.error(`\nerror: ${e.message}`);
  process.exit(1);
});
