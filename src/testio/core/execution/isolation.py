"""Opt-in, single-file Linux execution with a private mount and network namespace."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from typing import Sequence

from .sandbox import get_sandbox_mem_mb


def enabled() -> bool:
    backend = os.getenv("TESTIO_ISOLATION", "none")
    if backend not in ("none", "bubblewrap"):
        raise OSError(f"Unknown TESTIO_ISOLATION: {backend}")
    return backend == "bubblewrap"


def isolated_command(
    argv: Sequence[str], cwd: str | None, build_dir: str | None, limit_as: bool
) -> list[str]:
    bwrap = shutil.which("bwrap")
    if not bwrap:
        raise OSError("TESTIO_ISOLATION=bubblewrap requires bwrap on PATH")
    command = list(argv)
    tool = Path(command[0]).name
    wrapper = [
        bwrap,
        "--unshare-all",
        "--die-with-parent",
        "--new-session",
        "--cap-drop",
        "ALL",
        "--clearenv",
        "--setenv",
        "PATH",
        "/usr/bin:/bin",
        "--setenv",
        "HOME",
        "/tmp",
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
        "/tmp",
        "--dir",
        "/tmp/testio-run-private",
        "--chdir",
        "/tmp/testio-run-private",
    ]
    for directory in (
        "/lib",
        "/lib64",
        "/bin",
        "/etc/alternatives",
        "/etc/ld.so.cache",
    ):
        if Path(directory).exists():
            wrapper.extend(["--ro-bind", directory, directory])
    for directory in Path("/etc").glob("java-*-openjdk"):
        wrapper.extend(["--ro-bind", str(directory), str(directory)])

    # Never mount the caller's current directory or a whole submission tree.
    if build_dir:
        wrapper.extend(["--bind", build_dir, "/build"])
        command = [
            "/build/" + Path(t).name if Path(t).parent == Path(build_dir) else t
            for t in command
        ]
    if tool == "go" and shutil.which("go"):
        root = Path(shutil.which("go")).resolve().parent.parent
        if (root / "pkg/tool").is_dir():
            wrapper.extend(
                ["--ro-bind", str(root), "/goroot", "--setenv", "GOROOT", "/goroot"]
            )
            command[0] = "/goroot/bin/go"
    if tool in {"node", "nodejs"} and not Path("/usr/bin", tool).exists():
        node = shutil.which(tool)
        if node is None:
            raise OSError("Node not installed")
        wrapper.extend(["--ro-bind", os.path.realpath(node), "/runtime/node"])
        command[0] = "/runtime/node"
    if command[0] in ("python", sys.executable):
        command[0] = "/usr/bin/python3"
    if not os.path.dirname(command[0]) and not shutil.which(command[0]):
        raise OSError(f"Executable not found: {command[0]}")
    if tool == "java" and "-cp" in command:
        index = command.index("-cp") + 1
        if index >= len(command):
            raise OSError("Missing Java class path")
        for entry in Path(command[index]).glob("*.class"):
            if entry.is_file() and not entry.is_symlink():
                wrapper.extend(
                    [
                        "--ro-bind",
                        str(entry.absolute()),
                        "/tmp/testio-run-private/" + entry.name,
                    ]
                )
        command[index] = "/tmp/testio-run-private"
    else:
        # Suite commands contain a single source file or a native executable.
        for index, token in enumerate(command):
            if index == 0 and token in {"/runtime/node", "/goroot/bin/go"}:
                continue
            if index == 0 and (not os.path.dirname(token) or token.startswith("/usr/")):
                continue
            if token.startswith("-") or (
                index and command[index - 1] in ("-c", "-e", "-o")
            ):
                continue
            path = Path(cwd or ".") / token
            if path.is_symlink():
                raise OSError("Symlink submissions are not supported")
            if path.is_file():
                target = "/tmp/testio-run-private/" + path.name
                wrapper.extend(["--ro-bind", str(path.absolute()), target])
                command[index] = target
                break
    if build_dir:
        wrapper.extend(["--chdir", "/build"])
    wrapper.extend(["--remount-ro", "/", "--", *command])
    if tool in {"java", "javac", "node", "nodejs", "go"} or not limit_as:
        memory = get_sandbox_mem_mb()
        if memory <= 0:
            raise OSError("A positive memory limit is required for isolated runtimes")
        # Hosts without a systemd user manager can explicitly select a
        # per-process hard virtual address limit instead of a cgroup.
        if "TESTIO_RUNTIME_AS_MB" in os.environ:
            try:
                cap = int(os.environ["TESTIO_RUNTIME_AS_MB"])
            except ValueError as exc:
                raise OSError("Invalid TESTIO_RUNTIME_AS_MB") from exc
            if not 0 < cap <= 2**30:
                raise OSError("Invalid TESTIO_RUNTIME_AS_MB")
            if tool in {"java", "javac"}:
                prefix = "-J" if tool == "javac" else ""
                flags = [
                    "-XX:+UseSerialGC",
                    f"-Xmx{cap // 8}m",
                    "-XX:MaxMetaspaceSize=128m",
                    "-XX:ReservedCodeCacheSize=64m",
                ]
                start = wrapper.index("--")
                wrapper[start + 2 : start + 2] = [prefix + flag for flag in flags]
            return ["prlimit", f"--as={cap * 1024 * 1024}", "--", *wrapper]
        # Scope creation must succeed before the runtime can start.
        wrapper = [
            "systemd-run",
            "--user",
            "--scope",
            "--quiet",
            f"--property=MemoryMax={memory}M",
            "--property=MemorySwapMax=0",
            "--",
            *wrapper,
        ]
    return wrapper
