# Python repo tooling: pydantic-ai, FastMCP, Simon Willison

Research date: 2026-08-02  
Sources: first-party GitHub trees only (`pydantic/pydantic-ai`, `jlowin/fastmcp` / PrefectHQ, `simonw/llm`, `simonw/sqlite-utils`, `simonw/datasette`).

Goal: extract practices that fit a small pure-Python library SDK (`pi-agent-sdk`), not copy monorepo scale.

---

## Snapshot comparison

| Concern | pydantic-ai | FastMCP | Simon Willison (`llm` / friends) |
|---|---|---|---|
| Build backend | hatchling | hatchling | setuptools |
| Versioning | git dynamic (`uv-dynamic-versioning`) | git dynamic (`uv-dynamic-versioning`) | static in `pyproject.toml` (or attr for datasette) |
| Dep manager | **uv** + committed `uv.lock` | **uv** + committed `uv.lock` | **uv** locally; `llm` **gitignores** `uv.lock`; CI uses `pip install . --group dev` |
| Dev deps | PEP 735 `[dependency-groups]` | PEP 735 `[dependency-groups]` | PEP 735 `[dependency-groups]` |
| Runtime extras | many optional extras | slim/full split + extras | few optional extras |
| Layout | uv workspace monorepo (`pydantic_ai_slim`, …) | uv workspace monorepo (`fastmcp_slim`, …) | single package (flat, not always `src/`) |
| Task runner | **Makefile** | **justfile** | **Justfile** |
| Lint/format | ruff (format + lint) | ruff | ruff + black (llm still has both) |
| Types | **pyright** primary, mypy secondary | **ty** (Astral) | mypy (+ ty on sqlite-utils) |
| Hooks | pre-commit (heavy; runs make targets) | pre-commit / **prek** | none in-repo |
| Tests | pytest + xdist + coverage (fail-under 100) | pytest + xdist + markers + timeouts | pytest; multi-OS matrix |
| CI | one large `ci.yml`; uv; matrix py×install; lowest-direct; alls-green gate | split workflows; composite actions; locked + lowest-direct; package install smoke | simple matrix OS×Python; lint on one cell; build check |
| Publish | tag → isolated build job → OIDC `pypa/gh-action-pypi-publish` | release chain → `uv publish` with OIDC | GitHub Release → test matrix → OIDC publish (`llm`/`datasette`); older `sqlite-utils` still uses twine + token |
| Docs | mkdocs in-tree | Mintlify external | Sphinx + RTD / stable-docs deploy |

---

## Build & packaging

### Shared modern defaults

1. **Declare everything in `pyproject.toml`** — all three camps have moved off `setup.py` for metadata.
2. **`requires-python = ">=3.10"`** and explicit 3.10–3.14 classifiers where they test those versions.
3. **PEP 639 license strings** (`license = "MIT"` / `"Apache-2.0"`) rather than only classifiers.
4. **PEP 735 dependency groups** for dev/docs/lint instead of (or in addition to) `[project.optional-dependencies] dev`.
5. **Rich `[project.urls]`** — Homepage, Source, Docs, Changelog, Issues, CI.

### Where they diverge

- **hatchling + uv workspaces** (pydantic-ai, FastMCP): multi-package monorepos, dynamic version from git tags, meta-packages that pin workspace members to `{{ version }}`.
- **setuptools + static version** (Simon): smallest possible packaging surface; fine for a single library.

**Fit for this repo:** keep **hatchling + `src/` layout** (already present). Prefer **static version** sourced from `src/pi_agent_sdk/_version.py` until tagging/release automation needs git-dynamic versions. Avoid workspace/slim splits until there is a real second distributable package.

---

## Dependency management

| Practice | Who | Note |
|---|---|---|
| `uv sync` / `uv run` for local + CI | pydantic-ai, FastMCP | Default modern path |
| Commit `uv.lock` | pydantic-ai, FastMCP | Reproducible CI; `UV_FROZEN=1` / `--locked` |
| Do not commit lock | simonw/llm | `.gitignore` includes `uv.lock`; CI resolves fresh with pip |
| `uv sync --resolution lowest-direct` job | pydantic-ai, FastMCP | Catches accidental floor bumps |
| `exclude-newer` supply-chain cooldown | pydantic-ai (7d), FastMCP (1w) | Library monorepos with large graphs |
| Install with `pip install . --group dev` | Simon CI | Uses PEP 735 groups without requiring uv in CI |

**Fit for this repo:** adopt **uv + committed lockfile** (pydantic/FastMCP). Add a **lowest-direct** CI job only once dependency count justifies it (today: nearly zero runtime deps).

---

## Local developer UX

### Task runners

- pydantic-ai Makefile: `install`, `format`, `lint`, `typecheck`, `test`, `testcov`, `docs`, `all`.
- FastMCP justfile: thin wrappers around `uv run` / docs generators.
- Simon Justfile: `test`, `lint`, `fix`, `docs`, `push` (test-then-push).

