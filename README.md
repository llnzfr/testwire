<p align="center">
  <img src="assets/banner.svg" alt="testwire banner" width="100%">
</p>

<h1 align="center">testwire</h1>

<p align="center">
  <a href="https://github.com/llnzfr/testwire/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/llnzfr/testwire/actions/workflows/ci.yml/badge.svg"></a>
  <img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-3776ab?logo=python&logoColor=white">
  <img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-green">
  <img alt="Dependencies: none" src="https://img.shields.io/badge/dependencies-none-brightgreen">
  <a href="https://github.com/llnzfr/testwire/stargazers"><img alt="GitHub stars" src="https://img.shields.io/github/stars/llnzfr/testwire?style=flat&logo=github"></a>
  <a href="https://7owy.fun"><img alt="Support on 7owy.fun" src="https://img.shields.io/badge/%E2%98%95_support-7owy.fun-ff6f91"></a>
</p>

Find the pytest test files your GitHub workflows never run.

Test suites grow sideways. Someone adds `tests/integration/test_checkout.py`
or `tests/manual/test_import.py`, and CI still runs only `pytest tests/unit`.
The new tests pass on the author's machine, never run in CI, and rot quietly.
`testwire` compares the two sides: every test file pytest would collect under
the project, and the test paths the pytest commands in `.github/workflows`
actually select. What is left over is an orphan.

## Install

No dependencies; Python 3.11 or newer.

```sh
pipx install git+https://github.com/llnzfr/testwire
# or
pip install git+https://github.com/llnzfr/testwire
```

Run it from a checkout without installing:

```sh
PYTHONPATH=src python -m testwire path/to/project
```

## Quick start

```sh
cd your-project
testwire
```

The example in [`example/`](example) produces:

```text
testwire: 3 test files, 1 workflow, 1 pytest run

Orphan test files (1): no workflow runs them
  tests/integration/test_checkout.py

Ignored by patterns (1):
  tests/manual/test_import.py

1 orphan test file
```

It exits with code 1 when there are orphan test files, so it works as a CI gate
out of the box. Fix it by adding the missing path to a real workflow step, or
leave a file out on purpose with `--ignore` or `[tool.testwire] ignore` in
`pyproject.toml`.

## What counts as a test file

Files are matched by name against pytest's `python_files` from the config file
pytest itself would pick, or `test_*.py` and `*_test.py` when it is not set.
The config lookup follows pytest's order:

1. `pytest.toml`, `.pytest.toml` (read by name, even when empty; pytest 9+)
2. `pytest.ini`, `.pytest.ini` (read by name, even when empty)
3. `pyproject.toml`, when it has `[tool.pytest]` or `[tool.pytest.ini_options]`
4. `tox.ini`, when it has `[pytest]`
5. `setup.cfg`, when it has `[tool:pytest]`

A `pyproject.toml` with no pytest table is still pytest's config file when
nothing else matched, but it sets no options.

Directories skipped: hidden directories, virtualenvs, `node_modules`,
`build`, `dist`, `__pycache__`, `htmlcov` and the common tool caches.

Leave files out of the report with `--ignore GLOB` (repeatable) or
`[tool.testwire] ignore = ["tests/manual/*"]` in `pyproject.toml`. A pattern
with a slash matches the repo-relative path; one without a slash matches the
file name.

## What counts as run

Workflow files are `.github/workflows/*.yml` and `.github/workflows/*.yaml`,
plus composite actions in `.github/actions/**/action.yml` or `action.yaml`.
Every `run:` step is read, inline (`run: pytest -q`), literal (`|`) or folded
(`>`); each command in a step is split on `&&`, `||` and `;` outside quotes.

A command is a pytest run when it is one of:

| Form | Examples |
| --- | --- |
| `pytest` / `py.test` directly | `pytest -q tests/unit`, `py.test tests` |
| Through Python | `python -m pytest tests`, `python3.12 -m pytest`, `python -u -m pytest` |
| Through coverage | `coverage run -m pytest tests`, `python -m coverage run -m pytest` |
| Through a runner | `uv run pytest ...`, `poetry run pytest ...`, `pdm run ...`, `hatch run ...`, `pipx run ...`, `rye run ...`, `pipenv run ...`, and the same `python -m pytest` inside them |
| With environment prefixes | `CI=1 pytest tests`, `env CI=1 pytest tests` |

