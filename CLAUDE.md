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
