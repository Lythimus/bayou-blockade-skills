'use strict';
// Counts SONRIS requests across every run and every Claude session on this machine. The
// per-run --max and the inter-request throttle both allow a burst: on 2026-11-23 about 35
// document requests in three minutes, all within the defaults, preceded the IP block. The
// log lives in .session/ so separate runs and concurrent sessions draw on one budget.
const fs = require('fs');
const path = require('path');
const { isSonris } = require('./block');

const DIR = path.join(__dirname, '..', '.session');
const LOG = path.join(DIR, 'request_log');
const LAST = path.join(DIR, 'last_request');
const EXIT_RATE_CAP = 6;
const DAY_MS = 24 * 60 * 60 * 1000;

// Sized from sessions that did not draw a block (2026-11-29: batches of 10, 5, 4 and 7
// over about half an hour), not from what the site might tolerate.
const WINDOWS = [
  { ms: 10 * 60 * 1000, max: 20, label: '10 minutes' },
  { ms: 60 * 60 * 1000, max: 60, label: 'hour' },
  { ms: DAY_MS, max: 150, label: '24 hours' },
];

function readLog(now) {
  let raw = '';
  try {
    raw = fs.readFileSync(LOG, 'utf8');
  } catch (e) {
    return [];
  }
  return raw
    .split('\n')
    .map((l) => parseInt(l, 10))
    .filter((t) => Number.isFinite(t) && t > now - DAY_MS);
}

/** Returns null when a request may go now, else { window, count, retryAt }. */
function checkBudget(url, now = Date.now()) {
  if (url && !isSonris(url)) return null;
  const times = readLog(now).sort((a, b) => a - b);
  for (const w of WINDOWS) {
    const inWindow = times.filter((t) => t > now - w.ms);
    if (inWindow.length >= w.max) {
      return { window: w, count: inWindow.length, retryAt: inWindow[inWindow.length - w.max] + w.ms };
    }
  }
  return null;
}

function assertBudget(url) {
  const over = checkBudget(url);
  if (!over) return;
  const e = new Error(
    `SONRIS request cap reached: ${over.count} requests in the last ${over.window.label} (cap ${over.window.max}, ` +
      `counted across all runs and sessions). Next request allowed after ${new Date(over.retryAt).toLocaleString()}. ` +
      'Do not raise the cap or work around it; resume after that time.'
  );
  e.exitCode = EXIT_RATE_CAP;
  e.retryAt = over.retryAt;
  throw e;
}

/** Call immediately before sending, so a request that errors still counts. */
function recordRequest(url) {
  if (url && !isSonris(url)) return;
  const now = Date.now();
  fs.mkdirSync(DIR, { recursive: true });
  fs.appendFileSync(LOG, `${now}\n`);
  try {
    if (fs.statSync(LOG).size > 64 * 1024) {
      fs.writeFileSync(LOG, readLog(now).map((t) => `${t}\n`).join(''));
    }
  } catch (e) {
    // pruning is housekeeping; the count stays correct without it
  }
}

/** Call when a request finishes; the throttle measures from completion, not start. */
function markDone(url) {
  if (url && !isSonris(url)) return;
  try {
    fs.mkdirSync(DIR, { recursive: true });
    fs.writeFileSync(LAST, String(Date.now()));
  } catch (e) {
    // pacing still holds within this run
  }
}

function lastRequestAt() {
  try {
    return parseInt(fs.readFileSync(LAST, 'utf8'), 10) || 0;
  } catch (e) {
    return 0;
  }
}

module.exports = { EXIT_RATE_CAP, WINDOWS, LOG, checkBudget, assertBudget, recordRequest, markDone, lastRequestAt };
