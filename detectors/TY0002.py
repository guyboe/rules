"""TY0002 — USE type_hints WHEN writing_function_signatures."""

from collections.abc import Iterator

from tree_sitter import Node

AUTOMATIC = True

UNANNOTATED = ("identifier", "default_parameter", "list_splat_pattern", "dictionary_splat_pattern")
IMPLICIT = (b"self", b"cls")


def walk(root: Node) -> Iterator[Node]:
    stack = [root]
    while stack:
        node = stack.pop()
        yield node
        stack.extend(reversed(node.children))


def detect(root: Node, path: str = "") -> list[tuple[int, str]]:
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
