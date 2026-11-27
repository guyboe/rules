# /// script
# requires-python = ">=3.13"
# dependencies = [
#   "tree-sitter==0.27.0",
#   "tree-sitter-python==0.25.0",
#   "pyyaml==6.0.3",
# ]
# ///
"""Scan Python sources for the patterns the Rules policies name.

`rules scan [--format text|json|yaml] TARGET...` (no target: the working
tree) parses each *.py file with tree-sitter and runs one detector module
per policy that has one: the module detectors/<ID>.py carries the pattern
for policy <ID>.

Findings are hints, not verdicts:
- `confirmed:` — the detector verdict is the rule verdict; no glossary
  condition applies.
- `candidate:` — holds only when every glossary condition of its ID holds
  for the code; verify before reporting.
- `manual:` — the policy has no detector and needs an agent search.

--format text prints the sections for a human; json and yaml print the
same data machine-readable (for an agent pipeline).

Exit codes: 0 when clean or candidates only, 1 when confirmed findings
exist, 2 on usage or scanner errors.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

import tree_sitter_python
import yaml
from tree_sitter import Language, Parser

ROOT = Path(__file__).resolve().parent
POLICY = "python.rules"
DETECTOR_DIR = "detectors"
POLICY_ID = re.compile(r"^([A-Z]{2}\d{4})\b", re.MULTILINE)
SKIP_DIRS = frozenset({".venv", "venv", "node_modules", "__pycache__"})
EXIT_ERROR = 2  # usage or scanner failure
YAML_WIDTH = 120  # yaml.safe_dump line wrap; wider keeps finding reasons on one line
JSON_INDENT = 2  # json.dumps pretty-print; 2 spaces match the store's config files

Detector = Callable[..., list[tuple[int, str]]]


class Finding(NamedTuple):
    """One candidate finding: where, which rule id, why."""

    file: str
    line: int
    id: str
    reason: str


def fail(message: str) -> int:
    print(message, file=sys.stderr)
    return EXIT_ERROR


def policy_ids(store: Path) -> set[str]:
    text = (store / POLICY).read_text(encoding="utf-8")
    return set(POLICY_ID.findall(text))


def load_detector(path: Path) -> tuple[Detector | None, bool, str | None]:
    module_spec = importlib.util.spec_from_file_location(f"rules_detector_{path.stem}", path)
    if module_spec is None or module_spec.loader is None:
        return None, False, f"cannot load {path}"
    module = importlib.util.module_from_spec(module_spec)
    try:
        module_spec.loader.exec_module(module)
    except Exception as exception:  # noqa: BLE001 - detector code is external
        return None, False, f"{path.name}: {exception}"
    return module.detect, bool(getattr(module, "AUTOMATIC", False)), None


def detectors(store: Path, ids: set[str]) -> tuple[dict[str, Detector], set[str], list[str]]:
    """Load one detector per policy ID; orphan files surface as errors."""
    sys.dont_write_bytecode = True  # keep module caches out of the store
    loaded: dict[str, Detector] = {}
    automatic: set[str] = set()
    errors: list[str] = []
    directory = store / DETECTOR_DIR
    if not directory.is_dir():
        return loaded, automatic, errors
    for path in sorted(directory.glob("*.py")):
        if (stem := path.stem) not in ids:
            errors.append(f"{path}: detector has no policy with id {stem}")
            continue
        detector, unconditional, error = load_detector(path)
        if error is not None:
            errors.append(error)
            continue
        loaded[stem] = detector
        if unconditional:
            automatic.add(stem)
    return loaded, automatic, errors


def python_files(targets: list[Path]) -> tuple[list[Path], list[Path]]:
    files: list[Path] = []
    missing: list[Path] = []
    seen: set[Path] = set()
    for target in targets:
        if not target.exists():
            missing.append(target)
            continue
        if target.is_file():
            candidates = [target]
        else:
            candidates = sorted(target.rglob("*.py"))
        for path in candidates:
            if path.name.startswith("."):
                continue
            if target.is_dir():
                parts = path.relative_to(target).parts[:-1]
                if any(part.startswith(".") or part in SKIP_DIRS for part in parts):
                    continue
            resolved = path.resolve()
            if resolved not in seen:
                seen.add(resolved)
                files.append(resolved)
    return sorted(files), missing


def sort_findings(findings: list[Finding]) -> list[Finding]:
    return sorted(findings, key=lambda finding: (finding.file, finding.line, finding.id))


def report(
    confirmed: list[Finding],
    candidate: list[Finding],
    loaded: dict[str, Detector],
    automatic: set[str],
    ids: set[str],
    file_count: int,
) -> None:
    for label, findings in [("confirmed", confirmed), ("candidate", candidate)]:
        if not findings:
            continue
        print(
            f"{label}:"
            if label == "confirmed"
            else "candidate (verify the glossary conditions of the ID before reporting):"
        )
        for finding in findings:
            print(f"  {finding.file}:{finding.line}: {finding.id} {finding.reason}")
    quiet = sorted(
        rule_id
        for rule_id in loaded
        if rule_id not in {finding.id for finding in confirmed} and rule_id not in {finding.id for finding in candidate}
    )
    if quiet:
        print("cleared: " + " ".join(quiet))
    manual = sorted(ids - set(loaded))
    if manual:
        print("manual (no detector; scan these yourself): " + " ".join(manual))
    print(f"scanned {file_count} files")


def report_payload(
    confirmed: list[Finding],
    candidate: list[Finding],
    loaded: dict[str, Detector],
    automatic: set[str],
    ids: set[str],
    file_count: int,
) -> dict:
    """Machine-readable form of the report: one dict, printed as JSON or YAML."""
    return {
        "confirmed": [finding._asdict() for finding in confirmed],
        "candidate": [finding._asdict() for finding in candidate],
        "cleared": sorted(
            rule_id
            for rule_id in loaded
            if rule_id not in {finding.id for finding in confirmed}
            and rule_id not in {finding.id for finding in candidate}
        ),
        "automatic": sorted(automatic),
        "manual": sorted(ids - set(loaded)),
        "scanned_files": file_count,
    }


def emit(payload: dict, data_format: str) -> None:
    if data_format == "json":
        print(json.dumps(payload, ensure_ascii=False, indent=JSON_INDENT))
    else:
        print(yaml.safe_dump(payload, allow_unicode=True, sort_keys=False, width=YAML_WIDTH))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("targets", nargs="*", type=Path, help="files or directories (default: the working tree)")
    parser.add_argument("--format", choices=("text", "json", "yaml"), default="text")
    args = parser.parse_args(argv)
    if not (ROOT / POLICY).is_file():
        return fail(f"rules not installed: {ROOT} needs {POLICY}")
    ids = policy_ids(ROOT)
    if not ids:
        return fail(f"rules not installed: {ROOT / POLICY} has no policies")
    loaded, automatic, errors = detectors(ROOT, ids)
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return EXIT_ERROR
    targets = args.targets or [Path.cwd()]
    files, missing = python_files(targets)
    if missing:
        return fail("scan target not found: " + ", ".join(str(path) for path in missing))
    parse = Parser(Language(tree_sitter_python.language()))
    confirmed: list[Finding] = []
    candidate: list[Finding] = []
    for file in files:
        try:
            tree = parse.parse(file.read_bytes())
        except OSError as exception:
            return fail(f"cannot read {file}: {exception}")
        for rule_id, detector in loaded.items():
            for line, reason in detector(tree.root_node, path=str(file)):
                finding = Finding(str(file), line, rule_id, reason)
                (confirmed if rule_id in automatic else candidate).append(finding)
    file_count = len(files)
    if args.format == "text":
        report(sort_findings(confirmed), sort_findings(candidate), loaded, automatic, ids, file_count)
    else:
        emit(
            report_payload(sort_findings(confirmed), sort_findings(candidate), loaded, automatic, ids, file_count),
            args.format,
        )
    return 1 if confirmed else 0


if __name__ == "__main__":
    raise SystemExit(main())
