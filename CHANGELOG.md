# Changelog

All notable changes to Mycelium are recorded here. Entries describe what
changed and what it means for operators and contributors, rather than
listing commits. The project is pre-1.0 (version 0.1.0), so there are no
tagged releases yet; sections are grouped by development phase, newest first.

## Unreleased

### Phase 2 — repository hygiene

The package metadata now carries a real contact address. The `authors` entry
in `pyproject.toml` previously held the placeholder `your-email@example.com`
and now uses the maintainer's actual address, so anything built or published
from this repository (sdist/wheel metadata, `PKG-INFO`) identifies the right
author.

The unused `langchain-anthropic` dependency has been removed. Nothing in
`src/`, `tests/`, `examples/`, `admin-ui/src` or `bin/` ever imported it, and
the project's LLM integration is OpenAI-only. Removing it also drops the
`anthropic` SDK from the lockfile, which was only present as its transitive
dependency. **Upgrade note:** after pulling this change, run
`uv sync --locked --all-extras` to bring an existing environment in line;
the two packages will be uninstalled. If you maintain local code that relies
on `langchain-anthropic`, declare it in your own environment rather than
relying on Mycelium to provide it.

CI now installs dependencies with `uv sync --locked --all-extras`. The
`--locked` flag makes the install fail if `uv.lock` is out of date with
`pyproject.toml`, so a dependency change that forgets to regenerate the
lockfile is caught in CI instead of silently resolving to different versions
than the ones developers tested against. **Upgrade note:** when you change
dependencies, run `uv lock` and commit the updated `uv.lock` alongside
`pyproject.toml`.

Contributor and security documentation has been added. `CONTRIBUTING.md`
explains how to set up a development environment, run the same checks CI
runs, and submit a change. The repository now provides a pull request
template and bug-report and feature-request issue templates under `.github/`.
`SECURITY.md` states which versions receive security fixes and asks that
vulnerabilities be reported privately through GitHub's private vulnerability
reporting rather than in public issues. This changelog itself is new.

## Phase 1 — decisions, CI gates and golden tests

*Merged 30–31 December 2026 (pull requests #2, #3 and #4).*

**Cleanup and a documented limitation (PR #2).** The empty `src/persistence`
package has been removed. It contained only a docstring-only `__init__.py`
and nothing imported it, so no behaviour changes; the intended-layout
listing in `.cursorrules` was corrected to match. `docs/architecture.md` now
states plainly that x402 settlement is stub-only: the payment path accepts
only `x402:test:` proofs, and integrating a real facilitator is future work.
Operators should not treat the current metering settlement as capable of
moving real funds.

**CI gates (PR #3).** The CI workflow previously ran only a subset of tests
marked `smoke`. It now runs the full suite, excluding tests marked
`live_gate` (which need live network and credentials), and a failing test
anywhere in that suite fails the job. The job (`lint-and-smoke`) was
subsequently made a required merge check through branch protection — a
repository settings change, not part of the pull request. Coverage is
collected with `pytest-cov` and printed in the job log, but it is
report-only — there is no coverage threshold, so a drop in coverage will not
fail the build. A new `bin/check-line-limit` step fails the build when a
scanned `*.py` file exceeds 1,000 lines (the script walks the repository
outside the excluded `.venv`, `node_modules`, `.git` and `__pycache__`
directories); the largest file at the time,
`src/network/introspection.py`, was 975 lines. **Upgrade note:** contributors
who add code to files close to the limit should split modules rather than
raise the threshold, and can run `python3 bin/check-line-limit` locally
before pushing.

**Golden tests for generated code (PR #4).** Snapshot ("golden") tests now
protect the outputs of the code generators: the specialist template (with
and without examples) and the ontology scaffolding (network manifest,
categories, agent registry, per-agent storage files, generated specialists
and guide). A change to those outputs now shows up as a test failure with a
diff against the checked-in files under `tests/golden/`. Coverage is limited
to the specialist template renders (with and without examples) and one
unseeded ontology scaffold; other generation paths (seeded scaffolding, the
LLM derive path and LLM refinement) are not covered, and a small number of
timestamp fields are masked during comparison. A
`.gitattributes` entry pins the golden files' bytes on checkout so line-ending
conversion cannot cause spurious failures, and the golden helpers were
hardened against comparison edge cases. **Upgrade note:** when you change a
generator on purpose, review the diff and update the golden files in the same
pull request so the change to generated output is visible to reviewers.

## Phase 0 — baseline repairs

*Merged 29 December 2026 (pull request #1).*

This phase restored a trustworthy baseline before any further work. No
production behaviour changed.

The warehouse-manifest tests had fallen behind the baseball example pack,
which had grown since they were written: a `fielding` domain and
`HallOfFame` in the bio tables. The assertions now match the pack's actual
domains (batting, bio, fielding, pitching, team_season) and bio tables
(`People`, `HallOfFame`), so those tests pass on the current pack instead of
failing on expectations from an earlier design.

Three entity tests depended on network-root state leaked by earlier tests.
Two of them failed on a clean checkout with "No network configured"; the
third carried the same defect but had only been passing because an earlier
test leaked state into it, and was caught in review rather than by a failing
run. The affected tests now use hermetic fixtures: each gets its own
temporary network root (`MYCELIUM_NETWORK_ROOT` pointed at a temporary
directory containing the CRM network manifest), and the attribution test also
gets its categories fixture and a registry reset. The changes are test-side
only.

The bare `mypy` invocation now type-checks the `src` tree
(`files = "src"` in `[tool.mypy]`); previously it failed with "Missing target
module". The existing type errors (168 at the time) were deliberately left
untouched as a separate burn-down, and CI does not run mypy.

### Earlier work on `main` (June 2026)

Just before the Phase 0 repairs, the admin UI gained a "Record type"
selector for networks that define several MVR record types (the baseball
example), so operators can bind fields per record type. Record-type labels
are shown in human-readable form, and the admin UI's vitest suite now runs
in CI and in `bin/ci-local` ahead of the build step. Earlier history is not
itemised here; see `git log` for the full record.
