"""
Batch command module - test multiple student submissions.
Teachers can use this to grade homework assignments in batch.
"""

import argparse
import csv
import html as html_lib
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from fractions import Fraction
from pathlib import Path
from typing import Any, Dict, List, Tuple

from testio.apps.cli.commands.run import process_file
from testio.apps.cli.output_paths import check_output_paths
from testio.apps.cli.result_renderer import score_text
from testio.core.config_parser.parsers import ConfigParser
from testio.core.execution.checker import CheckerError
from testio.core.execution.data import (
    ComparisonResult,
    ExecutionManagerFactory,
    ExecutionManagerInputData,
)
from testio.core.execution.result_utils import Grade


def add_parser(subparsers: argparse._SubParsersAction) -> None:
    """Add the batch command parser to the subparsers."""
    parser = subparsers.add_parser(
        "batch",
        help="Test multiple student submissions in batch",
        description="Grade multiple student program submissions against test cases.",
    )
    parser.add_argument(
        "config_file",
        type=str,
        help="Path to the JSON config file with test cases",
    )
    parser.add_argument(
        "submissions",
        type=str,
        nargs="+",
        help="Path(s) to student submission files or directories",
    )
    parser.add_argument(
        "--output",
        "-o",
        type=str,
        help="Output file path for the report",
    )
    parser.add_argument(
        "--format",
        "-f",
        type=str,
        choices=["json", "csv", "text", "html"],
        default="text",
        help="Report output format (default: text)",
    )
    parser.add_argument(
        "--quiet",
        "-q",
        action="store_true",
        help="Suppress detailed output during testing",
    )
    parser.add_argument(
        "--parallel",
        "-p",
        type=int,
        default=None,
        help="Number of parallel workers (default: auto)",
    )
    parser.set_defaults(func=execute)


def process_submission(
    args: Tuple[str, str, List[ExecutionManagerInputData]],
) -> Dict[str, Any]:
    """
    Process a single student submission.

    :param args: Tuple of (student_name, file_path, execution_data)
    :return: Dictionary with student results.
    """
    student_name, file_path, execution_data = args
    _, results, total_tests, passed_tests, _ = process_file((file_path, execution_data))

    return {
        "student_name": student_name,
        "file_path": file_path,
        "total_tests": total_tests,
        "passed_tests": passed_tests,
        "failed_tests": total_tests - passed_tests,
        **Grade.from_results(results).to_dict(),
        "test_results": [
            {
                "input": r.input,
                "expected_output": r.expected_output,
                "actual_output": r.output,
                "error": r.error,
                "passed": r.result == ComparisonResult.MATCH,
                "result_type": str(r.result),
                **({"weight": r.weight} if r.weight != 1 else {}),
                **r.checker_fields(),
            }
            for r in results
        ],
    }


def collect_submissions(
    paths: List[str], config_path: Path | None = None, checker_path: Path | None = None
) -> List[Tuple[str, str]]:
    """
    Collect all submission files from given paths.

    :param paths: List of file or directory paths.
    :return: List of (student_name, file_path) tuples.
    """
    submissions = []
    seen = set()

    for path_str in paths:
        path = Path(path_str)
        if path.is_file():
            files = [path]
        elif path.is_dir():
            files = [
                f for f in path.iterdir() if f.is_file() and not f.name.startswith(".")
            ]
        else:
            print(f"Warning: Path not found: {path}", file=sys.stderr)
            continue
        for file in files:
            resolved = file.resolve()
            if resolved not in seen and not (
                (config_path and file.samefile(config_path))
                or (checker_path and file.samefile(checker_path))
            ):
                submissions.append((file.stem, str(file)))
                seen.add(resolved)

    return sorted(submissions, key=lambda x: x[0])


def _show_points(results: List[Dict[str, Any]]) -> bool:
    """Show points when test counts alone don't describe the grade."""
    return any(
        r.get("total_points", r["total_tests"]) != r["total_tests"]
        or r.get("earned_points", r["passed_tests"]) != r["passed_tests"]
        for r in results
    )


