---
name: sonris-session
description: Establish or check the SONRIS session that every other SONRIS skill depends on, by capturing a browser session the user already solved a reCAPTCHA in
allowed-tools: Bash, AskUserQuestion
metadata:
  freshness-cadence: "quarterly"
  freshness-watch: "SONRIS reCAPTCHA and session-capture flow"
---

# SONRIS Session

SONRIS (`sonlite.dnr.state.la.us`) — Louisiana's Strategic Online Natural Resources
Information System, the system of record for oil/gas/injection wells, permits, and the
Class VI carbon-sequestration program — gates **every** path under `/ords/` behind a
reCAPTCHA Enterprise challenge sitting in front of Cloudflare. An un-cookied request 302s
to `SONRIS_CAPTCHA_PKG.SHOW_CAPTCHA_apex`, site-wide, regardless of which page was
requested.

**A saved session is more than a cookie.** Cloudflare scores the whole shape of a
request — which headers are present, their order, and the TLS/HTTP2 fingerprint
underneath them — not just whether a valid `SONRIS_CAPTCHA2.0` cookie is attached. A
request that carries a perfectly valid cookie can still be challenged if its header set or
transport fingerprint doesn't look like a browser. (A 502/504/52x is different: see
"A 502, 504 or 52x means blocked".) This skill's job is capturing a *complete* session — cookies, full
header set, and header order — from a request the user's own browser actually made, and
`sonris_get.js` replays it over whichever transport on this machine best matches that
browser's fingerprint.

**This does not, and will not, solve the CAPTCHA automatically.** No solver service. The
challenge gets solved by a real person, once, in their own browser. Everything
downstream of that is what gets automated.

**This is local-only.** The session profile is saved to `.session/profile.json` next to
this script — gitignored, never committed, never shared off this machine.

> **Ban-risk note (accepted by the user for this project):** SONRIS's Terms of Use
> discourage automated access and describe a 7-day IP ban for detected bot-like behavior.
> `sonris_get.js` throttles requests and caps them per run specifically to reduce that
> risk, but it does not eliminate it. A permanent block (e.g. a known-bad IP range like
> TOR) shows a "Sorry, you have been blocked" page. A Cloudflare challenge on an otherwise-valid
> session shows up as a 403/503 page; a 502/504/52x means the address is blocked. If bulk data
> becomes the actual need, SONRIS's paid Data Subscription Service is the sanctioned
> path — mention it if a search is turning into hundreds of requests.

## A 502, 504 or 52x means blocked: stop

SONRIS blocks by IP address and describes the ban as 7 days. When one of these statuses, a 429
(rate limited), or the "Sorry, you have been blocked" page appears:

1. **Send nothing else to `sonlite.dnr.state.la.us`.** No retry, no longer pause and try
   again, no other transport, no Chrome or browser-tool navigation, no `curl` to see whether
   it has lifted. Each of those is another request from a blocked address.
2. **Tell the user the IP appears to be blocked and that SONRIS traffic is paused** until they
   say otherwise. Offer: wait out the 7 days; they download the documents by hand; ask the
   agency for them; or the paid Data Subscription Service. Don't propose changing IP address
   to get around the block.
3. **Write down what preceded it** (request count, time span, transport, first failing URL) in
   the project's working notes, so the same pattern isn't repeated.

The scripts exit `5` and write `.session/blocked.json`. While that file exists, they refuse to
send anything. `sonris_session.js --clear-block` removes it; run it only when the user says so
in words. Don't chain it into another command. The marker can't stop a hand-written `curl` or a
browser tool, so rule 1 covers those.

**Before any batch:**
- Fetch one document on its own and check it with `file` before requesting the rest. A 200
  response can be a few hundred bytes of HTML. `sonris_get.js` rejects an HTML body for a
  document (exit 3) whatever its Content-Type, but check anyway.
- Send nothing to `sonlite.dnr.state.la.us` except through `sonris_get.js` or the Claude in
  Chrome steps these skills describe. That means no `curl`, `wget`, Python or Node requests,
  with or without the session cookie, and no `-w '%{http_code}'` checks. For an APEX
  `wwv_flow.ajax` POST, use `sonris_get.js --url <url> --data-file <body>`.
