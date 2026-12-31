"""
Data classes for execution module.
"""

import logging
from dataclasses import dataclass, field
from enum import Enum, auto
from pathlib import Path
from typing import Dict, List, Optional, Union

from testio.core.config_parser.data import TestSuiteConfig
from testio.core.execution.checker import Checker
from testio.core.execution.command_utils import build_run_command

logger = logging.getLogger(__name__)


@dataclass
class ExecutionManagerInputData:
    """
    Input data for ExecutionManager.
    """

    command: str = ""
    input: List[str] = field(default_factory=list)
    output: List[str] = field(default_factory=list)
    timeout: float = 0
    use_regex: bool = False
    interleaved: bool = False
    unordered: bool = False
    # Set when the program could not be built; the test then fails with this
    # message instead of silently disappearing from the results.
    compile_error: str = ""
    # Working directory for the program under test; empty means the caller's
    # cwd. The server sets a throw-away per-request directory here.
    cwd: str = ""
    # Go binaries reserve large virtual address ranges even for small programs.
    limit_address_space: bool = True
    ignore_whitespace: bool = False
    float_tolerance: float | None = None
    weight: int = 1
    submission_file: str = ""
    checker: Checker | None = None


@dataclass
class ExecutionInputData:
    """
    Input data for Runner.
    """

    command: str = ""
    input: str = ""
    timeout: float = 0
    cwd: str = ""
    limit_address_space: bool = True
    submission_file: str = ""


@dataclass
class ExecutionOutputData:
    """
    Output data from Runner.
    """

    stdout: str = ""
    stderr: str = ""
    timeout: bool = False
    # None means "unknown" (e.g. data built by hand); the comparator then
    # falls back to treating any stderr output as an execution error.
    returncode: Optional[int] = None
    output_truncated: bool = False


def as_lines(value: Union[str, List[str], None]) -> List[str]:
    """Normalise a config input/output value to a list of lines.

    A plain string is one block of text, so it is split on newlines rather
    than being iterated character by character.
    """
    if value is None:
        return []
    if isinstance(value, str):
        return value.split("\n") if value else []
    return [str(item) for item in value]


def as_input_lines(value: Union[str, List[str], None]) -> List[str]:
    """Split stdin into lines, counting a final newline as a terminator.

    An empty string means EOF. A single newline, like [""], is one blank line.
    Array elements are already individual lines, including any final blanks.
    """
    if isinstance(value, str) and value:
        return value.removesuffix("\n").split("\n")
    return as_lines(value)


@dataclass
class ComparisonInputData:
    """
    Input data for OutputComparator.
    """

    input: str = ""
    expected_output: str = ""
    execution_output: ExecutionOutputData = field(default_factory=ExecutionOutputData)
    use_regex: bool = False
    unordered: bool = False
    ignore_whitespace: bool = False
    float_tolerance: float | None = None
    checker: Checker | None = None
    timeout: float = 0


class ComparisonResult(Enum):
    """
    Possible results of the comparison.
    """

    MATCH = auto()
    MISMATCH = auto()
    EXECUTION_ERROR = auto()
    TIMEOUT = auto()
    PARTIAL = auto()


@dataclass
class ComparisonOutputData:
    """
    Output data from OutputComparator.
    """

    input: str = ""
    expected_output: str = ""
    output: str = ""
    error: str = ""
    result: ComparisonResult = ComparisonResult.MISMATCH
    weight: int = 1
    credit: float | None = None
    message: str | None = None

    def checker_fields(self) -> dict[str, str | float]:
        if self.credit is None:
            return {}
        return {
            "credit": self.credit,
            **({"message": self.message} if self.message is not None else {}),
        }

    def to_dict(self) -> Dict[str, Union[str, int, float]]:
        """
        Converts the object to a dictionary.
        :return: A dictionary representation of the object.
        """
        return {
            "input": self.input,
            "expected_output": self.expected_output,
            "output": self.output,
            "error": self.error,
            "result_name": self.result.name,
            "result": str(self.result),
            **({"weight": self.weight} if self.weight != 1 else {}),
            **self.checker_fields(),
        }