def generate_text_report(results: List[Dict[str, Any]], summary: Dict[str, Any]) -> str:
    """Generate a text format report."""
    weighted = _show_points(results)
    width = 86 if weighted else 70
    lines = []
    lines.append("=" * width)
    lines.append("BATCH TEST RESULTS")
    lines.append("=" * width)
    lines.append(f"Generated: {summary['generated_at']}")
    lines.append(f"Config: {summary['config_file']}")
    lines.append("")

    # Summary table
    lines.append("-" * width)
    header = f"{'Student':<30} {'Score':>10} {'Passed':>10} {'Failed':>10}"
    lines.append(header + (f" {'Points':>15}" if weighted else ""))
    lines.append("-" * width)

    for result in results:
        row = (
            f"{result['student_name']:<30} "
            f"{score_text(result['score'], weighted):>10} "
            f"{result['passed_tests']:>10} "
            f"{result['failed_tests']:>10}"
        )
        if weighted:
            points = f"{result['earned_points']}/{result['total_points']}"
            row += f" {points:>15}"
        lines.append(row)

    lines.append("-" * width)
    lines.append("")
    lines.append("SUMMARY")
    lines.append(f"  Total students: {summary['total_students']}")
    lines.append(f"  Average score: {summary['average_score']:.2f}%")
    lines.append(f"  Highest score: {summary['highest_score']:.2f}%")
    lines.append(f"  Lowest score: {summary['lowest_score']:.2f}%")
    lines.append(f"  Pass rate (>= 60%): {summary['pass_rate']:.2f}%")
    lines.append("=" * width)

    return "\n".join(lines)


def generate_csv_report(results: List[Dict[str, Any]], summary: Dict[str, Any]) -> str:
    """Generate a CSV format report."""
    import io

    output = io.StringIO()
    writer = csv.writer(output)
    weighted = _show_points(results)
    # Preserve the original numeric formatting for suites without a checker.
    precise = weighted and any(
        "credit" in case for r in results for case in r.get("test_results", ())
    )

    # Header
    header = [
        "Student Name",
        "File Path",
        "Score (%)",
        "Passed Tests",
        "Failed Tests",
        "Total Tests",
    ]
    if weighted:
        header.extend(["Earned Points", "Total Points"])
    writer.writerow(header)

    # Data rows
    for result in results:
        row = [
            result["student_name"],
            result["file_path"],
            f'{result["score"]:.2f}' if precise else result["score"],
            result["passed_tests"],
            result["failed_tests"],
            result["total_tests"],
        ]
        if weighted:
            row.extend([result["earned_points"], result["total_points"]])
        writer.writerow(row)

    return output.getvalue()


def generate_html_report(results: List[Dict[str, Any]], summary: Dict[str, Any]) -> str:
    """Generate an HTML format report."""
    html = """<!DOCTYPE html>
<html>
<head>
    <title>Batch Test Results</title>
    <style>
        body {{ font-family: Arial, sans-serif; margin: 20px; }}
        h1 {{ color: #333; }}
        table {{ border-collapse: collapse; width: 100%; margin-top: 20px; }}
        th, td {{ border: 1px solid #ddd; padding: 8px; text-align: left; }}
        th {{ background-color: #4CAF50; color: white; }}
        tr:nth-child(even) {{ background-color: #f2f2f2; }}
        .summary {{ margin-top: 20px; padding: 15px; background-color: #f9f9f9; border-radius: 5px; }}
        .pass {{ color: green; }}
        .fail {{ color: red; }}
        .score-high {{ background-color: #c8e6c9; }}
        .score-mid {{ background-color: #fff9c4; }}
        .score-low {{ background-color: #ffcdd2; }}
    </style>
</head>
<body>
    <h1>Batch Test Results</h1>
    <p>Generated: {generated_at}</p>
    <p>Config: {config_file}</p>
    
    <table>
        <tr>
            <th>Student</th>
            <th>Score</th>
            <th>Passed</th>
            <th>Failed</th>
            <th>Total</th>{points_header}
        </tr>
        {rows}
    </table>
    
    <div class="summary">
        <h2>Summary</h2>
        <ul>
            <li>Total students: {total_students}</li>
            <li>Average score: {average_score:.2f}%</li>
            <li>Highest score: {highest_score:.2f}%</li>
            <li>Lowest score: {lowest_score:.2f}%</li>
            <li>Pass rate (>= 60%): {pass_rate:.2f}%</li>
        </ul>
    </div>
</body>
</html>
"""

    weighted = _show_points(results)
    rows = []
    for result in results:
        points = (
            f'<td>{result["earned_points"]}/{result["total_points"]}</td>'
            if weighted
            else ""
        )
        score_class = (
            "score-high"
            if result["score"] >= 80
            else "score-mid" if result["score"] >= 60 else "score-low"
        )
        rows.append(
            f'<tr class="{score_class}">'
            f'<td>{html_lib.escape(str(result["student_name"]))}</td>'
            f'<td>{score_text(result["score"], weighted)}</td>'
            f'<td class="pass">{result["passed_tests"]}</td>'
            f'<td class="fail">{result["failed_tests"]}</td>'
            f'<td>{result["total_tests"]}</td>{points}'
            f"</tr>"
        )

    escaped_summary = {
        key: html_lib.escape(value) if isinstance(value, str) else value
        for key, value in summary.items()
    }
    return html.format(
        points_header="<th>Points</th>" if weighted else "",
        rows="\n        ".join(rows),
        **escaped_summary,
    )


