"""Utilities for interpreting test result data."""

from collections.abc import Iterable
from dataclasses import dataclass

from testio.core.execution.data import ComparisonOutputData, ComparisonResult


def result_passed(result: dict) -> bool:
    """Return True if the result dict represents a passing (MATCH) test.

    Checks the stable ``result_name`` field first, falling back to the
    legacy ``str(Enum)`` representation for backward compatibility.
    """
    return (
        result.get("result_name") == "MATCH"
        or result.get("result") == "ComparisonResult.MATCH"
    )


@dataclass(frozen=True)
class Grade:
    """Keep exact point totals separate from pass counts and rounded scores."""

    earned_points: int
    total_points: int

    @classmethod
    def from_results(cls, results: Iterable[ComparisonOutputData]) -> "Grade":
        return cls._tally(
            (r.weight, r.result == ComparisonResult.MATCH) for r in results
        )

    @classmethod
    def from_stored(cls, results: Iterable[dict]) -> "Grade":
        """Read a saved submission, including results predating weights."""
        return cls._tally((r.get("weight", 1), result_passed(r)) for r in results)

    @classmethod
    def _tally(cls, cases: Iterable[tuple[int, bool]]) -> "Grade":
        earned = total = 0
        for weight, passed in cases:
            total += weight
            if passed:
                earned += weight
        return cls(earned, total)

    @property
    def score(self) -> float:
        if not self.total_points:
            return 0.0
        return round(self.earned_points / self.total_points * 100, 2)

    def points(self) -> dict[str, int]:
        return {"earned_points": self.earned_points, "total_points": self.total_points}

    def to_dict(self) -> dict[str, int | float]:
        return {**self.points(), "score": self.score}
