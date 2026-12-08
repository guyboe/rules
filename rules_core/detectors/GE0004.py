"""GE0004 — FORBID magic_constants UNLESS test_code.

Candidate detector: reports bare numeric literals outside a binding — the
glossary definition of a constant embedded in code. A literal assigned to a
name is skipped (already named; the agent still judges the constants block),
as are 0, 1, -1, enum members, and numeric operators the detector cannot
read intent from. The UNLESS test_code condition holds for test files
(test_*.py, *_test.py, conftest.py, anything under a tests directory), so
detect() takes the file path and returns nothing for test code.
"""

from collections.abc import Iterator
from pathlib import PurePosixPath

from tree_sitter import Node

WHITELIST = frozenset({b"0", b"1", b"-1"})
NUMBERS = frozenset({"integer", "float"})


def walk(root: Node) -> Iterator[Node]:
    stack = [root]
    while stack:
        node = stack.pop()
        yield node
        stack.extend(reversed(node.children))


def effective(node: Node) -> tuple[Node, bytes] | None:
    """Fold '-5' (unary minus over a literal) into one numeric literal."""
    parent = node.parent
    if parent is not None and parent.type == "unary_operator" and parent.text.lstrip().startswith(b"-"):
        return parent, parent.text
    return node, node.text


def named(node: Node) -> bool:
    parent = node.parent
    if parent is None:
        return False
    if parent.type != "assignment":
        return parent.type == "unary_operator" and parent.parent is not None and parent.parent.type == "assignment"
    return True


def constant_name(node: Node) -> bool:
    assignment = node.parent
    if assignment is None:
        return False
    if assignment.type == "unary_operator" and assignment.parent is not None:
        assignment = assignment.parent
    if assignment.type != "assignment":
        return False
    left = assignment.child_by_field_name("left")
    if left is None or left.type != "identifier":
        return False
    name = left.text
    return name == name.upper() and any(character.isalpha() for character in name.decode())


def enum_member(node: Node) -> bool:
    container = node.parent
    while container is not None and container.type not in ("module", "class_definition"):
        container = container.parent
    return container is not None and container.type == "class_definition"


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
        if node.type not in NUMBERS:
            continue
        folded = effective(node)
        if folded is None:
            continue
        literal, text = folded
        if text in WHITELIST or named(literal) or enum_member(node):
            continue
        if constant_name(literal):
            continue
        findings.append((node.start_point[0] + 1, f"magic constant {text.decode()!r}; name it in a constants block"))
    return findings
