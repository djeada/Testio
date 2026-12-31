"""
Defines Python representations of the JSON configuration files.
"""

from dataclasses import dataclass
from typing import List, Union

from testio.core.execution.checker import Checker

MAX_WEIGHT = 10_000


@dataclass
class TestData:
    """
    Represents a single test case.
    """

    input: Union[str, List[str]]
    output: Union[str, List[str]]
    timeout: float
    use_regex: bool = False
    interleaved: bool = False
    unordered: bool = False
    ignore_whitespace: bool = False
    float_tolerance: float | None = None
    weight: int = 1


@dataclass
class TestSuiteConfig:
    """
    Complete test suite configuration.
    Consists of a multiple test cases.

    For backward compatibility:
    - If only 'command' is provided, it's used as the run command (legacy behavior)
    - If 'run_command' is provided, it takes precedence over 'command'
    - If 'compile_command' is provided, compilation is performed before running tests
    """

    command: str
    path: str
    tests: List[TestData]
    compile_command: str = ""
    run_command: str = ""
    checker: Checker | None = None