Not counted: installing pytest (`pip install pytest`), `echo pytest`, or
commands that only print information (`pytest --version`, `--help`,
`--collect-only`).

For each run, the selected paths are:

- **Positional arguments**, when given: files, directories, glob patterns
  (shell-expanded or quoted) and `path::node_id` forms. They are resolved
  against the step's `working-directory` when it sets one, otherwise against
  the repository root. Positional arguments override `testpaths`, as in pytest.
- **`testpaths`** from the pytest config, when there are no positionals and
  `testpaths` is set.
- **Everything** below the step's `working-directory` (or the repository root)
  otherwise, since that is what a bare `pytest` collects.

A file is covered when a run selects that file, its directory, or a glob that
matches it.

### Unresolved commands

Some commands cannot be resolved from the YAML alone: paths built from
`${{ matrix.* }}` or `$VAR`, a glob pytest receives unexpanded, or a literal
path that does not exist in the repository. A command that cannot be resolved
might run any test file, so testwire reports it and lists **no** orphans in
that run instead of guessing:

```text
testwire: 1 test file, 1 workflow, 1 pytest run

Unresolved pytest commands (1): their coverage is unknown,
so no orphan files are reported (a command that cannot be resolved may run any file):
  .github/workflows/ci.yml:10  pytest tests/${{ matrix.suite }}
    reason: path uses a shell variable: tests/${{ matrix.suite }}
```

Making the path literal in the workflow (or listing the suites explicitly)
makes the check complete.

## Commands

### `testwire [PATH]`

`PATH` defaults to `.`.

| Option | Meaning |
| --- | --- |
| `--format text\|json\|github` | Output format. Default `text`. `github` prints workflow annotations and a summary line. |
| `--ignore GLOB` | Leave matching test files out of the report; repeatable. |
| `--fail-on orphans\|none` | When to exit 1. Default `orphans` (unresolved commands never fail). |
| `--version` | Print the version and exit. |

Exit codes: `0` clean, no workflows, or orphans below the threshold; `1`
orphan test files found; `2` bad arguments (path is not a directory).

## Use in CI and pre-commit

```yaml
- name: Check that every test file is wired into CI
  run: pipx run git+https://github.com/llnzfr/testwire testwire --format github
```

The `github` format adds a warning annotation on each orphan file, so it shows
up on the pull request's Files changed tab.

With [pre-commit](https://pre-commit.com):

```yaml
repos:
  - repo: https://github.com/llnzfr/testwire
    rev: v0.1.0
    hooks:
      - id: testwire
```

## Limits worth knowing

- **GitHub Actions only.** Workflows on other CI systems (GitLab, CircleCI,
  Jenkins) are not read, and a repository with no `.github/workflows` is
  reported as "nothing checked" rather than every file as an orphan.
- **pytest only.** `unittest` suites, `nox`/`tox` environments and test files
  run through a custom script are not recognized as pytest commands.
- **Static reading, not execution.** Shell conditionals, loops, variables
  exported earlier in the job and matrix values are not evaluated. Every
  workflow file counts as a way to run tests, including `schedule` and
  `workflow_dispatch` ones.
- `--ignore`, `--deselect` and `--ignore-glob` flags inside a pytest command
  are not subtracted from its coverage: the run still selects the whole path.
- A file counts as covered when any single run selects it. testwire does not
  check whether that run has the right markers, dependencies or Python version.

## License

MIT. See [LICENSE](LICENSE).

## Support this project

If this tool saves you time, you can support its development with crypto:

| Coin | Address |
| --- | --- |
| Bitcoin (BTC) | `bc1qnj5js9852vjmumhcdaha4mnhc7xts35s72cgwj` |
| Ethereum (ETH and EVM chains) | `0x4d294f2d6Aa0561c57BaBF7Bb232F51cC478Ccbe` |
| Solana (SOL) | `2td52UovFixDkG745QpEkVZaACpBnH1EdDWKej9oihLy` |

More about me at [7owy.fun](https://7owy.fun) · GitHub [@llnzfr](https://github.com/llnzfr).
