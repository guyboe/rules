"""EX0002 — USE contextlib.suppress WHEN only_suppression_needed."""

from collections.abc import Iterator

from tree_sitter import Node

AUTOMATIC = True

SUPPRESSION_ONLY = frozenset({"pass_statement", "continue_statement"})


def walk(root: Node) -> Iterator[Node]:
    stack = [root]
    while stack:
        node = stack.pop()
        yield node
        stack.extend(reversed(node.children))


def detect(root: Node, path: str = "") -> list[tuple[int, str]]:
    findings: list[tuple[int, str]] = []
    for node in walk(root):
        if node.type != "except_clause":
            continue
        body = next((child for child in node.named_children if child.type == "block"), None)
        if body is None:
            continue
        statements = body.named_children
        if statements and all(statement.type in SUPPRESSION_ONLY for statement in statements):
            findings.append((node.start_point[0] + 1, "handler suppresses only; contextlib.suppress fits"))
    return findings
