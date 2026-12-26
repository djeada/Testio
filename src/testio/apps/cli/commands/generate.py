"""
Generate command module - interactively generate configuration files.
Teachers can use this to create test configurations easily.
"""

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from testio.apps.cli.output_paths import check_output_paths
from testio.core.config_parser.data import MAX_WEIGHT
from testio.core.config_parser.parsers import get_max_test_timeout, validate_config_data
from testio.core.config_parser.templates import LANGUAGE_TEMPLATES
from testio.core.execution.command_utils import validate_command_template


def add_parser(subparsers: argparse._SubParsersAction) -> None:
    """Add the generate command parser to the subparsers."""
    parser = subparsers.add_parser(
        "generate",
        help="Generate a configuration file interactively or from templates",
        description="Create test configuration files through interactive prompts or templates.",
    )
    parser.add_argument(
        "output",
        type=str,
        nargs="?",
        default="config.json",
        help="Output file path for the configuration (default: config.json)",
    )
    parser.add_argument(
        "--template",
        "-t",
        type=str,
        choices=list(LANGUAGE_TEMPLATES),
        default="python",
        help="Language template to use (default: python)",
    )
    parser.add_argument(
        "--non-interactive",
        "-n",
        action="store_true",
        help="Generate a template without interactive prompts",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Replace an existing configuration without prompting",
    )
    parser.add_argument(
        "--program",
        "-p",
        type=str,
        help="Path to the program to test",
    )
    parser.set_defaults(func=execute)


def prompt(message: str, default: Optional[str] = None) -> str:
    """Prompt user for input with optional default value."""
    if default:
        result = input(f"{message} [{default}]: ").strip()
        return result if result else default
    return input(f"{message}: ").strip()


def prompt_yes_no(message: str, default: bool = True) -> bool:
    """Prompt user for yes/no answer."""
    default_str = "Y/n" if default else "y/N"
    result = input(f"{message} [{default_str}]: ").strip().lower()
    if not result:
        return default
    return result in ("y", "yes", "true", "1")


def prompt_list(message: str) -> List[str]:
    """Prompt user for multiple lines of input."""
    print(f"{message} (enter empty line to finish):")
    lines = []
    while True:
        line = input("  > ")
        if not line:
            break
        lines.append(line)
    return lines


def _prompt_matching() -> Dict[str, Any]:
    """Choose one output policy so incompatible flags cannot be generated."""
    modes = {
        "exact": {},
        "unordered": {"unordered": True},
        "regex": {"use_regex": True},
        "ignore-whitespace": {"ignore_whitespace": True},
    }
    options = ", ".join([*modes, "numeric"])
    while True:
        mode = prompt(f"Output matching ({options})", "exact").lower()
        if mode in modes:
            return modes[mode]
        if mode == "numeric":
            break
        print(f"Choose one of {options}.")

    print("Numeric matching ignores whitespace between tokens.")
    while True:
        try:
            tolerance = float(prompt("Absolute tolerance", "0"))
            if math.isfinite(tolerance) and tolerance >= 0:
                return {"float_tolerance": tolerance}
        except ValueError:
            pass
        print("Enter a finite tolerance of zero or more.")


def _prompt_timeout() -> float:
    limit = get_max_test_timeout()
    while True:
        try:
            timeout = float(prompt("Timeout in seconds", str(min(10, limit))))
            if 0 < timeout <= limit:
                return timeout
        except ValueError:
            pass
        print(f"Enter a positive timeout of at most {limit:g} seconds.")


def _prompt_weight() -> int:
    while True:
        try:
            weight = int(prompt(f"Points for this test (1-{MAX_WEIGHT})", "1"))
            if 1 <= weight <= MAX_WEIGHT:
                return weight
        except ValueError:
            pass
        print(f"Enter a whole number from 1 to {MAX_WEIGHT}.")


def create_test_case_interactive() -> Dict[str, Any]:
    """Interactively create a single test case."""
    print("\n--- New Test Case ---")
    test_case: Dict[str, Any] = {
        "input": prompt_list("Enter test input"),
        "output": prompt_list("Enter expected output"),
        "timeout": _prompt_timeout(),
    }

    if prompt_yes_no("Configure advanced options?", False):
        if prompt_yes_no("Is this an interactive (interleaved I/O) test?", False):
            test_case["interleaved"] = True
        test_case.update(_prompt_matching())
        weight = _prompt_weight()
        if weight != 1:
            test_case["weight"] = weight

    return test_case