- Before any Claude in Chrome step on SONRIS, count the requests it will send and run
  `node ~/.claude/plugins/bayou/skills/sonris-session/sonris_count.js <n>`. Go ahead only on
  exit 0. Exit 5 means blocked: stop and tell the user. Exit 6 means over the cap: wait.
- Don't switch `--transport` on your own to make a download work. `curl` and `node` are
  refused for documents.
- One `--url-file` run, not a shell loop of single-URL calls.

## Request cap (exit 6)

Every SONRIS request from `sonris_get.js`, `--probe`, `--headful` and `sonris_login.js` is logged
in `.session/request_log`. That includes the browser transport's landing-page load. The cap
covers all runs and all Claude sessions on this machine. The browser is not counted
automatically, so log Claude in Chrome requests first with `sonris_count.js <n>`, which also
checks the block marker. Count one for each page load, "Rows" change, pager click, filter or
search, and two for a `finddocuments?idx=...&val=...` URL, because it redirects to the results page.
`sonris_count.js --status` shows what is used. The caps:

| Window | Cap |
|---|---|
| 10 minutes | 20 |
| 1 hour | 60 |
| 24 hours | 150 |

At the cap the script stops before sending, exits `6`, prints the time the next request is
allowed, and writes the unfetched URLs to `sonris_resume_<ts>.txt`. Wait until then and resume
with `--url-file`. Don't edit the log or the caps. The 2026-11-23 block followed about 35
document requests in three minutes, all within the per-run limits. If a task needs more than
the daily cap, it belongs to the user's choice of a hand download, a records request, or the
paid Data Subscription Service.

## Prerequisites

One-time setup, from this skill's directory:

```bash
cd ~/.claude/plugins/bayou/skills/sonris-session
PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 npm install
```

Reuses whatever Chromium build Playwright already has cached
(`~/Library/Caches/ms-playwright/`), or a real installed Chrome/Brave if present — see
"Transports" below. If `node -e "require.resolve('playwright')"` run from this directory
succeeds, setup is done.

## Checking session status

Before doing anything else in a `sonris-*` skill, check whether a usable session already
exists:

```bash
node ~/.claude/plugins/bayou/skills/sonris-session/sonris_session.js --check
```

Add `--probe` to actually issue one live request and confirm the session works, rather
than just reporting what's on disk — more reliable than guessing from age, since expiry
isn't the failure mode here (see below):

```bash
node ~/.claude/plugins/bayou/skills/sonris-session/sonris_session.js --check --probe
```

If it reports a working session, skip straight to the calling skill's own work — don't
re-prompt for a CAPTCHA solve unnecessarily.

## Establishing a session — manual capture is the default

**1. Manual capture (default):** the user solves the CAPTCHA in their own real browser
(which already has real cookies, plugins, and a matching TLS fingerprint — nothing to
fake), then hands that request back:

```bash
node ~/.claude/plugins/bayou/skills/sonris-session/sonris_session.js
```

Walk the user through it:
> 1. In your normal browser, go to `https://sonlite.dnr.state.la.us` and solve the
>    reCAPTCHA if prompted (any SONRIS search page works).
> 2. Open DevTools → Network tab, then reload or click a link so a request to
>    `sonlite.dnr.state.la.us` appears in the list.
> 3. Right-click that request → Copy → **Copy as cURL (bash)**.
> 4. Paste it into the terminal running the command above, then press Ctrl-D.

This captures the full header set (in the order the browser sent it) and every cookie —
not just `SONRIS_CAPTCHA2.0`, but the APEX `ORA_WWV_*` session cookies that travel
alongside it. That's what makes the replay in `sonris_get.js` look like the same browser,
not a script wearing its cookie.

Faster variants of the same idea:
- `--curl-file <path>` — read the paste from a file instead of stdin.
- `--from-clipboard` — read it via `pbpaste` (skip the paste-into-terminal step).
- `--cookie "<token>"` — quick path if only the cookie value is at hand. Saves it with a
  default Chrome header set rather than a captured one — works, but fingerprints worse
  than a full capture. Prefer the default mode when practical.

