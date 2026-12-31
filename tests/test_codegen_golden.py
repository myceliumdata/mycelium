"""Golden tests for codegen outputs (specialist template + ontology scaffolding).

Two surfaces are snapshotted byte-for-byte against files under ``tests/golden/``:

* ``AgentFactory.render_specialist_py`` over ``specialist_agent.py.j2`` (two specs:
  examples branch ON and OFF).
* ``create_network(..., ontology_fn=...)`` with a fixed hand-written skeleton (no LLM,
  no seed): every generated file is snapshotted by relative path plus a ``_tree.txt``
  listing.

Out of scope: the LLM derive path, seeded scaffolding, ``_build_mcp_snippet`` (embeds
absolute paths) and ``llm_refine``.

Golden files carry a ``.golden`` suffix so rendered modules stay out of ruff and the
line-limit gate. Comparison and regeneration are done on raw bytes: a CRLF-only or
CR-only change to rendered output fails the comparison.

Regenerating
------------
After an intentional template / scaffolding change, rewrite the goldens with::

    UPDATE_GOLDEN=1 uv run pytest tests/test_codegen_golden.py -q

Update mode writes the exact rendered bytes (and deletes stale goldens in the expected
golden directories) and then deliberately FAILS every test, so a run with
``UPDATE_GOLDEN`` set can never pass without comparison. Re-run without the variable and
review ``git diff tests/golden`` before committing.

Only the wall-clock fields ``last_updated`` (``agent_registry.json`` and
``agents/*/storage.json``) and the top-level ``created_at`` (``network.json``) are
masked; the fixture's pinned ``2026-01-02T03:04:05`` timestamps appear verbatim.
"""

from __future__ import annotations

import difflib
import json
import os
import re
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import agents.registry as agent_registry_module
from agents.classification.models import Category, CategoryTreeData
from agents.factory.agent_factory import AgentFactory
from agents.registry import RegisteredAgent
from network.create import create_network
from network.ontology import SkeletonOntologyResult

GOLDEN_ROOT = Path(__file__).resolve().parent / "golden"
SPECIALIST_GOLDEN_DIR = GOLDEN_ROOT / "specialist"
SCAFFOLD_GOLDEN_DIR = GOLDEN_ROOT / "scaffold"
GOLDEN_SUFFIX = ".golden"
TREE_NAME = "_tree.txt"

PINNED_CREATED_AT = "2026-01-02T03:04:05+00:00"
PINNED_DT = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
MASK = "<MASKED:wall-clock>"

_SPECIALIST_SPECS: dict[str, dict[str, Any]] = {
    "contact_with_examples": {
        "category": "contact",
        "agent_name": "contact_specialist",
        "description": "Contact details such as email addresses and phone numbers.",
        "examples": ["email", "phone", "mailing_address"],
    },
    "crop_yield_no_examples": {
        "category": "crop_yield",
        "agent_name": "crop_yield_specialist",
        "description": "Seasonal crop yield measurements.",
        "examples": [],
    },
}

# Normalisation may touch ONLY these fields, targeted by file:
#   network.json -> created_at; agent_registry.json, agents/*/storage.json -> last_updated.
_MASK_NETWORK_JSON = "network.json"
_MASK_REGISTRY_JSON = "agent_registry.json"
_STORAGE_JSON_RE = re.compile(r"^agents/[^/]+/storage\.json$")


def _update_mode() -> bool:
    return os.environ.get("UPDATE_GOLDEN", "") not in ("", "0")


# --------------------------------------------------------------------------- #
# Byte-exact golden helpers
# --------------------------------------------------------------------------- #


def _golden_path(golden_dir: Path, name: str) -> Path:
    return golden_dir / f"{name}{GOLDEN_SUFFIX}"


def _expected_golden_files(golden_dir: Path, names: list[str]) -> set[Path]:
    """The exact golden file set a test expects under ``golden_dir``."""
    return {_golden_path(golden_dir, n) for n in names}


def _stale_goldens(golden_dir: Path, expected: set[Path]) -> list[Path]:
    """Files under ``golden_dir`` outside the expected set.

    Single source of truth: compare mode asserts this is empty; update mode deletes
    exactly this set.
    """
    if not golden_dir.is_dir():
        return []
    return sorted(p for p in golden_dir.rglob("*") if p.is_file() and p not in expected)


def _prune_empty_dirs(golden_dir: Path) -> None:
    if not golden_dir.is_dir():
        return
    for d in sorted((p for p in golden_dir.rglob("*") if p.is_dir()), reverse=True):
        if not any(d.iterdir()):
            d.rmdir()


