"""AST-based contract tests enforcing the mandatory 4-section docstring standard."""

from __future__ import annotations

import ast
from pathlib import Path

REQUIRED_SECTIONS: tuple[str, ...] = (
    "Input:",
    "Processing:",
    "Output:",
    "Edge Cases Considered:",
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
TARGET_DIRS: tuple[Path, ...] = (
    PROJECT_ROOT / "backend",
    PROJECT_ROOT / "tests",
    PROJECT_ROOT / "scripts",
)


def _iter_python_files() -> list[Path]:
    """
    Input:
        None.

    Processing:
        1. Iterate over `TARGET_DIRS` (`backend`, `tests`, `scripts`).
        2. Collect all `.py` files recursively while skipping `__pycache__`.
        3. Return the sorted list of discovered Python file paths.

    Output:
        list[Path]:
            Sorted list of project-authored Python source files.

    Edge Cases Considered:
        - Skips non-existent target directories gracefully.
    """
    files: list[Path] = []
    for directory in TARGET_DIRS:
        if not directory.exists():
            continue
        for path in directory.rglob("*.py"):
            if "__pycache__" not in path.parts:
                files.append(path)
    return sorted(files)


def _validate_file_docstrings(file_path: Path) -> list[str]:
    """
    Input:
        file_path (Path):
            Path to a project-authored Python file to inspect.

    Processing:
        1. Parse the file into an AST.
        2. Walk every `FunctionDef` and `AsyncFunctionDef` node in the AST.
        3. Verify a docstring exists and contains all four `REQUIRED_SECTIONS`.
        4. Record any violations with relative path, line number, and function name.

    Output:
        list[str]:
            Human-readable list of docstring contract violations in the file.

    Edge Cases Considered:
        - Validates nested functions, async functions, methods, fixtures, and test functions.
    """
    source = file_path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(file_path))
    rel_path = file_path.relative_to(PROJECT_ROOT)
    violations: list[str] = []

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            docstring = ast.get_docstring(node)
            if not docstring:
                violations.append(f"{rel_path}:{node.lineno} '{node.name}' is missing a docstring.")
                continue

            missing = [section for section in REQUIRED_SECTIONS if section not in docstring]
            if missing:
                violations.append(
                    f"{rel_path}:{node.lineno} '{node.name}' missing sections: {', '.join(missing)}"
                )

    return violations


def test_all_project_functions_have_mandatory_docstring_sections() -> None:
    """
    Input:
        None.

    Processing:
        1. Discover all project-authored Python files via `_iter_python_files()`.
        2. Validate every function and method docstring with `_validate_file_docstrings()`.
        3. Assert that the combined list of violations is empty.

    Output:
        None: Passes if all functions comply; raises AssertionError otherwise.

    Edge Cases Considered:
        - Ensures at least one project Python file was scanned so the check cannot silently pass.
    """
    python_files = _iter_python_files()
    assert python_files, "Expected at least one Python file to validate."

    all_violations: list[str] = []
    for file_path in python_files:
        all_violations.extend(_validate_file_docstrings(file_path))

    assert not all_violations, "Docstring contract violations found:\n" + "\n".join(all_violations)