**When Claude runs the capture,** ask the user to copy it and reply "copied", not paste it:
a paste puts the session cookies in the chat transcript. Load with `--from-clipboard`, then
clear the clipboard (`pbcopy </dev/null`).

**Which request to copy.** Ask for the page request of a search that shows results
(`.../ucmsearch/finddocuments?...`). Observed 2026-11-29: a capture of a background
`wwv_flow.ajax` request without a `__cf_bm` cookie loaded fine but was CAPTCHA-gated on its
first search (exit 2). A second `wwv_flow.ajax` capture that did include `__cf_bm` worked.
One case each, so the cause isn't established.

**1b. Read from Chrome (no DevTools, macOS + Google Chrome):** after the user solves the
reCAPTCHA in their everyday Chrome, read the cookies straight from Chrome's cookie store:

```bash
node ~/.claude/plugins/bayou/skills/sonris-session/sonris_session.js --from-chrome --dry-run   # look first
node ~/.claude/plugins/bayou/skills/sonris-session/sonris_session.js --from-chrome
```

- Nothing is sent to SONRIS; it reads a copy of `~/Library/Application Support/Google/Chrome/<profile>/Cookies`
  and decrypts only the SONRIS rows. The listing shows names, lengths, a sha-256 prefix and
  expiry, never values.
- **Tell the user before running it:** macOS shows a keychain dialog for "Chrome Safe
  Storage". They should choose **Allow**, not **Always Allow**: that key decrypts every
  cookie in their Chrome profile. The command waits up to 2 minutes, then exits 1; if they
  decline, fall back to the Copy-as-cURL capture.
- It gets the httpOnly APEX `ORA_WWV_*` cookies a page script can't see. Headers are copied
  from the previous capture when its Chrome major version matches the installed Chrome;
  otherwise a default set without `sec-ch-ua` is used. The browser transport sends Chrome's
  own headers anyway, so this matters only to curl-impersonate.
- Chrome writes cookies to disk shortly after it receives them, and `__cf_bm` lasts about
  30 minutes. Have the user load a SONRIS search page in Chrome, wait ~30 s, then run it.
  The command notes a missing `__cf_bm` (see the 2026-11-29 observation above).
- If Chrome's `SONRIS_CAPTCHA2.0` is the one already saved, it says so: no new solve
  happened in Chrome. The saved `cookieMeta` lets `--check` print when the CAPTCHA cookie
  expires (7 days after the solve, as of 2026-12-01).
- Decryption was verified on 2026-12-01 (Chrome 158, cookie store version 24) against a
  capture of the same cookies. A live SONRIS run from a `--from-chrome` session hasn't been
  made yet.

**2. Headful solve**, if a full capture isn't practical (e.g. no comfort with DevTools) or
the user doesn't already have SONRIS open:

```bash
node ~/.claude/plugins/bayou/skills/sonris-session/sonris_session.js --headful
```

Tell the user first: **a visible, stealth-hardened browser window will open** on SONRIS
(the real installed Chrome/Brave if found, Playwright's bundled Chromium otherwise — see
"Transports"). If a reCAPTCHA challenge appears, they solve it in that window — nothing
else needs to be touched. The script waits for the resulting cookie, then re-navigates
once to capture the browser's own real header set, and saves both. Waits up to
`--timeout` seconds (default 300).

## Transports (why `sonris_get.js` doesn't just use the captured headers directly)

A captured Chrome header set is only half of what a bot-detector scores. The TLS
handshake and HTTP/2 frame layer underneath it are a separate fingerprint (JA3/JA4,
ALPN negotiation, SETTINGS ordering) — and **putting a Chrome header set on a
non-Chrome connection is a mismatch, which reads as a stronger bot signal than an
honest tool signature would have.** So `sonris_get.js --transport auto` (the default)
picks the best-matching transport actually available on this machine, in order:

1. **`curl-impersonate`** — reproduces Chrome's real TLS/HTTP2 fingerprint. Best fidelity.
   Not installed by default; if the user wants to install it,
   `brew install curl-impersonate` provides `curl_chrome131` etc.
2. **Real browser** (Playwright + stealth hardening) — nothing to spoof, it *is* a
   browser. Slower per-request; used automatically when tier 1 isn't available. See
   "The browser transport" below for how it behaves.
