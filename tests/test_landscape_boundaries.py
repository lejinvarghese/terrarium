"""Landscapes stay decoupled: what one may know of another is declared, and enforced here.

A landscape's code may use shared infrastructure (src.core, src.engine) but never a
portal, and never another landscape it is not declared to be aware of. Its prompts
must not name the residents of a landscape it cannot see.
"""

import ast
import re
from pathlib import Path

import pytest

from src.landscapes import LANDSCAPES, canopy, knows

ROOT = Path(__file__).resolve().parents[1]


def names_in(node: ast.AST) -> set[str]:
    """Module names an import statement brings in, including `from x import y` as x.y."""
    if isinstance(node, ast.Import):
        return {alias.name for alias in node.names}
    if isinstance(node, ast.ImportFrom) and node.module:
        return {node.module, *(f"{node.module}.{alias.name}" for alias in node.names)}
    return set()


def imports_of(path: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text())):
        found |= names_in(node)
    return found


def sources(landscape: str) -> list[Path]:
    return sorted((ROOT / "src" / "landscapes" / landscape).rglob("*.py"))


def test_the_undergrowth_is_unaware_and_the_canopy_knows_it():
    assert knows("canopy", "undergrowth")
    assert not knows("undergrowth", "canopy")
    assert knows("undergrowth", "undergrowth")


@pytest.mark.parametrize("landscape", sorted(LANDSCAPES))
def test_landscape_code_never_imports_a_portal(landscape):
    for path in sources(landscape):
        bad = [m for m in imports_of(path) if m.startswith("src.portals")]
        assert not bad, f"{path.relative_to(ROOT)} imports {bad}"


@pytest.mark.parametrize("landscape", sorted(LANDSCAPES))
def test_landscape_code_only_imports_landscapes_it_knows(landscape):
    for other in LANDSCAPES:
        if knows(landscape, other):
            continue
        for path in sources(landscape):
            bad = [m for m in imports_of(path) if m.startswith(f"src.landscapes.{other}")]
            assert not bad, f"{path.relative_to(ROOT)} reaches into {other}: {bad}"


def test_undergrowth_text_never_names_a_canopy_agent():
    names = canopy.agents()
    assert names, "expected the Canopy roster to be readable"
    pattern = re.compile(r"\b(" + "|".join(map(re.escape, names)) + r"|canopy)\b", re.I)
    for path in sources("undergrowth"):
        hit = pattern.search(path.read_text())
        assert not hit, f"{path.relative_to(ROOT)} mentions {hit.group(0)!r}"
