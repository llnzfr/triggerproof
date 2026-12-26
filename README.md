<p align="center">
  <img src="assets/banner.svg" alt="triggerproof banner" width="100%">
</p>

<h1 align="center">triggerproof</h1>

<p align="center">
  <a href="https://github.com/llnzfr/triggerproof/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/llnzfr/triggerproof/actions/workflows/ci.yml/badge.svg"></a>
  <img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-3776ab?logo=python&logoColor=white">
  <img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-green">
  <img alt="Dependencies: none" src="https://img.shields.io/badge/dependencies-none-brightgreen">
  <a href="https://github.com/llnzfr/triggerproof/stargazers"><img alt="GitHub stars" src="https://img.shields.io/github/stars/llnzfr/triggerproof?style=flat&logo=github"></a>
  <a href="https://7owy.fun"><img alt="Support on 7owy.fun" src="https://img.shields.io/badge/%E2%98%95_support-7owy.fun-ff6f91"></a>
</p>

`triggerproof` is a zero-dependency Python CLI that finds tracked files no
GitHub Actions workflow would run for. It reads the `on:` section of the
workflows, applies GitHub's real `paths` / `paths-ignore` glob rules, and
compares the result with `git ls-files`.

```console
$ triggerproof
uncovered: README.md
uncovered: docs/guide.md
triggerproof: 2 of 4 tracked files are not matched by any push/pull_request path trigger (1 workflow(s) checked)
$ echo $?
1
$ triggerproof --format json
{"root": "/abs/repo", "tracked": 4, "uncovered": ["README.md", "docs/guide.md"], "workflows": [{"path": ".github/workflows/ci.yml", "covers_all": false, "filters": [{"event": "push", "kind": "paths", "patterns": ["src/**", "**.js"]}]}], "matched": {"src/app.py": [".github/workflows/ci.yml"], "web/index.js": [".github/workflows/ci.yml"]}}
```

## Install

```bash
pip install git+https://github.com/llnzfr/triggerproof
# or
pipx install git+https://github.com/llnzfr/triggerproof
```

Python 3.11 or newer, standard library only (no PyYAML). Git must be in `PATH`.

## Usage

```text
usage: triggerproof [--root DIR] [--format text|json|github] [--workflow GLOB]... [--version]
```

- `--root DIR` (default `.`) is resolved to the repository top level with
  `git rev-parse --show-toplevel`.
- `--format text` prints `uncovered: PATH` lines and a summary; `--format json`
  prints one JSON document; `--format github` prints one `::error file=PATH::...`
  annotation per uncovered file (properties escaped the GitHub way).
- `--workflow GLOB` (repeatable) only considers workflow files whose path
  relative to the root, or whose file name, matches GLOB. If nothing matches,
  exit 2.

Exit codes: `0` every tracked file is covered; `1` at least one uncovered file;
`2` usage or configuration error (not a repository, no workflow matches
`--workflow`, YAML shape not understood for the keys used, invalid pattern,
`paths` and `paths-ignore` on the same event).

## Which workflows count

`.github/workflows/*.yml` and `*.yaml` (top-level files only, like GitHub).
Each workflow is reduced to its trigger set for the `push` and `pull_request`
events:

- `on: push`, `on: [push, pull_request]`, `on: true`, a bare `push:` or
  `pull_request:` (no body), or any event without `paths` / `paths-ignore`
  covers **every** file.
- `paths` / `paths-ignore` restrict that event. The workflow triggers when any
  of its events triggers; workflows are OR-combined.
- Workflows with no `push` or `pull_request` event (for example only
  `workflow_dispatch`) are ignored.
- Other keys under an event (`branches`, `tags`, `types`, ...) are orthogonal
  filters and are skipped; they do not remove a trigger.
- `on:` shapes not understood (flow mappings, tabs, `paths` as a scalar or
  mapping, nested lists, duplicate keys) are exit 2, never guessed.
- `paths` and `paths-ignore` on the same event are exit 2, as GitHub rejects
  that workflow.

## Glob rules

GitHub filter patterns are anchored at the repository root and case-sensitive:

| Syntax | Meaning |
| --- | --- |
| `*` | zero or more characters, never `/` |
| `**` | zero or more characters, `/` included; `**/` also matches no directory |
| `?` | zero or one of the preceding character (`ruby?` matches `rub` and `ruby`) |
| `+` | one or more of the preceding character (`ruby+` matches `ruby` and `rubyy`) |
| `[abc]`, `[a-z]`, `[!a-z]` | one character from the class (never `/`) |
| `\x` | the literal character `x` |
| leading `!` | negates the pattern inside a list |

Inside a `paths` list a file is included when the last matching pattern is
positive; inside `paths-ignore` it is ignored when the last matching pattern is
positive, so a later `!pattern` un-ignores it. An invalid pattern (unclosed
class, leading `+`/`?`, trailing `\`, inverted range, ...) is exit 2.

## Files considered

`git ls-files --stage`: tracked files that still exist on disk. Gitlinks
(submodules, mode `160000`) and anything under them are excluded. Untracked
files are ignored.

## JSON output

```json
{
  "root": "/abs/repo",
  "tracked": 4,
  "uncovered": ["README.md"],
  "workflows": [
    {"path": ".github/workflows/ci.yml", "covers_all": false,
     "filters": [{"event": "push", "kind": "paths", "patterns": ["src/**"]}]}
  ],
  "matched": {"src/app.py": [".github/workflows/ci.yml"]}
}
```

`matched` maps every covered file to the workflow files that cover it;
`uncovered` lists the rest, sorted.

## Limitations

- Only path filters are evaluated; branch, tag and activity-type filters are
  skipped (a path match is assumed to be able to trigger).
- Only top-level files of `.github/workflows` are read, as on GitHub.
- The YAML reader understands the `on:` shapes listed above, not the whole of
  YAML.

## Development

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

## License

MIT

## Support this project

If this tool saves you time, you can support its development with crypto:

| Coin | Address |
| --- | --- |
| Bitcoin (BTC) | `bc1qnj5js9852vjmumhcdaha4mnhc7xts35s72cgwj` |
| Ethereum (ETH and EVM chains) | `0x4d294f2d6Aa0561c57BaBF7Bb232F51cC478Ccbe` |
| Solana (SOL) | `2td52UovFixDkG745QpEkVZaACpBnH1EdDWKej9oihLy` |

More about me at [7owy.fun](https://7owy.fun) · GitHub [@llnzfr](https://github.com/llnzfr).