def _visible(data: bytes) -> list[str]:
    return [
        line.replace("\r", "\\r").replace("\n", "\\n\n")
        for line in data.decode("utf-8", errors="replace").splitlines(keepends=True)
    ]


def _byte_mismatch_message(label: str, expected: bytes, actual: bytes) -> str:
    first = next(
        (i for i, (a, b) in enumerate(zip(expected, actual)) if a != b),
        min(len(expected), len(actual)),
    )
    diff = "".join(
        difflib.unified_diff(
            _visible(expected),
            _visible(actual),
            fromfile=f"golden/{label}",
            tofile=f"rendered/{label}",
            n=2,
        ),
    )
    return (
        f"{label}: rendered bytes differ from golden "
        f"(golden {len(expected)} B, rendered {len(actual)} B, first diff at byte {first}). "
        "If intentional, regenerate with UPDATE_GOLDEN=1.\n" + diff[:4000]
    )


def _check_goldens(
    golden_dir: Path,
    rendered: dict[str, bytes],
    *,
    expected_names: list[str],
) -> None:
    """Compare (or, in update mode, rewrite) goldens; update mode always fails.

    ``rendered`` maps golden name (without suffix) -> exact bytes to snapshot. Only
    names present in ``rendered`` are compared/written by this call; staleness is
    judged against ``expected_names`` (the full expected set for ``golden_dir``).
    """
    expected = _expected_golden_files(golden_dir, expected_names)
    stale = _stale_goldens(golden_dir, expected)

    if _update_mode():
        for path in stale:
            path.unlink()
        for name, data in rendered.items():
            path = _golden_path(golden_dir, name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        _prune_empty_dirs(golden_dir)
        pytest.fail(
            f"UPDATE_GOLDEN set: regenerated {len(rendered)} golden file(s) under "
            f"{golden_dir.relative_to(GOLDEN_ROOT.parent)} and removed {len(stale)} stale "
            "file(s). Failing on purpose — re-run without UPDATE_GOLDEN to verify.",
            pytrace=False,
        )

    problems: list[str] = []
    for name, data in rendered.items():
        path = _golden_path(golden_dir, name)
        if not path.is_file():
            problems.append(f"{name}: missing golden {path.name} (run with UPDATE_GOLDEN=1)")
            continue
        golden = path.read_bytes()
        if golden != data:
            problems.append(_byte_mismatch_message(name, golden, data))
    if stale:
        problems.append(
            "stale golden file(s) with no matching output: "
            + ", ".join(str(p.relative_to(golden_dir)) for p in stale),
        )
    if problems:
        pytest.fail("\n\n".join(problems), pytrace=False)


# --------------------------------------------------------------------------- #
# Specialist template
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("case", sorted(_SPECIALIST_SPECS))
def test_specialist_template_golden(case: str, tmp_path: Path) -> None:
    spec = _SPECIALIST_SPECS[case]
    # Stub registry: the real rendering path (render_specialist_py) never registers, and
    # a stub keeps this test off the process-wide registry singleton.
    factory = AgentFactory(registry=SimpleNamespace(), specialists_dir=tmp_path / "specialists")
    py_path = factory.render_specialist_py(
        category=spec["category"],
        agent_name=spec["agent_name"],
        description=spec["description"],
        examples=spec["examples"],
        created_at=PINNED_CREATED_AT,
    )
    rendered = py_path.read_bytes()
    assert str(tmp_path).encode() not in rendered
    _check_goldens(
        SPECIALIST_GOLDEN_DIR,
        {f"{case}.py": rendered},
        expected_names=[f"{c}.py" for c in sorted(_SPECIALIST_SPECS)],
    )


# --------------------------------------------------------------------------- #
# Ontology scaffolding
# --------------------------------------------------------------------------- #


def _fixed_ontology() -> SkeletonOntologyResult:
    categories = {
        "telemetry": Category(
            description="Sensor readings",
            assigned_agent="telemetry_specialist",
            examples=["signal_strength", "battery_level"],
        ),
        "maintenance": Category(
            description="Service history",
            assigned_agent="maintenance_specialist",
            examples=["last_service"],
        ),
        "location": Category(
            description="Where the device is installed",
            assigned_agent="location_specialist",
            examples=[],
        ),
    }
    agents = [
        RegisteredAgent(
            name=f"{key}_specialist",
            category=key,
            description=cat.description,
            module_path=f"agents.specialists.{key}_specialist",
            entrypoint=f"{key}_specialist",
            storage_path=f"agents/{key}/storage.json",
            strategy_path=f"agents/{key}/storage_strategy.json",
            is_generated=True,
            created_at=PINNED_CREATED_AT,
        )
        for key, cat in categories.items()
    ]
    return SkeletonOntologyResult(
        categories=CategoryTreeData(
            version="1.0",
            last_updated=PINNED_DT,
            model_used="golden-fixture",
            categories=categories,
            attribute_map={
                "signal_strength": "telemetry",
                "battery_level": "telemetry",
                "last_service": "maintenance",
            },
        ),
        agents=agents,
        model_used="golden-fixture",
    )


@pytest.fixture
def _isolated_scaffold_state(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> Iterator[None]:
    """Isolate everything ``create_network`` can leak into the process.

    * ``MYCELIUM_NETWORKS_CONFIG`` points at a temp file (monkeypatch auto-restores).
    * ``apply_network_paths`` writes ``MYCELIUM_*`` env vars straight into ``os.environ``;
      those are snapshotted and restored.
    * The cold-cache path can leave ``agents.registry._agent_registry`` bound to this
      test's temp network; the singleton is snapshotted and restored (try/finally), so
      nothing leaks to other tests regardless of execution order.
    """
    monkeypatch.setenv("MYCELIUM_NETWORKS_CONFIG", str(tmp_path / "networks.json"))
    monkeypatch.setenv("MYCELIUM_USE_SYNC_CHECKPOINTER", "1")
    env_before = {k: v for k, v in os.environ.items() if k.startswith("MYCELIUM_")}
    registry_before = agent_registry_module._agent_registry
    try:
        yield
    finally:
        agent_registry_module._agent_registry = registry_before
        for key in [k for k in os.environ if k.startswith("MYCELIUM_")]:
            if key not in env_before:
                del os.environ[key]
        for key, value in env_before.items():
            os.environ[key] = value


def _mask_top_level_field(
    rel: str,
    data: bytes,
    field: str,
    *,
    must_exist: bool = True,
) -> bytes:
    """Replace ONLY the top-level JSON field ``field`` in this one file.

    The field is located by parsing (top-level key, string value); the replacement is a
    single exact-value substitution on the line ``  "<field>": "<value>"`` (two-space
    indent == top level), so every other byte — including pinned nested timestamps — is
    untouched.
    """
    doc = json.loads(data.decode("utf-8"))
    if field not in doc:
        if must_exist:
            raise AssertionError(f"{rel}: expected top-level field {field!r}")
        return data
    value = doc[field]
    assert isinstance(value, str), f"{rel}: {field!r} must be a string, got {type(value)}"
    try:
        datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
    except ValueError as exc:
        raise AssertionError(
            f"{rel}: {field!r} is not an ISO-8601 timestamp ({value!r}); refusing to mask",
        ) from exc
    old = f'\n  "{field}": {json.dumps(value)}'.encode()
    new = f'\n  "{field}": {json.dumps(MASK)}'.encode()
    assert data.count(old) == 1, f"{rel}: expected exactly one top-level {field!r} line"
    return data.replace(old, new, 1)


def _normalise(rel: str, data: bytes) -> bytes:
    """Mask wall-clock fields only, targeted by file and field."""
    if rel == _MASK_NETWORK_JSON:
        return _mask_top_level_field(rel, data, "created_at")
    if rel == _MASK_REGISTRY_JSON or _STORAGE_JSON_RE.match(rel):
        return _mask_top_level_field(rel, data, "last_updated")
    return data


def _snapshot_tree(root: Path) -> dict[str, bytes]:
    snap: dict[str, bytes] = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            rel = path.relative_to(root).as_posix()
            snap[rel] = _normalise(rel, path.read_bytes())
    return snap


def test_ontology_scaffold_golden(
    tmp_path: Path,
    _isolated_scaffold_state: None,
) -> None:
    root = tmp_path / "golden_net"
    create_network(
        "golden_net",
        root,
        "Track widget telemetry",
        display_name="Golden Net",
        print_mcp_snippet=False,
        ontology_fn=lambda _prompt: _fixed_ontology(),
    )

    snapshot = _snapshot_tree(root)
    assert snapshot, "create_network produced no files"
    for rel, data in snapshot.items():
        assert str(tmp_path).encode() not in data, f"{rel}: contains machine-specific path"

    assert TREE_NAME not in snapshot, (
        f"scaffolder emitted a real {TREE_NAME!r}; it would collide with the synthetic listing"
    )
    tree = ("\n".join(sorted(snapshot)) + "\n").encode()
    rendered = dict(snapshot)
    rendered[TREE_NAME] = tree
    _check_goldens(
        SCAFFOLD_GOLDEN_DIR,
        rendered,
        expected_names=sorted(rendered),
    )
