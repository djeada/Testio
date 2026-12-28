"""
Student command module - student-focused testing functionality.
Students can use this to test their submissions before submitting.
"""

import argparse
import json
import os
import shlex
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, Optional

from testio.apps.cli.result_renderer import point_label, score_text
from testio.core.config_parser.parsers import ConfigNotParsable, ConfigParser
from testio.core.execution.data import (
    ComparisonResult,
    ExecutionManagerFactory,
    as_input_lines,
)
from testio.core.execution.manager import ExecutionManager
from testio.core.execution.result_utils import Grade


def add_parser(subparsers: argparse._SubParsersAction) -> None:
    """Add the student command parser to the subparsers."""
    parser = subparsers.add_parser(
        "student",
        help="Student-focused testing commands",
        description="Commands for students to test their code submissions.",
    )

    # Create subcommands for student
    student_subparsers = parser.add_subparsers(
        dest="student_command",
        help="Student commands",
    )

    # Test command
    test_parser = student_subparsers.add_parser(
        "test",
        help="Test your submission against the test cases",
    )
    test_parser.add_argument(
        "submission",
        type=str,
        help="Path to your submission file",
    )
    test_parser.add_argument(
        "config_file",
        type=str,
        nargs="?",
        default="config.json",
        help="Path to the test configuration file (default: ./config.json)",
    )
    test_parser.add_argument(
        "--show-expected",
        action="store_true",
        help="Show expected output (if available)",
    )
    test_parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Show detailed output for each test",
    )
    test_parser.set_defaults(func=execute_test)

    # Check command
    check_parser = student_subparsers.add_parser(
        "check",
        help="Quick syntax/compilation check without running tests",
    )
    check_parser.add_argument(
        "submission",
        type=str,
        help="Path to your submission file",
    )
    check_parser.add_argument(
        "--language",
        "-l",
        type=str,
        choices=[
            "auto",
            "python",
            "c",
            "cpp",
            "java",
            "go",
            "rust",
            "javascript",
            "js",
            "nodejs",
            "ruby",
        ],
        help="Programming language (auto-detected if not specified)",
    )
    check_parser.set_defaults(func=execute_check)

    # Practice command
    practice_parser = student_subparsers.add_parser(
        "practice",
        help="Interactive practice mode with immediate feedback",
    )
    practice_parser.add_argument(
        "config_file",
        type=str,
        help="Path to the test configuration file",
    )
    practice_parser.set_defaults(func=execute_practice)

    parser.set_defaults(func=lambda args: parser.print_help())


def detect_language(file_path: Path) -> Optional[str]:
    """Detect programming language from file extension."""
    extension_map = {
        ".py": "python",
        ".c": "c",
        ".cpp": "cpp",
        ".cc": "cpp",
        ".java": "java",
        ".js": "nodejs",
        ".rb": "ruby",
        ".go": "go",
        ".rs": "rust",
    }
    return extension_map.get(file_path.suffix.lower())


