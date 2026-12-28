"""Prevent CLI outputs from overwriting inputs or one another."""

import sys
from collections.abc import Iterable
from pathlib import Path


def _identity(path: Path) -> Path | tuple[int, int]:
    """Detect aliases, including hard links and destinations not yet created."""
    try:
        info = path.stat()
    except FileNotFoundError:
        return path.resolve()
    return info.st_dev, info.st_ino


def check_output_paths(outputs: Iterable[Path], inputs: Iterable[Path]) -> bool:
    """Check all destinations before writing the first file."""
    targets = {}
    try:
        for path in outputs:
            if path.is_dir():
                raise ValueError(f"Output '{path}' is a directory.")
            if not path.parent.is_dir():
                raise ValueError(
                    f"Output parent '{path.parent}' is not an existing directory."
                )
            key = _identity(path)
            if key in targets:
                raise ValueError(f"Multiple outputs would write to '{path}'.")
            targets[key] = path
        for path in inputs:
            target = targets.get(_identity(path))
            if target:
                raise ValueError(f"Output '{target}' would overwrite input '{path}'.")
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"Error: {exc} Choose a different output path.", file=sys.stderr)
        return False
    return True
