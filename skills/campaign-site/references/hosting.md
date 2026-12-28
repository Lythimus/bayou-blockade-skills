# Hosting on shared cPanel hosting

The site is static files, so any host that serves a directory works. These notes cover
the common cPanel shared-hosting setup.

## SSH access

- Enable SSH in cPanel (often "SSH Access" or "Terminal"). Many shared hosts run SSH on a
  non-standard port (Namecheap shared hosting uses 21098). Confirm the port in cPanel.
- Add a key pair in cPanel → SSH Access → Manage keys, authorize it, and add an alias to
  `~/.ssh/config`:
  ```
  Host my-site-host
      HostName <server IP or hostname from cPanel>
      Port <port>
      User <cPanel username>
      IdentityFile ~/.ssh/<key>
  ```
- Settings, stored with `bayou_creds.py set <NAME>` (OS keyring, or `~/.claude/bayou-credentials.md`
  where there is none; never committed):
  ```
  CAMPAIGN_SITE_ROOT: /absolute/path/to/site
  CAMPAIGN_SITE_SSH_HOST: my-site-host
  CAMPAIGN_SITE_REMOTE_ROOT: public_html
  ```
  An addon domain's web root is usually `public_html/<domain>` or `<domain>/`; check
  cPanel → Domains.
- Check with `ssh my-site-host 'ls ~/public_html'`. On a VPN that blocks outbound SSH
  ports, the connection times out at "banner exchange".

## Deploy

- `./deploy.sh` → `rsync -n` dry run of `dist/` only. `./deploy.sh --go` uploads.
- No `--delete`: old files on the host stay until removed by hand, so links in old posts
  keep working or redirect.
- FTP-only host: `lftp -e "mirror -R --dry-run dist/ public_html/; quit" -u user ftp.host`
  then without `--dry-run`. Keep the FTP password in the OS keyring or the credentials file.
- First time: `./deploy.sh --backup` copies the live web root to `../site-backups/`.

## Redirects and server config

- `site.json` `redirects` → anchored `RedirectMatch 301 ^/old(\.html)?$ /new/` lines in
  `dist/.htaccess` (Apache, which cPanel hosts run), so both `/old` and `/old.html` move. Use
  them when a page moves. Check both forms with `curl -sI`.
- The generated file always sets `Options -Indexes`. A host that forbids it in `.htaccess`
  answers 500 for every page, so make the homepage the first `curl -sI` after a deploy.
- `Options -Indexes` is always written, so folders without an index aren't listed.
- The generated `.htaccess` replaces the one on the host. Before the first deploy, read
  the live `.htaccess` (`ssh <alias> cat <web root>/.htaccess`) and move every rule it
  holds (extension stripping, existing redirects) into `src/htaccess.extra`.
- The live web root may hold pages that aren't in any local folder. Compare the backup
  with local files before porting, and port from the live copy when it's newer.
- Extra Apache directives (caching, HTTPS redirect) go in `src/htaccess.extra`; the
  build appends it. A common HTTPS redirect:
  ```
  RewriteEngine On
  RewriteCond %{HTTPS} !=on
  RewriteRule ^ https://%{HTTP_HOST}%{REQUEST_URI} [L,R=301]
  ```
- AutoSSL in cPanel issues the certificate. `base_url` must be `https://` for link
  previews to work.

## Link previews

Facebook and Nextdoor cache previews. After changing a page's image or description,
re-scrape it in Facebook's Sharing Debugger. Nextdoor has no public debugger; a new URL
(`?v=2`) forces a fresh preview.
