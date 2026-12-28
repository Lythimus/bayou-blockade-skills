#!/usr/bin/env node
/**
 * sonris_count.js — charge browser-driven SONRIS requests to the shared cap.
 *
 * Claude in Chrome pages the document lists that sonris_get.js can't, and those page loads
 * reach SONRIS from the same IP address without passing through lib/pace.js. Running this
 * first keeps them inside the same budget. It sends nothing to SONRIS.
 *
 * Usage:
 *   node sonris_count.js <n>       log n requests about to be sent from the browser
 *   node sonris_count.js --status  show how much of each cap is used
 *
 * Exit codes: 0 logged, go ahead; 1 bad argument; 5 IP blocked or rate-limited; 6 the n
 * requests don't all fit under the cap (nothing logged; send none of them).
 */
const blocks = require('./lib/block');
const pace = require('./lib/pace');

const SMALLEST_CAP = Math.min(...pace.WINDOWS.map((w) => w.max));

function printStatus() {
  for (const w of pace.usage()) console.log(`last ${w.label}: ${w.count} of ${w.max}`);
}

function main(argv) {
  if (argv.length === 1 && argv[0] === '--status') {
    printStatus();
    return;
  }
  const n = argv.length === 1 && /^[1-9]\d*$/.test(argv[0]) ? parseInt(argv[0], 10) : 0;
  if (!n || n > SMALLEST_CAP) {
    console.error(`usage: sonris_count.js <n> | --status   (n: 1 to ${SMALLEST_CAP}; split a longer job into steps)`);
    process.exitCode = 1;
    return;
  }
  try {
    blocks.assertNotBlocked();
    pace.assertBudget(null, n);
  } catch (e) {
    console.error(e.message);
    process.exitCode = e.exitCode || 1;
    return;
  }
  pace.recordRequest(null, n);
  pace.markDone();
  console.log(`logged ${n} browser request${n === 1 ? '' : 's'}`);
  printStatus();
}

main(process.argv.slice(2));
