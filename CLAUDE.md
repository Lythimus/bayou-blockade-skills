# Working on the bayou plugin

## Version

Every commit that changes what the plugin ships (skills, references, scripts, agents, the manifest)
bumps the minor version in `.claude-plugin/plugin.json` and resets the patch to 0 (1.40.0 →
1.41.0). Claude Code runs an installed plugin from a copy under
`~/.claude/plugins/cache/<marketplace>/<plugin>/<version>/` and can skip an update when the
version is unchanged, so without a bump users keep running the old copy.

- Bump once per commit. If the working-tree version is already ahead of
  `git show HEAD:.claude-plugin/plugin.json`, it has been bumped for this commit; leave it.
- The version lives only in `plugin.json`, which overrides any `version` in a marketplace entry.

## Freshness metadata

Every `skills/*/SKILL.md` and `references/*.md` has `freshness-*` keys under `metadata:` in its
frontmatter. The schema and the cadence rule are in README.md, under Conventions → Freshness.

- A new skill or shared reference ships with a valid freshness block.
  `python3 -B -m unittest discover -s skills/freshness-audit/tests` fails without one.
- When you change a skill's endpoints, sources or the editions it uses, update its `freshness-watch`
  and `freshness-sources` to match. Date inline claims you checked ("verified YYYY-MM-DD").
- Set `freshness-verified` only after re-checking the skill against its live sources in this
  session. A blocked or partial check doesn't count. Never copy in an edit or commit date.
- A skill is `evergreen` only if its correctness depends on no external endpoint, statute, dataset
  or portal.
- Before committing, run `python3 -I skills/freshness-audit/freshness.py --lint`.
  `/bayou:freshness-audit` lists what is due and walks through the re-check.

## claude.ai package

`surfaces.csv` has one row per skill. README, "Packaging for claude.ai (chat and Duet)", explains the columns.

- A new skill needs a row: run `python3 scripts/claude-ai/classify.py --update`, then fill in `tier`,
  `action` and, if the description is over 1,024 characters, `short_description`.
- Before committing, run `python3 scripts/claude-ai/classify.py --lint`.
- Set `tested` only after running the same case in Claude Code and on claude.ai and comparing the results.

## Credentials

Every key, password and per-machine setting is looked up through `scripts/bayou_creds.py`:
environment, then the OS keyring, then `~/.claude/bayou-credentials.md`. bayou-lab and scp-civics
carry identical copies; change it here, copy it to both, and `scripts/tests/test_bayou_creds.py`
checks that they match.

- A new name gets an entry in `bayou-credentials.example.md` (`NAME: <placeholder>`) in a section
  that says which skill uses it and where to register. bayou-lab's names go here too.
- Python reads a name with `bayou_creds.get("NAME")`, imported the way `aqs.py` does it: append
  the plugin's `scripts/` to `sys.path` and import inside `try/except ImportError`, because a
  claude.ai package carries only the skill folder. Never parse the credentials file.
- A SKILL.md fetches a key inside the command that uses it,
  `$(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/bayou_creds.py" get NAME)`, and keeps a keyless fallback
  (`${KEY:-DEMO_KEY}`) where the API has one. Never tell Claude to `Read` the credentials file:
  that puts every stored key into the conversation. To save a key the user gives:
  `printf '%s\n' '<key>' | python3 "${CLAUDE_PLUGIN_ROOT}/scripts/bayou_creds.py" set NAME`.
- Settings that aren't secrets (hosts, paths, URLs, account emails) are stored and looked up the
  same way as keys. A shell script reads them with
  `eval "$(python3 .../scripts/bayou_creds.py env NAME ...)"`, never from the file, which may not
  exist.
