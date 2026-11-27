"""TY0001 — PREFER enum.StrEnum_with_auto OVER bare_string_literals.

Candidate detector: reports string literals sitting directly in a comparison
(==, !=, in). The agent checks the glossary condition
string_values_compared_or_matched (match/case and config switches need the
broader reading) before reporting the finding.
"""

from collections.abc import Iterator

from tree_sitter import Node

COMPARISONS = ("==", "!=", "in", "not in")


def walk(root: Node) -> Iterator[Node]:
    stack = [root]
    while stack:
        node = stack.pop()
        yield node
        stack.extend(reversed(node.children))


TRUNCATE_AT = 24  # keep a quoted literal short in the finding message


def detect(root: Node, path: str = "") -> list[tuple[int, str]]:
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
