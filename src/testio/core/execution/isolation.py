"""Optional, fail-closed isolation for single-file Python submissions."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from typing import Sequence

_WORK = "/work/testio-run-private"


def enabled() -> bool:
    backend = os.getenv("TESTIO_ISOLATION", "none")
    if backend not in ("none", "bubblewrap"):
        raise OSError(f"Unknown TESTIO_ISOLATION: {backend}")
    return backend == "bubblewrap"


def isolated_command(
    argv: Sequence[str], cwd: str | None, submission_file: str | None
) -> list[str]:
    if not argv or argv[0] not in (
        "python",
        "python3",
        "/usr/bin/python3",
        sys.executable,
    ):
        raise OSError("Bubblewrap isolation currently supports Python only")
    bwrap = shutil.which("bwrap")
    if not bwrap:
        raise OSError("TESTIO_ISOLATION=bubblewrap requires bwrap on PATH")

    flags = [
        bwrap,
        "--unshare-all",
        "--die-with-parent",
        "--new-session",
        "--cap-drop",
        "ALL",
        "--setenv",
        "PATH",
        "/usr/bin",
        "--setenv",
        "HOME",
        _WORK,
        "--setenv",
        "TMPDIR",
        _WORK,
        "--setenv",
        "LANG",
        "C.UTF-8",
        "--ro-bind",
        "/usr",
        "/usr",
        "--dev",
        "/dev",
        "--proc",
        "/proc",
        "--tmpfs",
        "/work",
        "--dir",
        _WORK,
        "--chdir",
        _WORK,
    ]
    for directory in ("/lib", "/lib64", "/etc/ld.so.cache"):
        if Path(directory).exists():
            flags.extend(["--ro-bind", directory, directory])

    args = list(argv[1:])
    if submission_file:
        source = Path(cwd or ".") / submission_file
        if source.is_symlink() or not source.is_file():
            raise OSError("Expected a regular Python submission file")
        # Only bind the caller-designated file, never its parent or other arguments.
        target = f"{_WORK}/{source.name}"
        if submission_file not in args:
            raise OSError("Submission file missing from Python command")
        flags.extend(["--ro-bind", str(source.absolute()), target])
        args = [target if arg == submission_file else arg for arg in args]
    elif args[:1] != ["-c"]:
        raise OSError("Python isolation requires an explicit submission file")
    return [*flags, "--remount-ro", "/", "--", "/usr/bin/python3", *args]