def execute(args: argparse.Namespace) -> int:
    """
    Execute the batch command.

    :param args: Parsed command line arguments.
    :return: Exit code (0 for success, non-zero for failure).
    """
    config_path = Path(args.config_file)

    if not config_path.exists():
        print(f"Error: Config file '{config_path}' not found.")
        return 1

    # Parse configuration
    parser = ConfigParser()
    try:
        test_suite_config = parser.parse_from_path(config_path, allow_checker=True)
    except Exception as e:
        print(f"Error: Failed to parse config file: {e}")
        return 1

    if not test_suite_config.tests:
        print(f"Error: '{config_path}' defines no tests.", file=sys.stderr)
        return 1

    # Collect submissions
    checker = test_suite_config.checker
    submissions = collect_submissions(
        args.submissions, config_path, checker.path if checker else None
    )
    if not submissions:
        print("Error: No submission files found.")
        return 1
    inputs = [config_path, *(Path(path) for _, path in submissions)]
    if checker:
        inputs.append(checker.path)
    if args.output and not check_output_paths([Path(args.output)], inputs):
        return 1

    if not args.quiet:
        print(f"Found {len(submissions)} submissions to test.", file=sys.stderr)

    # Prepare execution data for each submission
    pool_args = []
    for student_name, file_path in submissions:
        # Compile (if configured) and create execution data for the student's file
        execution_data = ExecutionManagerFactory.build_for_file(
            test_suite_config, file_path
        )
        pool_args.append((student_name, file_path, execution_data))

    # Process submissions in parallel
    if not args.quiet:
        print("Running tests...", file=sys.stderr)

    max_workers = args.parallel
    try:
        with ProcessPoolExecutor(max_workers=max_workers) as executor:
            results = list(executor.map(process_submission, pool_args))
    except CheckerError as exc:
        print(f"{exc}. No grades issued.", file=sys.stderr)
        return 3

    # Calculate summary statistics
    scores = [r["score"] for r in results]
    passing = [r for r in results if r["score"] >= 60]
    score_sum = sum(Fraction(str(s)) for s in scores) if checker else sum(scores)

    summary = {
        "generated_at": datetime.now().isoformat(),
        "config_file": str(config_path),
        "total_students": len(results),
        "average_score": float(score_sum / len(scores)) if scores else 0,
        "highest_score": max(scores) if scores else 0,
        "lowest_score": min(scores) if scores else 0,
        "pass_rate": (len(passing) / len(results) * 100) if results else 0,
    }

    # Generate report
    if args.format == "json":
        report = json.dumps({"summary": summary, "results": results}, indent=2)
    elif args.format == "csv":
        report = generate_csv_report(results, summary)
    elif args.format == "html":
        report = generate_html_report(results, summary)
    else:  # text
        report = generate_text_report(results, summary)

    # Output report
    if args.output:
        with open(args.output, "w") as f:
            f.write(report)
        print(f"Report saved to: {args.output}")
    else:
        print(report)

    return 0
