"""Tests for scan.py and the detectors/ contract."""

from __future__ import annotations

import json
import subprocess
import textwrap
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.manual

RULES_DIR = Path(__file__).resolve().parents[1]
SCAN = RULES_DIR / "scan.py"
DETECTORS = RULES_DIR / "detectors"


def scan(*targets: str | Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["uv", "run", "--no-project", str(SCAN), *[str(target) for target in targets]],
        capture_output=True,
        text=True,
        check=False,
    )


VIOLATIONS = '''\
"""Violations of every detector in this file."""
import os

try:
    pass
except:
    pass

try:
    return parse(raw)
except ValueError:
    continue

def untyped(first):
    return first

base = os.path.join("a", "b")

limit = 86400
ratio = limit / 0.21
if count == "low":
    pass
'''

CLEAN = '''\
"""Clean code: no detector fires here."""
import sys
from pathlib import Path

def typed(first: int) -> int:
    try:
        return int(first)
    except ValueError:
        return 0

if __name__ == "__main__":
    print(Path(sys.argv[1]).name)
'''


class TestDetectorContract:
    def test_every_detector_names_a_policy(self) -> None:
        rules = (RULES_DIR / "python.rules").read_text(encoding="utf-8")
        for detector in sorted(DETECTORS.glob("*.py")):
            assert detector.stem in rules, f"{detector.name} has no policy"

    def test_detector_defines_detect(self) -> None:
        for detector in sorted(DETECTORS.glob("*.py")):
            assert "def detect(" in detector.read_text(encoding="utf-8")


class TestScan:
    def test_scan_reports_confirmed_and_candidate(self, tmp_path: Path) -> None:
        target = tmp_path / "violations.py"
        target.write_text(VIOLATIONS, encoding="utf-8")
        completed = scan(target)
        assert completed.returncode == 1, completed.stdout
        assert "confirmed:" in completed.stdout
        assert f"{target}:6: EX0001" in completed.stdout
        assert f"{target}:6: EX0002" in completed.stdout
        assert f"{target}:11: EX0002" in completed.stdout
        assert f"{target}:14: TY0002" in completed.stdout
        assert f"{target}:17: FI0001" in completed.stdout
        assert "candidate" in completed.stdout
        assert "GE0004" in completed.stdout
        assert "TY0001" in completed.stdout

    def test_scan_clean_file_reports_only_cleared(self, tmp_path: Path) -> None:
        target = tmp_path / "clean.py"
        target.write_text(CLEAN, encoding="utf-8")
        completed = scan(target)
        assert completed.returncode == 0, completed.stdout
        assert "confirmed:" not in completed.stdout
        assert "cleared:" in completed.stdout
        assert "manual (no detector; scan these yourself):" in completed.stdout
        assert "GE0001" in completed.stdout
        assert "scanned 1 files" in completed.stdout

    def test_scan_lists_manual_policies(self, tmp_path: Path) -> None:
        target = tmp_path / "clean.py"
        target.write_text(CLEAN, encoding="utf-8")
        completed = scan(target)
        manual_line = next(line for line in completed.stdout.splitlines() if line.startswith("manual"))
        for rule_id in (
            "AR0001",
            "DO0001",
            "DO0002",
            "GE0001",
            "GE0002",
            "MO0001",
            "MO0002",
            "NA0001",
            "NA0002",
            "PO0001",
        ):
            assert rule_id in manual_line

    def test_scan_missing_target_errors(self, tmp_path: Path) -> None:
        completed = scan(tmp_path / "absent.py")
        assert completed.returncode == 2
        assert "not found" in completed.stderr

    def test_scan_json_roundtrip(self, tmp_path: Path) -> None:
        target = tmp_path / "violations.py"
        target.write_text(VIOLATIONS, encoding="utf-8")
        completed = scan(target, "--format", "json")
        payload = json.loads(completed.stdout)
        assert completed.returncode == 1
        assert payload["confirmed"] and payload["candidate"]
        assert set(payload["confirmed"][0]) == {"file", "line", "id", "reason"}
        assert any(item["id"] == "EX0001" for item in payload["confirmed"])
        assert "AR0001" in payload["manual"]
        assert payload["scanned_files"] == 1

    def test_scan_yaml_matches_json_payload(self, tmp_path: Path) -> None:
        target = tmp_path / "violations.py"
        target.write_text(VIOLATIONS, encoding="utf-8")
        as_yaml = yaml.safe_load(scan(target, "--format", "yaml").stdout)
        as_json = json.loads(scan(target, "--format", "json").stdout)
        assert as_yaml == as_json

    def test_scan_directory_walks_python_files(self, tmp_path: Path) -> None:
        package = tmp_path / "pkg"
        package.mkdir()
        (package / "v.py").write_text("try:\n    pass\nexcept:\n    pass\n", encoding="utf-8")
        (package / "note.txt").write_text("try:\n    pass\nexcept:\n    pass\n", encoding="utf-8")
        completed = scan(package)
        assert completed.returncode == 1
        assert completed.stdout.count("EX0001") == 1

    def test_rules_scan_runs_through_cli(self, store: Path, tmp_path: Path) -> None:
        from conftest import run

        target = tmp_path / "v.py"
        target.write_text("try:\n    pass\nexcept:\n    pass\n", encoding="utf-8")
        result = run(store, "scan", str(target))
        assert result.returncode == 1
        assert "EX0001" in result.stdout


