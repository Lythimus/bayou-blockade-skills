'use strict';
// Reads the SONRIS cookies straight out of the user's own Chrome profile on macOS, so a
// reCAPTCHA solved in their everyday browser can be reused without DevTools. Nothing here
// talks to SONRIS. The browser transport launches this same installed Chrome, so the
// cookies are replayed by the binary (and TLS fingerprint) that earned them.
//
// Chrome encrypts cookie values with a key kept in the login keychain ("Chrome Safe
// Storage"). Reading it raises a macOS dialog the user must answer; that key decrypts
// every cookie in the profile, so only SONRIS rows are ever decrypted here.
const crypto = require('crypto');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { execFileSync } = require('child_process');

const SONRIS_HOST = 'sonlite.dnr.state.la.us';
const CHROME_DIR = path.join(os.homedir(), 'Library', 'Application Support', 'Google', 'Chrome');
const CHROME_APP_PLIST = '/Applications/Google Chrome.app/Contents/Info.plist';
// Chrome stores times as microseconds since 1601-01-01 UTC.
const WINDOWS_EPOCH_OFFSET_S = 11644473600;
const KEYCHAIN_TIMEOUT_MS = 120000;

function chromeTimeToIso(t) {
  const n = Number(t);
  if (!n) return null; // 0 marks a session cookie (no expiry)
  return new Date((n / 1e6 - WINDOWS_EPOCH_OFFSET_S) * 1000).toISOString();
}

function lastUsedProfile() {
  try {
    const state = JSON.parse(fs.readFileSync(path.join(CHROME_DIR, 'Local State'), 'utf8'));
    return (state.profile && state.profile.last_used) || 'Default';
  } catch (e) {
    return 'Default';
  }
}

function cookieDbPath(profileName) {
  const dir = path.join(CHROME_DIR, profileName);
  // Newer Chrome builds keep the store under Network/; older ones at the profile root.
  for (const p of [path.join(dir, 'Network', 'Cookies'), path.join(dir, 'Cookies')]) {
    if (fs.existsSync(p)) return p;
  }
  return null;
}

function installedChromeMajor() {
  try {
    const v = execFileSync('/usr/bin/defaults', ['read', CHROME_APP_PLIST, 'CFBundleShortVersionString'], {
      encoding: 'utf8',
    }).trim();
    return { version: v, major: parseInt(v, 10) || null };
  } catch (e) {
    return { version: null, major: null };
  }
}

/** Cookies whose domain covers the SONRIS host: host-only rows plus any parent-domain rows. */
function hostKeysFor(host) {
  const keys = [host];
  const parts = host.split('.');
  for (let i = 0; i < parts.length - 1; i++) keys.push('.' + parts.slice(i).join('.'));
  return keys;
}

/**
 * Copies the store (with its WAL/journal) into a private temp dir and reads SONRIS rows.
 * Chrome holds the live file open; reading a copy never contends with it, and opening the
 * copy read-write lets SQLite replay the WAL, which a read-only open without -shm can refuse.
 */
function readRows(dbPath, host) {
  const { DatabaseSync } = require('node:sqlite');
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'sonris-ck-'));
  fs.chmodSync(tmp, 0o700);
  try {
    const copy = path.join(tmp, 'Cookies');
    fs.copyFileSync(dbPath, copy);
    for (const suffix of ['-wal', '-journal']) {
      if (fs.existsSync(dbPath + suffix)) fs.copyFileSync(dbPath + suffix, copy + suffix);
    }
    const db = new DatabaseSync(copy);
    try {
      const metaRow = db.prepare("SELECT value FROM meta WHERE key = 'version'").get();
      const metaVersion = metaRow ? parseInt(metaRow.value, 10) : 0;
      const keys = hostKeysFor(host);
      const rows = db
        .prepare(
          `SELECT host_key, name, value, encrypted_value, path, is_httponly, is_secure,
                  CAST(expires_utc AS TEXT) AS expires_utc, CAST(creation_utc AS TEXT) AS creation_utc,
                  CAST(last_access_utc AS TEXT) AS last_access_utc
             FROM cookies WHERE host_key IN (${keys.map(() => '?').join(',')})`
        )
        .all(...keys);
      return { metaVersion, rows };
    } finally {
      db.close();
    }
  } finally {
    fs.rmSync(tmp, { recursive: true, force: true });
  }
}