def check_syntax(file_path: Path, language: str) -> Dict[str, Any]:
    """
    Check syntax/compilation of a file.

    :param file_path: Path to the source file.
    :param language: Programming language.
    :return: Dictionary with check results.
    """
    import subprocess

    result = {
        "valid": True,
        "language": language,
        "errors": [],
        "warnings": [],
    }

    try:
        if language == "python":
            # Use py_compile for Python
            proc = subprocess.run(
                [sys.executable, "-m", "py_compile", str(file_path)],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if proc.returncode != 0:
                result["valid"] = False
                result["errors"].append(proc.stderr.strip())

        elif language == "c":
            # Syntax check only with gcc
            proc = subprocess.run(
                ["gcc", "-fsyntax-only", str(file_path)],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if proc.returncode != 0:
                result["valid"] = False
                result["errors"].append(proc.stderr.strip())

        elif language == "cpp":
            proc = subprocess.run(
                ["g++", "-fsyntax-only", str(file_path)],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if proc.returncode != 0:
                result["valid"] = False
                result["errors"].append(proc.stderr.strip())

        elif language == "java":
            # Compile to check syntax
            with tempfile.TemporaryDirectory() as tmpdir:
                proc = subprocess.run(
                    ["javac", "-d", tmpdir, str(file_path)],
                    capture_output=True,
                    text=True,
                    timeout=30,
                )

            if proc.returncode != 0:
                result["valid"] = False
                result["errors"].append(proc.stderr.strip())

        elif language in ("nodejs", "javascript", "js"):
            proc = subprocess.run(
                ["node", "--check", str(file_path)],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if proc.returncode != 0:
                result["valid"] = False
                result["errors"].append(proc.stderr.strip())

        elif language == "ruby":
            proc = subprocess.run(
                ["ruby", "-c", str(file_path)],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if proc.returncode != 0:
                result["valid"] = False
                result["errors"].append(proc.stderr.strip())

        elif language == "go":
            proc = subprocess.run(
                ["go", "build", "-o", os.devnull, str(file_path)],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if proc.returncode != 0:
                result["valid"] = False
                result["errors"].append(proc.stderr.strip())

        elif language == "rust":
            proc = subprocess.run(
                ["rustc", "--emit=metadata", "-o", os.devnull, str(file_path)],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if proc.returncode != 0:
                result["valid"] = False
                result["errors"].append(proc.stderr.strip())

        else:
            result["valid"] = False
            result["errors"].append(f"Syntax checking not supported for {language}")

    except subprocess.TimeoutExpired:
        result["valid"] = False
        result["errors"].append("Compilation/syntax check timed out")
    except FileNotFoundError as e:
        result["valid"] = False
        result["errors"].append(f"Compiler or interpreter not found: {e}")
    except Exception as e:
        result["valid"] = False
        result["errors"].append(f"Error during check: {e}")

    return result


def run_tests(
    submission_path: Path,
    config: dict,
    config_path: Path,
    show_expected: bool = False,
    verbose: bool = False,
) -> Dict[str, Any]:
    """
    Run tests on a student submission.

    :param submission_path: Path to the student's submission.
    :param config: Test configuration dictionary.
    :param config_path: Path to the config file.
    :param show_expected: Whether to show expected output.
    :param verbose: Whether to show detailed output.
    :return: Test results dictionary.
    """
    parser = ConfigParser()
    test_suite_config = parser.parse_from_json(config)
    if not test_suite_config.tests:
        raise ConfigNotParsable("No test cases defined")

    # Compile (if the config says so) and create execution data for the file
    execution_data = ExecutionManagerFactory.build_for_file(
        test_suite_config, str(submission_path)
    )

    manager = ExecutionManager()
    results = []

    for data in execution_data:
        result = manager.run(data)
        results.append(result)

    total_tests = len(results)
    passed_tests = len([r for r in results if r.result == ComparisonResult.MATCH])

    return {
        "total_tests": total_tests,
        "passed_tests": passed_tests,
        "failed_tests": total_tests - passed_tests,
        **Grade.from_results(results).to_dict(),
        "test_results": [
            {
                "index": i + 1,
                "weight": r.weight,
                "passed": r.result == ComparisonResult.MATCH,
                "result_type": str(r.result),
                "input": r.input,
                "expected_output": r.expected_output if show_expected else None,
                "actual_output": r.output,
                "error": r.error,
            }
            for i, r in enumerate(results)
        ],
    }


def execute_test(args: argparse.Namespace) -> int:
    """Execute the student test command."""
    submission_path = Path(args.submission)
    config_path = Path(args.config_file)

    if not submission_path.exists():
        print(f"Error: Submission file '{submission_path}' not found.")
        return 1

    if not config_path.exists():
        print(f"Error: Config file '{config_path}' not found.")
        return 1

    print("=" * 50)
    print("TESTIO - Student Test Mode")
    print("=" * 50)
    print(f"Testing: {submission_path.name}")
    print()

    # Load config
    try:
        with open(config_path) as f:
            config = json.load(f)
    except Exception as e:
        print(f"Error: Failed to load config: {e}")
        return 1

    # Run tests
    print("Running tests...")
    try:
        results = run_tests(
            submission_path,
            config,
            config_path,
            show_expected=args.show_expected,
            verbose=args.verbose,
        )
    except ConfigNotParsable as exc:
        print(f"Error: Invalid config '{config_path}': {exc.reason}", file=sys.stderr)
        return 1

    # Display results
    print()
    print("-" * 50)
    weighted = results["total_points"] != results["total_tests"]
    print(f"Score: {score_text(results['score'], weighted)}")
    if weighted:
        print(f"Points: {results['earned_points']}/{results['total_points']}")
    print(f"Passed: {results['passed_tests']}/{results['total_tests']}")
    print("-" * 50)

    for test in results["test_results"]:
        status = "✓ PASS" if test["passed"] else "✗ FAIL"
        if weighted:
            status += f" ({point_label(test['weight'], test['passed'])})"
        print(f"\nTest {test['index']}: {status}")

        if args.verbose or not test["passed"]:
            test_input = test.get("input", "")
            if test_input:
                input_str = str(test_input)[:100] if test_input else ""
                print(f"  Input: {input_str}...")

            if test.get("error"):
                print(f"  Error: {test['error']}")
            elif not test["passed"]:
                actual = test.get("actual_output") or "(none)"
                actual_str = str(actual)[:100] if actual else "(none)"
                print(f"  Your output: {actual_str}...")
                expected = test.get("expected_output")
                if args.show_expected and expected:
                    expected_str = str(expected)[:100] if expected else ""
                    print(f"  Expected: {expected_str}...")

    print()
    if results["passed_tests"] == results["total_tests"]:
        print("🎉 All tests passed! Great job!")
        return 0
    else:
        print(f"Keep trying! {results['failed_tests']} test(s) still failing.")
        return 1


def execute_check(args: argparse.Namespace) -> int:
    """Execute the student check command."""
    submission_path = Path(args.submission)

    if not submission_path.exists():
        print(f"Error: File '{submission_path}' not found.")
        return 1

    language = args.language
    if language in (None, "auto"):
        language = detect_language(submission_path)
    if not language:
        print("Error: Could not detect language. Please specify with --language")
        return 1

    print("=" * 50)
    print("TESTIO - Syntax Check")
    print("=" * 50)
    print(f"File: {submission_path.name}")
    print(f"Language: {language}")
    print()

    # Run syntax check
    result = check_syntax(submission_path, language)

    if result["valid"]:
        print("✓ Syntax check passed!")
        if result["warnings"]:
            for warning in result["warnings"]:
                print(f"  Warning: {warning}")
        return 0
    else:
        print("✗ Syntax check failed!")
        for error in result["errors"]:
            print(f"\n{error}")
        return 1


def execute_practice(args: argparse.Namespace) -> int:
    """Execute the student practice command."""
    config_path = Path(args.config_file)

    if not config_path.exists():
        print(f"Error: Config file '{config_path}' not found.")
        return 1

    try:
        suite = ConfigParser().parse_from_path(config_path)
    except ConfigNotParsable as exc:
        print(f"Error: Invalid config '{config_path}': {exc.reason}", file=sys.stderr)
        return 1
    if not suite.tests:
        print(f"Error: '{config_path}' defines no tests.", file=sys.stderr)
        return 1

    print("=" * 50)
    print("TESTIO - Practice Mode")
    print("=" * 50)
    print(f"Problem: {config_path.stem}")
    print(f"Test cases: {len(suite.tests)}")
    total_points = sum(test.weight for test in suite.tests)
    weighted = total_points != len(suite.tests)
    if weighted:
        print(f"Total points: {total_points}")
    print()

    # Show test case information
    print("Available test cases:")
    for i, test in enumerate(suite.tests, 1):
        points = f", {point_label(test.weight)}" if weighted else ""
        print(
            f"  Test {i}: {len(as_input_lines(test.input))} input(s), {test.timeout}s timeout{points}"
        )

    print()
    print("To test your solution, use:")
    print(f"  testio student test <your_file> {shlex.quote(str(config_path))}")
    print()
    print("Tips:")
    print("  - Use '--show-expected' to see expected output when tests fail")
    print("  - Use '--verbose' for detailed output on all tests")

    return 0
