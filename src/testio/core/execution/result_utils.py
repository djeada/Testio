"""Utilities for interpreting test result data."""

from collections.abc import Iterable
from dataclasses import dataclass
from fractions import Fraction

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
    """Keep point totals separate from pass counts and rounded scores."""

    earned_points: int | float
    total_points: int

    @classmethod
    def from_results(cls, results: Iterable[ComparisonOutputData]) -> "Grade":
        return cls._tally(
            (r.weight, 1 if r.result == ComparisonResult.MATCH else r.credit or 0)
            for r in results
        )

    @classmethod
    def from_stored(cls, results: Iterable[dict]) -> "Grade":
        """Read a saved submission, including results predating weights."""
        return cls._tally(
            (
                int(r.get("weight", 1)),
                r["credit"] if r.get("credit") is not None else result_passed(r),
            )
            for r in results
        )

    @classmethod
    def _tally(cls, cases: Iterable[tuple[int, float]]) -> "Grade":
        earned: int | Fraction = 0
        total = 0
        for weight, credit in cases:
            total += weight
            # Sum the reported decimal values exactly, in any order.
            earned += weight * (
                Fraction(str(credit)) if isinstance(credit, float) else credit
            )
        return cls(int(earned) if earned.denominator == 1 else float(earned), total)

    @property
    def score(self) -> float:
        if not self.total_points:
            return 0.0
        if isinstance(self.earned_points, float):
            return float(
                round(Fraction(str(self.earned_points)) * 100 / self.total_points, 2)
            )
        return round(self.earned_points / self.total_points * 100, 2)

    def points(self) -> dict[str, int | float]:
        return {"earned_points": self.earned_points, "total_points": self.total_points}

    def to_dict(self) -> dict[str, int | float]:
        return {**self.points(), "score": self.score}