3. **System `curl`** — exact header layer and order, but curl's own TLS fingerprint.
4. **Node `fetch`** — last resort.

`auto` uses only the first two. If neither is installed, `sonris_get.js` refuses to run; it
doesn't fall back to curl or node on its own. `--transport curl|node` is refused for document
URLs. Force a tier for searches only when the user asks, never to get past a block or a failed
request. Use `--dry-run` to print the
exact headers a request would send, in order, with cookie values redacted — useful to
eyeball against DevTools without spending a real request.

## The browser transport

- **One visible window per `sonris_get.js` run.** It opens once, every URL in the run goes
  through it, and it quits cleanly at the end (CDP `Browser.close`, the same as Cmd-Q).
  Keep it visible (`headless: false` is the default). The user believes a hidden window
  invites a ban, and a visible one lets them see what is being fetched.
- **Documents are fetched from inside the page, not navigated to.** For a `dDocname`
  or `dID` URL, the window first lands on the captured Referer page (once per run, with a
  2–4 s pause after it), then runs a same-origin `fetch` from there. For the current
  capture, that landing page is `…/ords/r/sonris_pub/document_access/home`; without a
  same-origin Referer it is the site root. If the landing load fails (no response, HTTP 400 or
  above, or a CAPTCHA redirect), the run stops there and the document isn't requested. A POST
  (`--data`) also goes through this in-page fetch. The fetch carries the session cookies and a
  same-origin Referer. Its `Sec-Fetch-Mode`/`Dest` are `cors`/`empty`, not the
  `navigate`/`document` of a clicked link, so it is a real browser request with a different
  shape. This avoids Chrome's download handler:
  on 2026-10-07, installed Chrome 154.0.8037.98 crashed (`EXC_BAD_ACCESS`, about 3 s after
  launch) on **every** Playwright-managed PDF download. That was 13 "Google Chrome quit
  unexpectedly" dialogs in 11 minutes and about half the downloads lost. It reproduced
  offline against a local PDF, so the cause was not SONRIS.
- **Untested against SONRIS (as of 2026-10-07):** how SONRIS treats the in-page fetch shape,
  and whether `redirectUrl.jsp` redirects off `sonlite.dnr.state.la.us`. For the first
  live use, run one search and one download, then stop and check them. If it does, the in-page fetch fails with an "in-page fetch
  failed … may redirect to another host" error. If you see that, open one document by hand
  in the user's browser to see where it lands; don't switch transports to work around it.
- **Batch each step into one call** (`--url-file`): all searches in one run, then all
  downloads in another. Calling once per URL from a shell loop opens and closes a window per
  URL. That looks machine-like to the site, and each launch is another chance of a crash
  dialog on the user's screen.
- **One window per run doesn't make it faster.** The throttle and `--max` are unchanged.
  The minimum gap is also enforced across runs (timestamp in `.session/last_request`), so a
  loop of single-URL calls is paced like one batch. Don't lower `--throttle` to compensate
  for anything.
- **If the window crashes or is closed mid-run**, `sonris_get.js` stops (exit 4) instead of
  relaunching. It writes the unfetched URLs to `sonris_resume_<ts>.txt` in the output
  directory. Find out why before resuming, and never retry in a loop.
- `--transport curl` and `--transport node` are refused for documents: they put Chrome headers
  on a non-browser TLS fingerprint. On 2026-11-23 a switch to curl to "fix" HTML-stub
  downloads came just before the block.

## Using the session from other skills

Other skills never touch the session file directly — they call:

```bash
node ~/.claude/plugins/bayou/skills/sonris-session/sonris_get.js \
  --url "<constructed SONRIS URL>" --throttle 2500
```

`sonris_get.js` loads the saved session, throttles between requests with jittered pacing,
caps how many it'll do in one run, replays the captured headers (with a `navigate` or
`ajax` preset layered on top — pass `--as ajax` for `wwv_flow.ajax`/LOV endpoints), and
classifies the response rather than trusting it blindly. See its `--help` for the full
flag set. Unknown flags are rejected with a one-line error (`--out` is not `--out-dir`).