Common pattern: **one command to format, one to lint, one to test, one “all”**.

### Pre-commit

- pydantic-ai: format/lint/typecheck via `make`; codespell; zizmor (Actions security); no-commit-to-main.
- FastMCP: ruff via official hook; `ty check`; prettier for YAML/JSON; validate-pyproject; codespell.
- Simon: none — relies on CI.

**Fit for this repo:** Justfile + light pre-commit (ruff + basic file hygiene). Skip monorepo-only hooks (cassette checks, agentic workflow guards, loq).

---

## Testing

Shared:

- **pytest** everywhere.
- **Markers** for expensive suites (`integration`, FastMCP’s `client_process` / `conformance`).
- **Build smoke** in CI (`uv build` / `python -m build`) so packaging breaks fail before publish.
- FastMCP additionally: **install wheels into fresh venvs** and import-smoke extras (excellent for optional-feature packages).

Coverage:

- pydantic-ai: branch coverage, combine matrix artifacts, **fail_under = 100** with disciplined excludes.
- FastMCP: pytest-cov available; not the same hard gate.
- Simon: separate coverage workflow on some repos; not a merge blocker everywhere.

**Fit for this repo:** keep unit vs `integration` marker (already present). Run unit by default; integration only when `pi` is available. Add coverage reporting without a 100% fail gate until the suite is stable against real `pi`.

---

## Types & lint

| Tool | pydantic-ai | FastMCP | Simon |
|---|---|---|---|
| ruff lint+format | yes (strict, single quotes) | yes (broad rule set) | yes (llm still also black) |
| Type checker | pyright strict | ty | mypy |
| `py.typed` | yes (typed package) | classifiers include Typed | package-data `py.typed` on sqlite-utils |

**Fit for this repo:** ruff format+lint already intended; use **ty** (same Astral stack as uv/ruff; FastMCP’s choice). Ship **`py.typed`**.

---

## CI/CD

### Triggers & structure

- **PR + push to main** for tests/lint (all three).
- **Concurrency cancel-in-progress on PRs** (pydantic-ai) — good default.
- **Minimal permissions** (`contents: read`; `id-token: write` only on publish).
- **Pin actions by SHA** (pydantic-ai) vs floating tags (Simon/FastMCP often tags). SHA pins are stricter supply-chain hygiene.
- **Required “alls-green” aggregator** (pydantic-ai) so branch protection watches one job.

### Publish

Consensus best practice (llm, datasette, pydantic-ai, FastMCP):

1. Trigger on **GitHub Release** or **version tag**.
2. Re-run tests (or require green CI).
3. Build artifacts in a job **without** publish credentials.
4. Publish with **PyPI trusted publishing (OIDC)** — `pypa/gh-action-pypi-publish` or `uv publish`.
5. Use a GitHub **environment** named `release`.

Avoid long-lived `PYPI_TOKEN` (sqlite-utils still has this; newer Simon repos moved off it).

### Matrix sizing

- Simon: full OS × Python — valuable for CLI tools with platform quirks.
- pydantic-ai: Python × install flavor on Linux (cost control); not full OS matrix.
- FastMCP: Linux+Windows, fewer Python versions on the full grid; 3.13 extra on Linux.

**Fit for this repo:** Linux matrix Python 3.10–3.13 for unit tests; single lint job; optional integration job (`continue-on-error` or manual/workflow_dispatch until `pi` is installed in CI). Publish workflow on release with OIDC.

---

## What we deliberately are not copying (yet)

| Practice | Why not now |
|---|---|
| uv workspace / slim meta-package | Single library; no second artifact |
| git-dynamic versioning | Adds tag discipline before first PyPI release; static is fine |
| 100% coverage gate | Integration against live `pi` still incomplete |
| pyright + mypy dual gate | One checker is enough at this size |
| Agent workflow bots, issue auto-close, docs monorepo deploy | Project scale / org process, not packaging quality |
| Multi-OS matrix | Pure Python + subprocess CLI; Linux CI first, expand if bugs appear |
| `exclude-newer` cooldown | Tiny dependency graph |

---

## Recommended baseline for `pi-agent-sdk`

Applied in-repo alongside this note:

1. **uv** project: `dependency-groups.dev`, lockfile, `.python-version`
2. **hatchling** `src/` layout, version from `_version.py`, `py.typed`
3. **Justfile**: `install`, `test`, `lint`, `typecheck`, `format`, `build`, `all`
4. **Ruff + ty + pytest** config in `pyproject.toml`
5. **GitHub Actions**: `ci.yml` (lint + test matrix), `publish.yml` (OIDC on release)
6. **pre-commit**: ruff + trailing whitespace / end-of-file / no-commit-to-main
7. **.gitignore** for caches, coverage, dist, venvs, IDE junk

Upgrade path later: lowest-direct job, coverage floor, dynamic version on tag, integration job with real `pi` binary, Windows matrix if subprocess quirks show up.
