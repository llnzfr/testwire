# Changelog

## 0.1.0 - 2026-12-23

First release.

- `testwire [PATH]` compares the pytest test files in a repository with the
  test paths selected by the pytest commands in GitHub workflows and composite
  actions, and reports the orphan files.
- Reads `.github/workflows/*.yml|*.yaml` and `.github/actions/**/action.yml|yaml`
  without a YAML dependency: inline, literal (`|`) and folded (`>`) `run`
  scripts, `&&`/`||`/`;` chains, quotes and comments, `working-directory`.
- Recognizes `pytest`, `py.test`, `python -m pytest`, `coverage run -m pytest`,
  `uv`/`poetry`/`pdm`/`hatch`/`pipx`/`rye`/`pipenv` wrappers and environment
  prefixes; skips `--version`, `--help` and `--collect-only`.
- Positional paths (files, directories, globs, `path::node_id`), `testpaths`
  from pytest's config, or the whole working directory, following pytest's
  config precedence (`pytest.toml`/`.pytest.toml`, `pytest.ini`/`.pytest.ini`,
  `pyproject.toml`, `tox.ini`, `setup.cfg`) including pytest 9's native
  `[tool.pytest]`.
- Commands that cannot be resolved (`${{ matrix.* }}`, `$VAR`, missing paths,
  missing `testpaths` entries) are listed and no orphans are reported for that
  run instead of guessing.
- Allowlist with `--ignore GLOB` and `[tool.testwire] ignore` in
  `pyproject.toml`.
- Output formats: `text`, `json` and `github` (workflow annotations).
- `--fail-on orphans|none`; exit codes 0 clean, 1 orphans, 2 bad arguments.
- Zero dependencies, Python 3.11+; 52 tests on Python 3.11 to 3.14.