class TestDetectorVerdicts:
    """Detector unit tests run through a PEP 723 probe with tree-sitter."""

    @staticmethod
    def run_detector(rule_id: str, source: str, path: str = "") -> list[int]:
        probe = textwrap.dedent(
            f"""
            import sys
            sys.dont_write_bytecode = True
            sys.path.insert(0, {str(DETECTORS)!r})
            import tree_sitter_python
            from tree_sitter import Language, Parser

            module = __import__({rule_id!r})
            parser = Parser(Language(tree_sitter_python.language()))
            tree = parser.parse({source!r}.encode("utf-8"))
            for line, reason in module.detect(tree.root_node, path={path!r}):
                print(line)
            """
        )
        completed = subprocess.run(
            [
                "uv",
                "run",
                "--no-project",
                "--with",
                "tree-sitter==0.27.0",
                "--with",
                "tree-sitter-python==0.25.0",
                "python",
                "-c",
                probe,
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        assert completed.returncode == 0, completed.stderr
        return [int(line) for line in completed.stdout.split()]

    def test_ex0001_reports_bare_except(self) -> None:
        assert self.run_detector("EX0001", "try:\n    pass\nexcept:\n    pass\n") == [3]

    def test_ex0001_ignores_typed_except(self) -> None:
        assert self.run_detector("EX0001", "try:\n    pass\nexcept ValueError:\n    pass\n") == []

    def test_ex0002_reports_suppress_only(self) -> None:
        assert self.run_detector("EX0002", "try:\n    pass\nexcept ValueError:\n    continue\n") == [3]

    def test_ex0002_ignores_logging_handler(self) -> None:
        source = "try:\n    pass\nexcept ValueError:\n    print('no')\n"
        assert self.run_detector("EX0002", source) == []

    def test_fi0001_reports_os_path_call(self) -> None:
        assert self.run_detector("FI0001", "import os\n\nbase = os.path.join('a', 'b')\n") == [3]

    def test_fi0001_ignores_pathlib(self) -> None:
        assert self.run_detector("FI0001", "from pathlib import Path\n\nbase = Path('a') / 'b'\n") == []

    def test_ty0002_reports_untyped_signature(self) -> None:
        assert self.run_detector("TY0002", "def loose(first):\n    return first\n") == [1]

    def test_ty0002_accepts_hinted_signature(self) -> None:
        assert self.run_detector("TY0002", "def strict(first: int) -> int:\n    return first\n") == []

    def test_ty0002_flags_return_hint_even_with_self(self) -> None:
        assert self.run_detector("TY0002", "class W:\n    def m(self):\n        return 1\n") == [2]

    def test_ty0001_spares_test_file_by_path(self) -> None:
        source = 'if mode == "low":\n    pass\n'
        for path in ("tests/test_modes.py", "tests/conftest.py", "test_modes.py"):
            assert self.run_detector("TY0001", source, path=path) == [], path

    def test_ty0001_still_reports_outside_tests(self) -> None:
        assert self.run_detector("TY0001", 'if mode == "low":\n    pass\n', path="pkg/modes.py") == [1]

    def test_ty0002_spares_test_file_by_path(self) -> None:
        source = "def loose(first):\n    return first\n"
        for path in ("tests/test_loose.py", "tests/conftest.py", "test_loose.py"):
            assert self.run_detector("TY0002", source, path=path) == [], path

    def test_ty0002_still_reports_outside_tests(self) -> None:
        assert self.run_detector("TY0002", "def loose(first):\n    return first\n", path="pkg/loose.py") == [1]

    def test_ge0003_reports_assignment_then_test(self) -> None:
        source = "found = get()\nif found:\n    show(found)\n"
        assert self.run_detector("GE0003", source) == [2]

    def test_ge0003_ignores_unrelated_condition(self) -> None:
        source = "found = get()\nif other:\n    show(found)\n"
        assert self.run_detector("GE0003", source) == []

    def test_ge0004_reports_unbound_literal(self) -> None:
        assert self.run_detector("GE0004", "seconds = day / 86400\n") == [1]

    def test_ge0004_spares_test_file_by_path(self) -> None:
        source = "seconds = day / 86400\n"
        for path in ("tests/test_speed.py", "pkg/module_test.py", "tests/conftest.py", "test_speed.py"):
            assert self.run_detector("GE0004", source, path=path) == [], path

    def test_ge0004_still_reports_outside_tests(self) -> None:
        assert self.run_detector("GE0004", "seconds = day / 86400\n", path="pkg/speed.py") == [1]

    def test_ge0004_accepts_named_upper_constant(self) -> None:
        assert self.run_detector("GE0004", "SECONDS = 86400\n") == []

    def test_ge0004_accepts_whitelisted_small_lints(self) -> None:
        assert self.run_detector("GE0004", "first = 0\nsecond = 1\nthird = -1\n") == []

    def test_ty0001_reports_compared_literal(self) -> None:
        assert self.run_detector("TY0001", 'if mode == "low":\n    pass\n') == [1]

    def test_ty0001_ignores_identifier_comparison(self) -> None:
        assert self.run_detector("TY0001", "if mode == LOW:\n    pass\n") == []


class TestOrphanDetector:
    def test_validate_rejects_orphan_detector(self, store: Path) -> None:
        orphan = store / "detectors" / "ZZ9999.py"
        orphan.write_text("def detect(root):\n    return []\n", encoding="utf-8")
        completed = subprocess.run(
            [
                "uv",
                "run",
                "--no-project",
                str(store / "validate.py"),
                str(store / "python.rules"),
                str(store / "python.glossary"),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        assert completed.returncode == 1
        assert "detector has no policy with id ZZ9999" in completed.stderr
