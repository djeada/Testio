# Testio

[![CI](https://github.com/djeada/Testio/actions/workflows/python-app.yml/badge.svg)](https://github.com/djeada/Testio/actions/workflows/python-app.yml)
[![License: MIT](https://img.shields.io/github/license/djeada/testio)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)](pyproject.toml)

Testio runs programs against **input → expected output** test suites. Use it to
grade student submissions in bulk, run an exam or homework through a web UI,
or gate a CI pipeline on the observable behaviour of a command-line program.

| Teacher · Homework results | Student · Exam |
| --- | --- |
| ![Teacher grading three programs and filtering results](resources/teacher-workspace.png) | ![Student checking a square-root program before submitting](resources/student-exam.png) |

- **Run interpreted or compiled programs** in Python, C, C++, Java, JavaScript, Ruby, Go, Rust and more.
- **Choose how each test compares output.** Require exact text, ignore whitespace, allow a numeric tolerance, match a regular expression or accept lines in any order.
- **Catch failures in CI.** A passing test requires both a clean exit and matching output. Crashes, timeouts, excess output and build errors fail the run. Export JSON, JUnit XML or TAP reports.
- **Award partial credit.** Give each test a point value and see the grade alongside the number of passing tests. Try the [weighted grading example](examples/weighted_grading).
- **Grade a class.** Create assignments, print problem sheets, let students check their work and review homework or exam results.
- **Introduce programming before reading.** Children plan hops, fix mistakes and discover loops in [Bunny Trail](#bunny-trail).

## Install

Requires Python 3.10+ on Linux or macOS, plus the compilers/interpreters for the
languages you test.

```bash
pip install git+https://github.com/djeada/Testio.git
# or, from a checkout:
python -m venv .venv && source .venv/bin/activate
pip install -e .
```

This installs two commands, `testio` (CLI) and `testio-server` (web UI).
From a source checkout without installing, `python src/main.py cli …` and
`python src/main.py fastapi …` are equivalent.

## Quick start

```bash
cat > hello.py <<'EOF'
name = input()
print(f"Hello, {name}!")
EOF

cat > config.json <<'EOF'
{
  "command": "python3",
  "path": "hello.py",
  "tests": [
    { "input": ["Ada"], "output": ["Hello, Ada!"] },
    { "input": ["Linus"], "output": ["Hello, Linus!"], "timeout": 2 }
  ]
}
EOF

testio run config.json      # exit code 0 = all passed, 1 = failures
```

Exact matching is the default. To try grading a calculation where rounding
and spacing can vary, run the [square-root example](examples/flexible_matching)
from a checkout.

```bash
testio run examples/flexible_matching/config.json
```

See the [configuration guide](docs/configuration.md) for all matching rules
and the [examples](examples) for runnable suites with their expected results.

## CLI

| Command | What it does |
|---|---|
| `testio run config.json` | Run a suite. `-q` summary only, `-f json\|junitxml\|tap` machine-readable output, `-o FILE` write a report. |
| `testio validate config.json…` | Check configs without running them. Use `--strict` for extra warnings or `--fix` to normalise valid files in place. |
| `testio batch config.json submissions/` | Grade every file in a directory. Choose `-f csv\|html\|json\|text`, `-o FILE` and `--parallel N`. |
| `testio export config.json -f html\|md\|pdf\|all` | Print a problem sheet with each test's comparison rule. Use `--include-solutions` for the teacher copy. PDF needs `pip install 'testio[pdf] @ git+https://github.com/djeada/Testio.git'`. |
| `testio generate config.json -t python\|c\|java…` | Build a suite interactively. Choose advanced options to set matching per test, or use `-n` for a starter file. Use `-n --force` to replace an existing config. |
| `testio init homework1 -t homework\|exam\|lab -l python` | Scaffold an assignment directory. |
| `testio student test solution.py config.json` | Student self-check with friendly output (`check`, `practice` also available). |

Keep reports outside submission directories. Testio refuses to overwrite an
input file with a report. Directory grading skips the suite file, and
`batch` counts a repeated path just once.

For a CI workflow with a test suite in `tests/config.json`, use these steps.

```yaml
- run: pip install git+https://github.com/djeada/Testio.git
- run: testio run tests/config.json -f junitxml -o testio.xml
```

## Web UI

Try the teacher workspace locally with programs you trust. Enter a private
teacher key at the Bash prompt and use the same key to sign in.

```bash
read -rs -p "Teacher key: " TESTIO_TEACHER_API_KEY
export TESTIO_TEACHER_API_KEY
testio-server --mode teacher --host 127.0.0.1 --port 5000
```

Open [the teacher workspace](http://127.0.0.1:5000/) to try these workflows.

1. **Build a suite.** Select **New test suite**, choose a language preset and
   add or duplicate tests. Set **Points** to give a case more weight.
   Use **Open JSON** to edit an existing suite.
   The JSON preview updates as you edit. **Check**
   validates the draft on the server without saving it or running a program.
   **Download** saves `config.json` on your computer.
2. **Grade homework.** Choose the JSON file and one program per submission.
   Expand a result to compare expected and actual output. **Needs review only**
   filters out perfect scores. Export the visible rows to CSV or print them.
3. **Run an exam.** Start a session with a suite and share the student link.
   Students can test their code before submitting one final answer per ID.
   Refreshing the same tab restores a draft or checks for a recorded grade.
   Open **Recent exams** to review scores, export CSV or end an active session.

The local address works only on your computer. For a class, follow the
[deployment guide](docs/deployment.md). Student mode serves the submission
workspace and exams. If you run a separate student server, set
`TESTIO_STUDENT_BASE_URL` on the teacher server so exam links point to it.
API documentation is available at `/docs`.

### Bunny Trail

Select the bunny on either home page or open [Bunny Trail](http://127.0.0.1:5000/play)
on the local server. Children can play all 12 puzzles without reading, typing
or signing in. The browser remembers which puzzles are unlocked on this device.
The game never submits a program or records a grade.

![Bunny Trail at the pond with two hops planned and a hand pointing to the next arrow](resources/bunny-trail.png)

1. **Plan a path.** Tap the orange arrow, then the green triangle. Watch each
   arrow light up as the bunny hops. Collect every carrot to earn a star.
2. **Try a change.** Tap a planned hop to remove it or use the curved arrow
   to undo the last one. The light bulb shows a hand pointing to the next step.
3. **Spot a pattern.** In the last four puzzles, the purple looping arrows
   run the same sequence twice. Ask the child to point to where the bunny will
   land after the first pass, then after the second.

Tap the map to revisit an unlocked puzzle. A keyboard also works. Use the
arrow keys to add hops, Backspace to undo, R to toggle repeat and Enter to play.

### Docker

```bash
read -rs -p "Teacher key: " TESTIO_TEACHER_API_KEY
export TESTIO_TEACHER_API_KEY
docker compose up -d --build        # http://localhost:8000
```

The image includes gcc/g++, Node.js and Ruby (`--build-arg INSTALL_JAVA=true`
adds a JDK), runs as an unprivileged user, and the compose file bounds the
container's memory, CPU and process count.

## Security

Testio executes the code it is given. Resource limits, a scrubbed
environment and an executable allow-list reduce the blast radius, but they
are not a sandbox. **Run servers that accept untrusted submissions inside a
container** (the provided Docker setup) and set a teacher API key. See
[SECURITY.md](SECURITY.md) for the threat model and how to report issues.

## How it works

The [CLI](src/testio/apps/cli) and [server](src/testio/apps/server) share
the [grading engine](src/testio/core). `ConfigParser` checks the suite and
`ExecutionManagerFactory` prepares each program, compiling it when needed.
Each test runs in a separate process with time and output limits.
`OutputComparator` checks the exit status and applies the test's matching
rule. The CLI and web UI report the same four
[result states](docs/configuration.md#how-a-result-is-decided).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). In short: `make install`, then
`make check` (lint + tests) before opening a pull request.

## License

[MIT](LICENSE)
