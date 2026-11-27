"""EX0001 — FORBID bare_except: a bare except clause catches everything."""

from collections.abc import Iterator

from tree_sitter import Node

AUTOMATIC = True


def walk(root: Node) -> Iterator[Node]:
    stack = [root]
    while stack:
        node = stack.pop()
        yield node
        stack.extend(reversed(node.children))


def detect(root: Node, path: str = "") -> list[tuple[int, str]]:
    findings: list[tuple[int, str]] = []
    for node in walk(root):
        if node.type == "except_clause" and node.child_by_field_name("value") is None:
            findings.append((node.start_point[0] + 1, "bare except catches everything"))
    return findings
