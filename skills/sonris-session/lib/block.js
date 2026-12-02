'use strict';
// A block is remembered on disk because a console message does not stop the next
// invocation, and every extra request against a blocked address can prolong it.
const fs = require('fs');
const path = require('path');

const MARKER = path.join(__dirname, '..', '.session', 'blocked.json');
const EXIT_BLOCKED = 5;

const STOP_MESSAGE =
  'SONRIS appears to have blocked or rate-limited this IP address (SONRIS describes a 7-day ban). SONRIS traffic is paused. ' +
  'Do not retry, switch transports, or probe with curl or a browser. Tell the user and wait for their decision.';

function isSonris(url) {
  try {
    return new URL(url).hostname.endsWith('sonlite.dnr.state.la.us');
  } catch (e) {
    return false;
  }
}

/** Statuses that mean the address is blocked or rate-limited, not that one request failed. */
function isBlockStatus(status) {
  return status === 429 || status === 502 || status === 504 || (status >= 520 && status <= 527);
}

function readBlock() {
  try {
    return JSON.parse(fs.readFileSync(MARKER, 'utf8'));
  } catch (e) {
    // An unreadable but present marker still means "blocked".
    return fs.existsSync(MARKER) ? { at: 'unknown' } : null;
  }
}

function recordBlock(details) {
  if (!isSonris(details.url)) return;
  fs.mkdirSync(path.dirname(MARKER), { recursive: true });
  fs.writeFileSync(MARKER, JSON.stringify({ at: new Date().toISOString(), ...details }, null, 2) + '\n');
}

function blockedError() {
  const block = readBlock();
  if (!block) return null;
  const e = new Error(
    `${STOP_MESSAGE}\nRecorded ${block.at}${block.status ? ` (HTTP ${block.status})` : ''}. Marker: ${MARKER}`
  );
  e.exitCode = EXIT_BLOCKED;
  return e;
}

function assertNotBlocked(url) {
  if (url && !isSonris(url)) return;
  const e = blockedError();
  if (e) throw e;
}

function clearBlock() {
  fs.rmSync(MARKER, { force: true });
}

module.exports = { MARKER, EXIT_BLOCKED, STOP_MESSAGE, isSonris, isBlockStatus, readBlock, recordBlock, assertNotBlocked, clearBlock };