def generate_interactive(
    template_name: str, output_path: Path, program_path: Optional[str]
) -> Dict[str, Any]:
    """Generate configuration through interactive prompts."""
    template = LANGUAGE_TEMPLATES.get(template_name, LANGUAGE_TEMPLATES["python"])

    print("\n" + "=" * 50)
    print("Testio Configuration Generator")
    print("=" * 50)
    print(f"Template: {template['description']}")
    print()

    config: Dict[str, Any] = {}

    # Program path
    if program_path:
        config["path"] = program_path
    else:
        default_program = f"program{template.get('extension', '')}"
        config["path"] = prompt("Path to the program to test", default_program)

    # Language-specific configuration
    for field, label in (
        ("command", "Execution command"),
        ("run_command", "Run command"),
        ("compile_command", "Compile command"),
    ):
        if field in template:
            while True:
                try:
                    config[field] = validate_command_template(
                        prompt(label, template[field]), field
                    )
                    break
                except ValueError as exc:
                    print(exc)

    # Test cases
    config["tests"] = []
    print("\n--- Test Cases ---")
    print("Let's add some test cases.")

    while True:
        test_case = create_test_case_interactive()
        config["tests"].append(test_case)
        print(f"Test case {len(config['tests'])} added.")

        if not prompt_yes_no("Add another test case?", True):
            break

    return config


def generate_template(
    template_name: str, program_path: Optional[str]
) -> Dict[str, Any]:
    """Generate a template configuration without interactive prompts."""
    template = LANGUAGE_TEMPLATES.get(template_name, LANGUAGE_TEMPLATES["python"])

    config: Dict[str, Any] = {}

    # Set path
    if program_path:
        config["path"] = program_path
    else:
        config["path"] = f"program{template.get('extension', '.py')}"

    # Language-specific configuration
    if "command" in template:
        # A custom template still needs an editable, valid starter command.
        config["command"] = (
            template["command"] or LANGUAGE_TEMPLATES["python"]["command"]
        )
    if template.get("run_command"):
        config["run_command"] = template["run_command"]
    if template.get("compile_command"):
        config["compile_command"] = template["compile_command"]

    # Sample test cases
    limit = get_max_test_timeout()
    config["tests"] = [
        {
            "input": ["sample input"],
            "output": ["expected output"],
            "timeout": min(10, limit),
        },
        {"input": [], "output": ["Hello World"], "timeout": min(5, limit)},
    ]

    return config


def execute(args: argparse.Namespace) -> int:
    """
    Execute the generate command.

    :param args: Parsed command line arguments.
    :return: Exit code (0 for success, non-zero for failure).
    """
    output_path = Path(args.output)

    overwrite = args.force
    needs_confirmation = output_path.exists() and not overwrite

    if args.non_interactive:
        if needs_confirmation:
            print(
                f"Error: '{output_path}' already exists. Use --force to replace it.",
                file=sys.stderr,
            )
            return 1
        config = generate_template(args.template, args.program)
        print(f"Generated template configuration using '{args.template}' template.")
    else:
        try:
            if needs_confirmation:
                overwrite = prompt_yes_no(
                    f"'{output_path}' already exists. Overwrite?", False
                )
                if not overwrite:
                    print("Aborted.")
                    return 1
            config = generate_interactive(args.template, output_path, args.program)
        except KeyboardInterrupt:
            print("\nAborted.")
            return 1
        except EOFError:
            print("\nInput ended unexpectedly.")
            return 1

    errors = validate_config_data(config)
    if errors:
        print("Cannot generate configuration: " + "; ".join(errors), file=sys.stderr)
        return 1

    if not check_output_paths([output_path], [output_path.parent / config["path"]]):
        return 1
    try:
        with output_path.open("w" if overwrite else "x", encoding="utf-8") as f:
            json.dump(config, f, indent=4)
    except OSError as exc:
        print(f"Error: Could not write configuration: {exc}", file=sys.stderr)
        return 1

    print(f"\nConfiguration saved to: {output_path}")
    print(f"Tests defined: {len(config['tests'])}")
    print("\nYou can now run tests with:")
    print(f"  testio run {output_path}")

    return 0
