"""Run a teacher's checker separately from the program under test."""

import json
import os
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from math import nextafter
from pathlib import Path
from subprocess import SubprocessError
from tempfile import TemporaryDirectory

from .command_utils import split_checker_command
from .process import run_process


class CheckerError(Exception):
    """A broken suite must stop grading, even across the CLI worker pool."""


def _invalid_constant(value: str) -> None:
    raise ValueError(f"Invalid JSON number: {value}")


def parse_verdict(stdout: str) -> tuple[float, str | None]:
    """Require a single JSON object. Check the range before rounding to float."""
    try:
        result = json.loads(
            stdout, parse_float=Decimal, parse_constant=_invalid_constant
        )
    except (ValueError, RecursionError, InvalidOperation) as exc:
        raise CheckerError(f"invalid JSON: {exc}") from exc
    if not isinstance(result, dict):
        raise CheckerError("expected one JSON object")
    if "credit" not in result:
        raise CheckerError("missing credit")
    credit = result["credit"]
    if (
        isinstance(credit, bool)
        or not isinstance(credit, (int, Decimal))
        or not 0 <= credit <= 1
    ):
        raise CheckerError("credit must be a finite number from 0 to 1")
    if "message" in result and not isinstance(result["message"], str):
        raise CheckerError("message must be a string")
    if credit in (0, 1):
        return int(credit), result.get("message")
    # Even a decimal closer to an endpoint than float can represent is partial.
    fraction = min(nextafter(1, 0), max(nextafter(0, 1), float(credit)))
    return fraction, result.get("message")


@dataclass(frozen=True)
class Checker:
    """Snapshot the suite file before any submission is built or run."""

    path: Path
    interpreter: str
    source: bytes = field(repr=False)

    @classmethod
    def load(cls, command: str, suite_dir: Path) -> "Checker":
        interpreter, filename = split_checker_command(command)
        try:
            root = suite_dir.resolve()
            path = root / filename
            if path.resolve() != path:
                raise ValueError(f"Checker path '{filename}' must not use symlinks")
            if not path.is_file():
                raise ValueError(f"Checker file '{filename}' not found in the suite")
            if not interpreter and not os.access(path, os.X_OK):
                raise ValueError(f"Checker file '{filename}' is not executable")
            return cls(path, interpreter, path.read_bytes())
        except (OSError, RuntimeError) as exc:
            raise ValueError(f"Cannot read checker '{filename}': {exc}") from exc

    def run(
        self, test_input: str, expected: str, actual: str, timeout: float
    ) -> tuple[float, str | None]:
        try:
            with TemporaryDirectory(prefix="testio-checker-") as directory:
                work = Path(directory).resolve()
                program = work / ("checker" + self.path.suffix)
                program.write_bytes(self.source)
                argv = [self.interpreter] if self.interpreter else []
                if not self.interpreter:
                    program.chmod(0o700)
                argv.append(str(program))
                for name, text in (
                    ("input", test_input),
                    ("expected", expected),
                    ("actual", actual),
                ):
                    path = work / name
                    path.write_text(text, encoding="utf-8")
                    argv.append(str(path))
                result = run_process(
                    argv, timeout=timeout, cwd=str(work), strict_stdout=True
                )
        except UnicodeDecodeError as exc:
            raise CheckerError("stdout is not valid UTF-8") from exc
        except (OSError, ValueError, SubprocessError) as exc:
            raise CheckerError(f"could not run checker: {exc}") from exc

        if result.timed_out:
            raise CheckerError(f"timed out after {timeout:g} seconds")
        if result.output_truncated:
            raise CheckerError("output limit exceeded")
        if result.returncode != 0:
            reason = f"exited with status {result.returncode}"
            if result.stderr.strip():
                reason += f": {result.stderr.strip()}"
            raise CheckerError(reason)
        return parse_verdict(result.stdout)