class ExecutionManagerFactory:
    @staticmethod
    def _compile_if_needed(
        test_suite_config: TestSuiteConfig,
        file_path: str,
        output_dir: Optional[str] = None,
    ) -> str:
        """
        Compiles the source file if compile_command is provided.

        :param test_suite_config: The TestSuiteConfig object containing compilation command
        :param file_path: Path to the source file
        :return: Path to the compiled executable or original path if no compilation
        :raises CompilationError: If compilation fails
        """
        if not test_suite_config.compile_command:
            return file_path

        from .compiler import Compiler

        compiler = Compiler()
        compiled_path = compiler.compile(
            test_suite_config.compile_command, file_path, output_dir=output_dir
        )
        return compiled_path if compiled_path else file_path

    @staticmethod
    def _compile_or_error(
        test_suite_config: TestSuiteConfig,
        file_path: str,
        output_dir: Optional[str] = None,
    ) -> "tuple[str, str]":
        from .compiler import CompilationError

        try:
            return (
                ExecutionManagerFactory._compile_if_needed(
                    test_suite_config, file_path, output_dir
                ),
                "",
            )
        except CompilationError as e:
            logger.info("Compilation failed for %s: %s", file_path, e)
            message = e.stderr.strip() or str(e)
            return file_path, f"Compilation failed:\n{message}"

    @staticmethod
    def _process_files(
        test_suite_config: TestSuiteConfig,
        path: str,
        *,
        config_file: Optional[Path] = None,
    ) -> Dict[str, List[ExecutionManagerInputData]]:
        """
        Process files by compiling (if needed) and creating execution manager data.
        Hidden files inside a directory are skipped.

        :param test_suite_config: The TestSuiteConfig object
        :param path: Path to file or directory to process
        :param config_file: Skip the suite itself when grading its directory
        :return: Dictionary mapping file paths to execution manager data lists
        """
        checker = test_suite_config.checker
        if Path(path).is_dir():
            file_data_dict = {}
            for file in sorted(Path(path).glob("*")):
                if file.name.startswith("."):
                    continue
                if file.is_file() and not (
                    (config_file and file.samefile(config_file))
                    or (checker and file.samefile(checker.path))
                ):
                    file_data_dict[str(file)] = ExecutionManagerFactory.build_for_file(
                        test_suite_config, str(file)
                    )
            return file_data_dict

        if not Path(path).is_file() or (checker and Path(path).samefile(checker.path)):
            return {}
        return {path: ExecutionManagerFactory.build_for_file(test_suite_config, path)}

    @staticmethod
    def build_for_file(
        test_suite_config: TestSuiteConfig,
        file_path: str,
        output_dir: Optional[str] = None,
    ) -> List[ExecutionManagerInputData]:
        """
        Compile ``file_path`` if the config requires it and build its test data.

        A compilation failure does not raise: every returned test carries the
        compiler message in ``compile_error`` and will be reported as failed.

        :param output_dir: Where compiled artifacts go (default: a private
            temporary directory removed at interpreter exit).
        """
        runnable_path, compile_error = ExecutionManagerFactory._compile_or_error(
            test_suite_config, file_path, output_dir
        )
        data_list = ExecutionManagerFactory.create_execution_manager_data(
            test_suite_config, runnable_path
        )
        for data in data_list:
            data.compile_error = compile_error
        return data_list

    @staticmethod
    def create_execution_manager_data(
        test_suite_config: TestSuiteConfig,
        path: str,
    ) -> List[ExecutionManagerInputData]:
        """
        Helper function that creates a list of ExecutionManagerInputData objects
        based on the provided TestSuiteConfig object and the path to the file
        being tested.
        """
        # Determine the command to use for running tests
        # Priority: run_command > command (for backward compatibility)
        if test_suite_config.run_command:
            # Use run_command if explicitly provided
            command = build_run_command(test_suite_config.run_command, path)
        elif test_suite_config.command:
            # Fall back to command for backward compatibility
            command = build_run_command(test_suite_config.command, path)
        else:
            # If neither is provided, just use the path (for compiled executables)
            command = build_run_command("", path)

        # Go executables reserve far more virtual address space than they use.
        # Keep CPU, wall-clock and output limits, but omit RLIMIT_AS for Go.
        limit_address_space = (
            not test_suite_config.compile_command
            or Path(test_suite_config.compile_command.split()[0]).name.lower() != "go"
        )

        execution_manager_data_list = []
        for test_data in test_suite_config.tests:
            execution_manager_data = ExecutionManagerInputData(
                command=command,
                submission_file=str(path),
                checker=test_suite_config.checker,
                input=as_input_lines(test_data.input),
                output=as_lines(test_data.output),
                timeout=test_data.timeout,
                weight=test_data.weight,
                use_regex=test_data.use_regex,
                interleaved=test_data.interleaved,
                unordered=test_data.unordered,
                ignore_whitespace=test_data.ignore_whitespace,
                float_tolerance=test_data.float_tolerance,
                limit_address_space=limit_address_space,
            )
            execution_manager_data_list.append(execution_manager_data)
        return execution_manager_data_list

    @staticmethod
    def from_test_suite_config_local(
        test_suite_config: TestSuiteConfig, config_path: str
    ) -> Dict[str, List[ExecutionManagerInputData]]:
        """
        Creates a dictionary where the keys are paths to the tested files and the
        values are lists of ExecutionManagerInputData objects.

        :param test_suite_config: The TestSuiteConfig object.
        :param config_path: The path to the configuration file.
        :return: A dictionary where the keys are paths to the tested files and the
                values are lists of ExecutionManagerInputData objects.
        """
        path_obj = Path(test_suite_config.path)
        path = (
            str(Path(config_path).parent / path_obj)
            if not path_obj.is_absolute()
            else str(path_obj)
        )

        return ExecutionManagerFactory._process_files(
            test_suite_config, path, config_file=Path(config_path)
        )

    @staticmethod
    def from_test_suite_config_server(
        test_suite_config: TestSuiteConfig,
    ) -> Dict[str, List[ExecutionManagerInputData]]:
        """
        Creates a dictionary where the keys are paths to the tested files and the
        values are lists of ExecutionManagerInputData objects.

        :param test_suite_config: The TestSuiteConfig object.
        :return: A dictionary where the keys are paths to the tested files and the
                values are lists of ExecutionManagerInputData objects.
        """
        path_obj = Path(test_suite_config.path)
        path = (
            str(Path.cwd() / path_obj) if not path_obj.is_absolute() else str(path_obj)
        )
        return ExecutionManagerFactory._process_files(test_suite_config, path)
