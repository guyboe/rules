"""FI0001 — PREFER pathlib.Path OVER os.path WHEN manipulating_filesystem_paths."""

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
        if node.type == "attribute":
            owner = node.child_by_field_name("object")
            leaf = node.child_by_field_name("attribute")
            rooted_at_os = owner is not None and owner.type == "identifier" and owner.text == b"os"
            if rooted_at_os and leaf is not None and leaf.text == b"path":
                findings.append((node.start_point[0] + 1, "os.path helper; prefer pathlib.Path"))
        elif node.type == "dotted_name" and (node.text == b"os.path" or node.text.startswith(b"os.path.")):
            findings.append((node.start_point[0] + 1, "os.path import; prefer pathlib.Path"))
    return findings