For an APEX ajax request, put the form body in a file and pass `--data-file <path>` with one
`--url`. That sends a POST through the same guarded path (`--as ajax` is implied). Don't
hand-build a `curl` for it.

Any stop with URLs left (exit 2 to 6) writes them, starting with the one that failed, to
`sonris_resume_<ts>.txt` in `--out-dir` or the current directory.

With `--out-dir`, documents are saved under the name the server gives (Content-Disposition,
for example `23453427~1.pdf`; the `~1` likely comes from the server, not from collision
handling) or else
`<dDocname>.pdf`. `idx`/`val` search pages are saved as `search_<idx>_<val>.html`. Existing
files with the same name are overwritten.

## Registered-account login (`sonris_login.js`) — a separate, deeper tier

The anonymous CAPTCHA-passed session above gets past the edge gate but never
authenticates as anyone. Some SONRIS pages go a step further and redirect even a
CAPTCHA-passed anonymous session to a login form — e.g. a CUP (Coastal Use Permit)
application's "View Comments" page (`f?p=129:560`), which turns out to be the
**interagency review comment log** (CPRA, LDWF, State Land Office, DCE, etc.), not a
public notice/comment period. A CAPTCHA-passed script session is sent to a login form.

**Try the user's own browser first**, after checking that `.session/blocked.json` doesn't exist.
On 2026-11-29,
`https://sonlite.dnr.state.la.us/ords/f?p=129:560:0::::P560_CUP_NUM:<CUP number>` opened in
the user's Chrome (Claude in Chrome, session ID `0`) with no login prompt and showed all
entries ("1 - 33 of 33"). Whether that browser already held a login isn't known. One page view,
read with `get_page_text`; if it shows a login form, the user logs in there themselves.
The log also lists public comments and applicant filings. A new comment can read "Comment Yet to
be Reviewed by OPC Analyst", so a search of the log doesn't cover its content.

The script login below needs a registered account.

If the user has one, it is stored as `SONRIS_USERNAME` / `SONRIS_PASSWORD` (see
`bayou-credentials.example.md`; store with `bayou_creds.py set`). Log in and, optionally, fetch one
authenticated page in the same browser session:

```bash
node ~/.claude/plugins/bayou/skills/sonris-session/sonris_login.js \
  --username "$(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/bayou_creds.py" get SONRIS_USERNAME)" \
  --password "$(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/bayou_creds.py" get SONRIS_PASSWORD)" \
  --then-url 'https://sonlite.dnr.state.la.us/ords/f?p=129:560:SESSION:::0:P560_CUP_NUM:P20260152'
```

Oracle APEX mints a fresh numeric session/instance ID on login that can't be known in
advance, so a `--then-url` can't hardcode one — pass the literal token `SESSION` where the
instance ID goes and the script substitutes the real post-login ID it landed on. Prints
`{url,finalUrl,status,body}` as JSON on success. Drives a real stealth-hardened Playwright
browser end to end (fill form, click "Log In", follow the resulting navigation) rather than
replaying a raw POST, because APEX page submissions carry a per-page CSRF/session-state
checksum that a static replay can't reconstruct.

Saves the authenticated cookies to `.session/auth_profile.json` — separate from
`.session/profile.json` (the anonymous capture every other `sonris-*` skill shares), so
logging in here never overwrites that.

Confirmed working 2026-09-06 against a real CUP application's comments page.

Exit codes: `0` ok, `1` script error, `2` login failed (bad credentials, or the login
form's markup changed and the `#P101_USERNAME`/`#P101_PASSWORD`/"Log In" selectors no
longer match — check by hand before assuming credentials are wrong).

## Exit codes (`sonris_get.js` and `sonris_session.js --check --probe`)

| Code | Meaning | What to do |
|---|---|---|
| **0** | ok | — |
| **1** | script error: bad args, file I/O, no browser-grade transport, or a refused `--transport curl/node` on a document | read the error message |
| **2** | CAPTCHA-gated — no session, or the current one no longer carries a valid `SONRIS_CAPTCHA2.0` cookie | re-run `sonris_session.js` for a fresh capture |
| **3** | the request was **rejected**, not gated: a Cloudflare challenge page, any other HTTP 400 or above, an HTML body where a document was expected, an empty body, or no response at all (timeout, reset). The run stops at that URL | **not a session problem.** Stop, read what came back, and tell the user before sending anything else |
| **4** | the browser window crashed or was closed mid-run (browser transport only) | see the "quit unexpectedly" item under Troubleshooting before resuming |
| **5** | **IP blocked or rate-limited** (429/502/504/52x or the hard-block page) | stop all SONRIS traffic; see "A 502, 504 or 52x means blocked" |
| **6** | the shared request cap is reached | wait until the printed time, then resume; see "Request cap" |

