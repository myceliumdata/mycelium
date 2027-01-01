# Contributing to Mycelium

Thanks for helping out. This guide covers setting up a development
environment, running the same checks CI runs, and submitting a change.

If you are using an AI coding agent in this repository, or following the
slice/review workflow under `prompts/cursor/`, read [`AGENTS.md`](AGENTS.md)
first: it defines the agent and workflow conventions (who edits what, review
and commit policy) that apply on top of this guide.

## Development setup

Requirements: Python 3.12+, [uv](https://docs.astral.sh/uv/), and Node.js 22
(for the admin UI).

```bash
# Python environment, exactly as pinned in uv.lock (includes dev extras)
uv sync --locked --all-extras

# Admin UI dependencies
(cd admin-ui && npm ci)
```

`--locked` fails if `uv.lock` is out of date with `pyproject.toml`. If you
change dependencies, run `uv lock` and commit the updated `uv.lock` with your
change.

## Running the checks

CI runs the following; run them locally before opening a pull request.

```bash
# Full Python test suite (live-gate tests need live services and are excluded)
uv run pytest -m "not live_gate"

# Lint
uv run ruff check src tests bin/

# No Python file may exceed 1,000 lines
python3 bin/check-line-limit

# Admin UI unit tests (vitest)
(cd admin-ui && npm test)
```

CI additionally builds the admin UI (`(cd admin-ui && npm run build)`) and
reports test coverage, which is informational only. `bin/ci-local` runs the
local equivalent of the CI pipeline.

Some tests are golden (snapshot) tests under `tests/golden/`. If you change
code generation on purpose, review the diff and update the golden files in the
same pull request.

## Submitting a change

1. Create a branch off `main` (`git switch -c my-change main`).
2. Make your change, keeping it focused. Add or update tests with it.
3. Run the checks above.
4. Push the branch and open a pull request against `main`, filling in the
   pull request template (summary, what changed, how it was verified, and
   anything deliberately left out).
5. Make sure CI is green. The `lint-and-smoke` check is required by branch
   protection, so a pull request cannot normally be merged until it passes
   (repository administrators can bypass branch protection when they choose
   to).

Please report bugs and propose features using the issue templates. For
security vulnerabilities, do not open a public issue; follow
[`SECURITY.md`](SECURITY.md).
