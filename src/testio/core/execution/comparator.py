"""
Implementation of the OutputComparator class.
"""

import re
import signal
from decimal import ROUND_UP, Decimal, DecimalException, localcontext

from .data import (
    ComparisonInputData,
    ComparisonOutputData,
    ComparisonResult,
    ExecutionOutputData,
)
from .runner import with_trailing_newline

_DECIMAL = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


class OutputComparator:
    """
    Used to compare the actual output of a program with the expected output.
    Saves the result of the comparison in a ComparisonOutputData object.
    """

    def compare(
        self, comparison_input_data: ComparisonInputData
    ) -> ComparisonOutputData:
        """
        Compares the actual output of a program with the expected output.

        :param comparison_input_data: The data to compare.
        :return: The result of the comparison.
        """

        output_data = ComparisonOutputData(
            input=comparison_input_data.input,
            expected_output=comparison_input_data.expected_output,
            output=comparison_input_data.execution_output.stdout,
            error=comparison_input_data.execution_output.stderr,
            result=ComparisonResult.MISMATCH,
        )

        if comparison_input_data.execution_output.timeout:
            output_data.result = ComparisonResult.TIMEOUT
            return output_data

        if self._is_execution_error(comparison_input_data.execution_output):
            output_data.result = ComparisonResult.EXECUTION_ERROR
            if not output_data.error:
                output_data.error = self._describe_exit(
                    comparison_input_data.execution_output.returncode
                )
            return output_data

        if comparison_input_data.checker:
            output_data.credit, output_data.message = comparison_input_data.checker.run(
                with_trailing_newline(output_data.input),
                output_data.expected_output,
                output_data.output,
                comparison_input_data.timeout,
            )
            if output_data.credit == 1:
                output_data.result = ComparisonResult.MATCH
            elif output_data.credit > 0:
                output_data.result = ComparisonResult.PARTIAL
        elif self._matches(comparison_input_data):
            output_data.result = ComparisonResult.MATCH
        return output_data

    def _matches(self, data: ComparisonInputData) -> bool:
        expected = data.expected_output
        actual = data.execution_output.stdout
        if data.unordered:
            return self._compare_unordered(expected, actual)
        if data.use_regex:
            try:
                return re.fullmatch(expected, actual) is not None
            except (re.error, OverflowError, RecursionError, ValueError):
                return False
        if data.float_tolerance is not None:
            return self._compare_numeric(expected, actual, data.float_tolerance)
        if data.ignore_whitespace:
            return expected.split() == actual.split()
        return expected == actual

    @staticmethod
    def _compare_numeric(expected: str, actual: str, tolerance: float) -> bool:
        """Compare ordered tokens, allowing absolute error only on decimal numbers."""
        left, right = expected.split(), actual.split()
        if len(left) != len(right):
            return False

        # Use decimal arithmetic so 1.1 - 1.0 is within 0.1. Rounding away
        # from zero at the limit's precision also keeps a difference just
        # above the limit from rounding down to a passing result.
        # The comparator is also used directly with previously prepared cases.
        if isinstance(tolerance, bool) or not isinstance(tolerance, (int, float)):
            return False
        limit = Decimal(tolerance if isinstance(tolerance, int) else str(tolerance))
        if not limit.is_finite() or limit < 0:
            return False
        with localcontext() as context:
            context.prec = len(limit.as_tuple().digits)
            context.rounding = ROUND_UP
            for a, b in zip(left, right):
                if a == b:
                    continue
                if not (_DECIMAL.fullmatch(a) and _DECIMAL.fullmatch(b)):
                    return False
                try:
                    if abs(Decimal(a) - Decimal(b)) > limit:
                        return False
                except DecimalException:
                    # An exponent outside Decimal's supported range is a mismatch.
                    return False
        return True

    @staticmethod
    def _is_execution_error(execution_output: ExecutionOutputData) -> bool:
        if execution_output.output_truncated:
            return True
        if execution_output.returncode is None:
            # Exit status unknown: fall back to the legacy stderr heuristic.
            return bool(execution_output.stderr)
        # Warnings on stderr are fine; a non-zero exit (or a signal) is not.
        return execution_output.returncode != 0

    @staticmethod
    def _describe_exit(returncode: "int | None") -> str:
        if returncode is not None and returncode < 0:
            try:
                name = signal.Signals(-returncode).name
            except ValueError:
                name = f"signal {-returncode}"
            return f"Program was terminated by {name}."
        return f"Program exited with status {returncode}."

    def _compare_unordered(self, expected: str, actual: str) -> bool:
        """Compare output lines as a multiset (order-independent, duplicate-aware).

        Returns True if the actual output contains exactly the same lines as
        the expected output, regardless of order but respecting duplicates.
        """
        from collections import Counter

        expected_lines = [line for line in expected.splitlines() if line.strip()]
        actual_lines = [line for line in actual.splitlines() if line.strip()]
        return Counter(expected_lines) == Counter(actual_lines)