**Exit 2, 3, 5 and 6 are different failures.** A new CAPTCHA solve fixes only exit 2.

## Troubleshooting

- **`sonris_session.js` exits 1 with "no input received on stdin"** — the default mode
  waits for a pasted "Copy as cURL" blob; either paste one and press Ctrl-D, or use
  `--curl-file`/`--from-clipboard`/`--from-chrome`/`--cookie`/`--headful` instead.
- **`--headful` timed out waiting for the cookie** — re-run with a larger `--timeout`, or
  check the browser window wasn't closed/backgrounded during the wait.
- **`sonris_get.js` exits 2** — no session, or the captured cookie isn't in the profile;
  run `sonris_session.js` again.
- **`sonris_get.js` exits 3** — a challenge page, an HTTP error, the wrong content or no
  response came back. Read the printed reason before sending anything else.
- **"Google Chrome quit unexpectedly" dialogs, or exit 4.** Check the crash reports first,
  without sending any SONRIS traffic:
  `ls -t ~/Library/Logs/DiagnosticReports | rg "Google Chrome"`. A report whose
  `parentProc` is `node` came from this tool, not the user's own Chrome. Things to check:
  - **Pending Chrome update.** If the user's own Chrome has been running since before an
    update, the app on disk is newer than the running one:
    `defaults read "/Applications/Google Chrome.app/Contents/Info" CFBundleShortVersionString`
    compared with `chrome://version`. Ask them to quit and reopen Chrome, then retry.
  - **Reproduce offline.** Serve a local PDF with
    `python3 -I -m http.server --bind 127.0.0.1` and run `sonris_get.js --transport browser
    --out-dir <dir> --url "http://127.0.0.1:8000/x.pdf?dDocname=T1"` against it. A crash
    there is environmental, so stop and tell the user rather than spending SONRIS requests
    on it.
  - Don't silence the dialog (`defaults write com.apple.CrashReporter …`). That's a system
    setting, and it hides the signal.
- **A window that never quits.** Every exit path, including Ctrl-C/SIGTERM and errors,
  closes the window. If one is left behind (for example after `kill -9` of node), quit it
  with Cmd-Q rather than killing it.
- **A downloaded file looks like an HTML error page, not a PDF** — `sonris_get.js` checks
  the body's first bytes for `dDocname=` and `dID=` URLs, whatever the Content-Type, and
  stops with exit 3 without writing the file. If one slipped through anyway, `file <path>`
  will show `HTML document` instead of `PDF document`.
- **Exit 3 on one document after others in the batch succeeded** is usually a document
  stored as HTML, not a block. The run stops at that document. Take its URL out of the
  resume file before resuming the rest. Correspondence filed as EXTERNAL COMMENTS is sometimes an
  Outlook email saved as Word HTML (P20090805 doc 2936668, 2026-11-11). Its Info and View
  icons are the plain-page icon, not the PDF one. `&nativeFile=True` returns the same HTML.
  Don't retry it. Read it in the user's browser instead, once `.session/blocked.json` is
  confirmed absent (Claude in Chrome: an in-page
  `fetch` of the `redirectUrl.jsp` URL, then `DOMParser` and `innerText`). To keep the
  file, have the user save it: a download started by script in their tab waits for them,
  and it doesn't save silently. The saved copy shows email addresses as
  "[email protected]" (the site obfuscates them).
- **Saved file names aren't the `dDocname`.** The server's Content-Disposition name is often
  a different number (`dDocname=1221099` saved as `8022758.pdf`). Map files to documents
  from the run's `[n/N] … dDocname=<id> … -> <file>` lines before renaming. Don't infer the
  mapping from the names.

$ARGUMENTS