function keychainPassword() {
  try {
    return execFileSync('/usr/bin/security', ['find-generic-password', '-w', '-s', 'Chrome Safe Storage'], {
      encoding: 'utf8',
      timeout: KEYCHAIN_TIMEOUT_MS,
      stdio: ['ignore', 'pipe', 'pipe'],
    }).trim();
  } catch (e) {
    const err = new Error(
      'could not read the "Chrome Safe Storage" key from the keychain (dialog denied, timed out, or no Chrome install). ' +
        'Use the Copy-as-cURL capture (--from-clipboard) instead.'
    );
    err.exitCode = 1;
    throw err;
  }
}

function decryptValue(row, key, metaVersion) {
  const enc = Buffer.from(row.encrypted_value || []);
  if (enc.length === 0) return row.value || '';
  const prefix = enc.subarray(0, 3).toString('latin1');
  if (prefix !== 'v10') {
    throw new Error(`cookie ${row.name} uses encryption scheme "${prefix}", which this reader doesn't handle`);
  }
  const decipher = crypto.createDecipheriv('aes-128-cbc', key, Buffer.alloc(16, 0x20));
  let plain = Buffer.concat([decipher.update(enc.subarray(3)), decipher.final()]);
  // From store version 24 on, Chrome prefixes the plaintext with SHA-256(host_key) so a value
  // can't be moved to another domain's row.
  if (metaVersion >= 24) {
    const expected = crypto.createHash('sha256').update(row.host_key).digest();
    if (plain.length < 32 || !plain.subarray(0, 32).equals(expected)) {
      throw new Error(`cookie ${row.name}: domain hash mismatch after decryption (wrong key or changed format)`);
    }
    plain = plain.subarray(32);
  }
  return plain.toString('utf8');
}

/**
 * Returns metadata for every SONRIS cookie in the profile. With { decrypt: true } it also
 * asks the keychain for Chrome's key and fills in `value`; without it, nothing secret is read.
 */
function readSonrisCookies({ profile, decrypt = false, host = SONRIS_HOST } = {}) {
  const profileName = profile || lastUsedProfile();
  const dbPath = cookieDbPath(profileName);
  if (!dbPath) {
    const e = new Error(`no Chrome cookie store found for profile "${profileName}" under ${CHROME_DIR}`);
    e.exitCode = 1;
    throw e;
  }
  const { metaVersion, rows } = readRows(dbPath, host);
  const now = Date.now();
  let key = null;
  if (decrypt && rows.length) {
    key = crypto.pbkdf2Sync(keychainPassword(), 'saltysalt', 1003, 16, 'sha1');
  }
  const cookies = rows.map((r) => {
    const expiresAt = chromeTimeToIso(r.expires_utc);
    return {
      name: r.name,
      hostKey: r.host_key,
      path: r.path,
      httpOnly: Boolean(r.is_httponly),
      secure: Boolean(r.is_secure),
      createdAt: chromeTimeToIso(r.creation_utc),
      lastAccessAt: chromeTimeToIso(r.last_access_utc),
      expiresAt,
      expired: Boolean(expiresAt && Date.parse(expiresAt) <= now),
      value: key ? decryptValue(r, key, metaVersion) : undefined,
    };
  });
  return { profileName, dbPath, metaVersion, cookies, chrome: installedChromeMajor() };
}

module.exports = { SONRIS_HOST, CHROME_DIR, readSonrisCookies, installedChromeMajor, chromeTimeToIso };
