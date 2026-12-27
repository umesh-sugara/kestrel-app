"""ARCHITECTURE.md must stay true. The import rules inside `kestrel/` are in pyproject.toml."""

import ast
from pathlib import Path
from typing import get_args

import pytest

from kestrel import config
from kestrel.schema import (
    ActionKind,
    Band,
    CallResult,
    Origin,
    ProviderState,
    Section,
    SignalKind,
    StepState,
)

ROOT = Path(__file__).parent.parent


def test_every_module_is_named_in_the_architecture_document():
    document = (ROOT / "ARCHITECTURE.md").read_text(encoding="utf-8")
    modules = [path.name for path in (ROOT / "kestrel").glob("*.py") if path.name != "__init__.py"]
    assert modules
    assert [name for name in modules if f"`kestrel/{name}`" not in document] == []


@pytest.mark.parametrize(
    ("words", "kinds"),
    [
        (config.SIGNAL_NAMES, set(SignalKind)),
        (config.BAND_NAMES, set(Band)),
        (config.BAND_COLORS, set(Band)),
        (config.ACTION_NAMES, set(ActionKind)),
        (config.SECTION_NAMES, set(Section)),
        (config.PROVIDER_STATES, set(ProviderState)),
        (config.WHY_NOT, set(StepState) - {StepState.RAN, StepState.SKIPPED}),
        (config.CALL_FAILURES, set(CallResult) - {CallResult.OK}),
        (config.ORIGIN_NAMES, set(get_args(Origin))),
    ],
)
def test_every_kind_in_the_schema_has_its_words_in_the_settings(words, kinds):
    """Without them a page breaks on the first client that has the new kind."""
    assert set(words) == kinds


def test_pages_start_a_scan_only_through_the_check_for_an_admin():
    """`scan.run` and `access.report` do not ask who calls them, `scan.start` does."""
    pages = {path.name: ast.parse(path.read_text(encoding="utf-8")) for path in ROOT.glob("kestrel/ui/*.py")}
    used = {
        (name, node.value.id, node.attr)
        for name, tree in pages.items()
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
    }
    assert ("admin.py", "scan", "start") in used
    unchecked = {("scan", "run"), ("access", "report")}
    assert [name for name, module, function in used if (module, function) in unchecked] == []


def test_app_py_reaches_data_only_through_the_pages():
    """import-linter reads packages only, so this one file is checked here."""
    tree = ast.parse((ROOT / "app.py").read_text(encoding="utf-8"))
    imported = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    imported |= {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert imported == {"streamlit", "kestrel.ui"}
