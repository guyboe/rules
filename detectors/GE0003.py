"""GE0003 — PREFER walrus_operator OVER separate_assignment_and_check.

Candidate detector: reports the syntactic pattern only — an assignment whose
name a following if/elif/while condition re-reads. The agent checks the
glossary conditions assignment_precedes_condition_within_scope and
assigned_value_is_reused before reporting the finding.
"""

from collections.abc import Iterator

from tree_sitter import Node

TESTERS = frozenset({"if_statement", "elif_clause", "while_statement"})
CONTAINERS = frozenset({"block", "module"})


def walk(root: Node) -> Iterator[Node]:
    stack = [root]
    while stack:
        node = stack.pop()
        yield node
        stack.extend(reversed(node.children))


def unwrap(node: Node) -> Node:
    """A module or block statement wraps its expression in expression_statement."""
    if node.type == "expression_statement" and node.named_children:
        return node.named_children[0]
    return node


def binds_name(node: Node) -> str | None:
    node = unwrap(node)
    if node.type != "assignment":
        return None
    left = node.child_by_field_name("left")
    if left is None or left.type != "identifier":
        return None
    return left.text.decode()


def container_child(tester: Node) -> Node | None:
    """The statement the tester sits in: climb to the direct child of the block.

    Node objects are recreated per access in py-tree-sitter; the climb must
    match nodes by node.id, never by identity (`is`).
    """
    container = tester.parent
    while container is not None and container.type not in CONTAINERS:
        container = container.parent
    if container is None:
        return None
    child = tester
    while child is not None and child.parent.id != container.id:
        child = child.parent
    return child


def preceding_assignments(tester: Node) -> list[str]:
    child = container_child(tester)
    if child is None or child.parent is None:
        return []
    names = []
    for statement in child.parent.named_children:
        if statement.start_point > child.start_point:
            continue
        if (name := binds_name(statement)) is not None:
            names.append(name)
    return names


def mentioned(name: str, tester: Node) -> bool:
    condition = tester.child_by_field_name("condition")
    if condition is None:
        return False
    return any(node.type == "identifier" and node.text == name.encode() for node in walk(condition))


def detect(root: Node, path: str = "") -> list[tuple[int, str]]:
    findings: list[tuple[int, str]] = []
    for node in walk(root):
        if node.type not in TESTERS:
            continue
        bound = set(preceding_assignments(node))
        if any(mentioned(name, node) for name in bound):
            findings.append(
                (node.start_point[0] + 1, "assignment precedes this test; walrus fits when the value is reused")
            )
    return findings
