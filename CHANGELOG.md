# Changelog

## 0.1.0 - 2026-12-24

First release.

- `triggerproof [--root DIR] [--format text|json|github] [--workflow GLOB]...`
  finds tracked files that no GitHub Actions workflow trigger covers.
- Reads `.github/workflows/*.yml` / `*.yaml` with a small `on:` reader:
  scalar and flow-list `on:`, block mappings, bare events (no filter: covers
  everything), `paths` and `paths-ignore` as block or flow lists, quotes,
  comments, orthogonal event keys skipped.
- GitHub filter patterns: `*`, `**` (also `**/`), `?`, `+`, `[...]` classes,
  escapes, leading `!` negation with last-match-wins ordering; invalid patterns
  are exit 2.
- `paths` and `paths-ignore` on the same event, unsupported YAML for the keys
  used, tabs, duplicate keys: exit 2.
- Files from `git ls-files --stage` that exist on disk; gitlinks and deleted
  files excluded. Exit codes 0 covered, 1 uncovered, 2 error.
- Text, JSON and GitHub annotation outputs. Zero dependencies, Python 3.11+;
  CI on Python 3.11 to 3.14.
