# pi-agent-sdk developer tasks (requires: uv, just)
# https://github.com/casey/just

set dotenv-load := false

default: lint typecheck test

# Create/sync the local venv and install pre-commit hooks
install:
    uv sync
    uv run pre-commit install --install-hooks

# Run unit tests (integration marker excluded by default in pyproject)
test *options:
    uv run pytest {{options}}

# Run unit tests with coverage report
testcov *options:
    uv run pytest --cov=pi_agent_sdk --cov-report=term-missing --cov-report=html:htmlcov {{options}}

# Run integration tests against a real `pi` binary
test-integration *options:
    uv run pytest -m integration tests/integration {{options}}

# Ruff format + lint (check only)
lint:
    uv run ruff format --check .
    uv run ruff check .

# Apply ruff format + autofix
format:
    uv run ruff format .
    uv run ruff check --fix .

# ty type checker (Astral) on src/tests/examples
typecheck:
    uv run ty check

# Build sdist + wheel into dist/
build:
    uv build
    @ls -lh dist/

# Format, lint, typecheck, test
all: format lint typecheck test

# Run the full pre-commit suite on every file
hooks:
    uv run pre-commit run --all-files
