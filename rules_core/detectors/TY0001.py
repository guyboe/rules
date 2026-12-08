"""TY0001 — PREFER enum.StrEnum_with_auto OVER bare_string_literals.

Candidate detector: reports string literals sitting directly in a comparison
(==, !=, in). UNLESS test_code holds for test files (test_*.py, *_test.py,
conftest.py, anything under a tests directory): a test asserts literals by
design, so detect() takes the file path and returns nothing for test code.
The agent still judges the glossary condition
string_values_compared_or_matched for non-test findings.
"""

from collections.abc import Iterator
from pathlib import PurePosixPath

from tree_sitter import Node

COMPARISONS = frozenset({"==", "!=", "in", "not in"})
TEST_NAMES = frozenset({"conftest.py"})
TEST_DIRS = frozenset({"tests", "test"})
TRUNCATE_AT = 24  # keep a quoted literal short in the finding message


def walk(root: Node) -> Iterator[Node]:
    stack = [root]
    while stack:
        node = stack.pop()
        yield node
        stack.extend(reversed(node.children))


def is_test_file(path: str) -> bool:
    """The UNLESS test_code condition at file granularity."""
    pure = PurePosixPath(path)
    if pure.name in TEST_NAMES or pure.name.startswith("test_") or pure.name.endswith("_test.py"):
        return True
    return any(part in TEST_DIRS for part in pure.parts[:-1])


def detect(root: Node, path: str = "") -> list[tuple[int, str]]:
    if is_test_file(path):
        return []
    findings: list[tuple[int, str]] = []
    for node in walk(root):
        if node.type != "comparison_operator":
            continue
        operators = [
            child.text.decode()
            for child in node.children
            if child.type
            not in ("identifier", "attribute", "string", "integer", "float", "call", "parenthesized_expression")
            and child.text.decode() in COMPARISONS
        ]
        if not any(operator in COMPARISONS for operator in operators):
            continue
        for child in node.named_children:
            if child.type == "string" and "interpolation" not in {part.type for part in child.named_children}:
                findings.append(
                    (child.start_point[0] + 1, f"bare string in comparison: {child.text.decode()[:TRUNCATE_AT]!r}")
                )
    return findings
