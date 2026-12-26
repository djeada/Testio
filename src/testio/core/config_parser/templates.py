"""Program defaults shared by the CLI and web configuration generators."""

LANGUAGE_TEMPLATES = {
    "python": {
        "command": "python3",
        "extension": ".py",
        "description": "Python 3",
    },
    "c": {
        "compile_command": "gcc {source} -o {output}",
        "extension": ".c",
        "description": "C (GCC)",
    },
    "cpp": {
        "compile_command": "g++ {source} -o {output}",
        "extension": ".cpp",
        "description": "C++ (G++)",
    },
    "java": {
        # Java 11+ source-file mode: works for any file name, no build step.
        "run_command": "java",
        "extension": ".java",
        "description": "Java",
    },
    "nodejs": {
        "run_command": "node",
        "extension": ".js",
        "description": "Node.js",
    },
    "ruby": {
        "run_command": "ruby",
        "extension": ".rb",
        "description": "Ruby",
    },
    "go": {
        "compile_command": "go build -o {output} {source}",
        "extension": ".go",
        "description": "Go",
    },
    "rust": {
        "compile_command": "rustc {source} -o {output}",
        "extension": ".rs",
        "description": "Rust",
    },
    "custom": {
        "command": "",
        "extension": "",
        "description": "Custom language",
    },
}
