"""Check test configurations without running any programs."""

import argparse
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

from testio.core.config_parser.parsers import (
    DEFAULT_TIMEOUT_SECONDS,
    validate_config_data,
)
from testio.core.execution.checker import Checker
from testio.core.execution.data import as_input_lines, as_lines


def add_parser(subparsers: argparse._SubParsersAction) -> None:
    """Add the validate command parser to the subparsers."""
    parser = subparsers.add_parser(
        "validate",
        help="Validate configuration files and test cases",
        description="Validate JSON configuration files for correctness and completeness.",
    )
    parser.add_argument(
        "config_files",
        type=str,
        nargs="+",
        help="Path(s) to the JSON config file(s) to validate",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Enable strict validation (check for best practices)",
    )
    parser.add_argument(
        "--fix",
        action="store_true",
        help="Normalize valid files in place by converting text to line arrays and adding missing timeouts",
    )
    parser.set_defaults(func=execute)


def validate_config(
    config_path: Path, strict: bool = False, *, fix: bool = False
) -> dict[str, Any]:
    """Validate a file, optionally normalizing the same data that was checked."""
    result = {
        "file": str(config_path),
        "valid": False,
        "fixed": False,
        "errors": [],
        "warnings": [],
        "info": [],
    }
    errors = result["errors"]
    warnings = result["warnings"]
    info = result["info"]

    if config_path.suffix.lower() != ".json":
        warnings.append("File does not have .json extension")

    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        errors.append(f"File not found: {config_path}")
        return result
    except (ValueError, RecursionError) as exc:
        errors.append(f"Invalid JSON: {exc}")
        return result
    except OSError as exc:
        errors.append(f"Error reading file: {exc}")
        return result

    # Only inspect paths and individual cases after the runner's structural checks.
    errors.extend(validate_config_data(data))
    if errors:
        return result

    tests = data["tests"]
    if not tests:
        errors.append("No test cases defined - add at least one test")
        return result

    if data.get("checker") is not None:
        try:
            Checker.load(data["checker"], config_path.parent)
        except ValueError as exc:
            errors.append(str(exc))
            return result

    target = config_path.parent / data["path"]
    try:
        if not target.exists():
            warnings.append(
                f"Target path '{data['path']}' not found relative to config file"
            )
    except OSError as exc:
        warnings.append(f"Could not check target path: {exc}")

    if strict:
        if data.get("command") and data.get("run_command"):
            warnings.append(
                "Both 'command' and 'run_command' specified. 'run_command' takes precedence"
            )
        for index, test in enumerate(tests, 1):
            warnings.extend(validate_test_case(test, index, strict)["warnings"])

    info.append(f"Tests defined: {len(tests)}")
    total_points = sum(int(t.get("weight", 1)) for t in tests)
    if total_points != len(tests):
        info.append(f"Total points: {total_points}")
    if data.get("compile_command"):
        info.append("Uses compilation")
    if any(t.get("interleaved") for t in tests):
        info.append("Uses interleaved I/O testing")
    if any(t.get("unordered") for t in tests):
        info.append("Uses unordered output matching")
    if any(t.get("use_regex") for t in tests):
        info.append("Uses regex matching")
    if any(t.get("ignore_whitespace") for t in tests):
        info.append("Uses whitespace-insensitive matching")
    if any(t.get("float_tolerance") is not None for t in tests):
        info.append("Uses numeric matching with absolute tolerance")

    if fix:
        if _normalize_tests(tests):
            try:
                _save_config(config_path, data)
            except (OSError, ValueError, RecursionError) as exc:
                errors.append(f"Could not normalize configuration: {exc}")
                return result
            result["fixed"] = True
            info.append("Normalized input, output and timeout fields in place.")
        else:
            info.append("Already normalized. No changes made.")

    result["valid"] = True
    return result


def validate_test_case(
    test: dict[str, Any], index: int, strict: bool
) -> dict[str, list[str]]:
    """Return best-practice warnings for a structurally valid test case."""
    warnings = []
    if strict:
        if test.get("interleaved") and len(as_lines(test["output"])) < len(
            as_input_lines(test["input"])
        ):
            warnings.append(
                f"Test {index}: Interleaved test has fewer outputs than inputs"
            )
        timeout = test.get("timeout", DEFAULT_TIMEOUT_SECONDS)
        if timeout > 60:
            warnings.append(
                f"Test {index}: Long timeout ({timeout}s) may indicate inefficient test"
            )
        if timeout < 1:
            warnings.append(
                f"Test {index}: Very short timeout may cause false negatives"
            )

    return {"errors": [], "warnings": warnings}


def _normalize_tests(tests: list[dict[str, Any]]) -> bool:
    """Match execution's handling of empty strings, whitespace and blank lines."""
    modified = False
    for test in tests:
        for field, convert in (("input", as_input_lines), ("output", as_lines)):
            if isinstance(test[field], str):
                test[field] = convert(test[field])
                modified = True
        if "timeout" not in test:
            test["timeout"] = DEFAULT_TIMEOUT_SECONDS
            modified = True
    return modified


def _save_config(config_path: Path, data: dict[str, Any]) -> None:
    """Replace the target only once the entire normalized file is on disk."""
    target = config_path.resolve(strict=True)
    mode = target.stat().st_mode & 0o777
    temporary = NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=target.parent, delete=False
    )
    staged = Path(temporary.name)
    try:
        with temporary:
            json.dump(data, temporary, indent=4, allow_nan=False)
            temporary.write("\n")
        staged.chmod(mode)
        staged.replace(target)
    finally:
        staged.unlink(missing_ok=True)


def fix_config(config_path: Path) -> bool:
    """Normalize a valid configuration and return whether the file changed."""
    return validate_config(config_path, fix=True)["fixed"]


def execute(args: argparse.Namespace) -> int:
    """Validate each requested file, reporting all failures before exiting."""
    all_valid = True

    for config_file in args.config_files:
        result = validate_config(Path(config_file), args.strict, fix=args.fix)

        print(f"\n{'='*60}")
        print(f"Validating: {result['file']}")
        print(f"{'='*60}")

        if result["valid"]:
            print("✓ Configuration is valid")
        else:
            print("✗ Configuration has errors")
            all_valid = False

        for error in result["errors"]:
            print(f"  ERROR: {error}")
        for warning in result["warnings"]:
            print(f"  WARNING: {warning}")
        for info in result["info"]:
            print(f"  INFO: {info}")

    print(f"\n{'='*60}")
    if all_valid:
        print("All configurations are valid!")
        return 0
    print("Some configurations have errors.")
    return 1
