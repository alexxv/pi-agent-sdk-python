# Contributing

## Setup

Requires [uv](https://docs.astral.sh/uv/) and optionally [just](https://github.com/casey/just).

```bash
uv sync
uv run pre-commit install --install-hooks
# or: just install
```

## Day-to-day

| Command | What it does |
|---|---|
| `just test` | Unit tests (`integration` marker excluded) |
| `just test-integration` | Live tests against a real `pi` binary |
| `just lint` | Ruff format check + lint |
| `just format` | Autofix format + lint |
| `just typecheck` | ty on `src` + `examples` |
| `just testcov` | Unit tests + coverage HTML in `htmlcov/` |
| `just build` | sdist + wheel via `uv build` |
| `just all` | format → lint → typecheck → test |

Without `just`, the same commands are plain `uv run …` (see `Justfile`).

## Pull requests

- Prefer a focused PR with tests for the changed behavior.
- Unit tests must pass without a `pi` install.
- Mark anything that needs the real CLI with `@pytest.mark.integration`.
- Do not commit directly to `main` (pre-commit blocks it).

## Release (maintainers)

1. Bump `__version__` in `src/pi_agent_sdk/_version.py`.
2. Tag / create a GitHub Release for that version.
3. The `publish.yml` workflow rebuilds, re-tests, and uploads to PyPI via OIDC trusted publishing (GitHub environment `release`).

Background on why this layout looks the way it does: [`docs/research/python-repo-tooling.md`](docs/research/python-repo-tooling.md).
