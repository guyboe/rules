"""TY0002 — USE type_hints WHEN writing_function_signatures UNLESS test_code.

Test files (test_*.py, *_test.py, conftest.py, anything under a tests
directory) are exempt: detect() takes the file path and returns nothing
for test code.
"""

from collections.abc import Iterator
from pathlib import PurePosixPath

from tree_sitter import Node

AUTOMATIC = True

UNANNOTATED = frozenset({"identifier", "default_parameter", "list_splat_pattern", "dictionary_splat_pattern"})
IMPLICIT = frozenset({b"self", b"cls"})


def walk(root: Node) -> Iterator[Node]:
    stack = [root]
    while stack:
        node = stack.pop()
        yield node
        stack.extend(reversed(node.children))


def is_test_file(path: str) -> bool:
    """The UNLESS test_code condition at file granularity."""
    pure = PurePosixPath(path)
    if pure.name == "conftest.py" or pure.name.startswith("test_") or pure.name.endswith("_test.py"):
        return True
    return any(part in ("tests", "test") for part in pure.parts[:-1])


def detect(root: Node, path: str = "") -> list[tuple[int, str]]:
    if is_test_file(path):
        return []
    findings: list[tuple[int, str]] = []
    for node in walk(root):
        if node.type != "function_definition":
            continue
        missing: list[str] = []
        if node.child_by_field_name("return_type") is None:
            missing.append("return")
        parameters = node.child_by_field_name("parameters")
        children = parameters.named_children if parameters is not None else []
        if any(child.type in UNANNOTATED and child.text not in IMPLICIT for child in children):
            missing.append("parameter")
        if not missing:
            continue
        name = node.child_by_field_name("name")
        label = name.text.decode() if name is not None else "function"
        findings.append((node.start_point[0] + 1, f"'{label}' signature missing {' and '.join(missing)} type hint"))
    return findings
