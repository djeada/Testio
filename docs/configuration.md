# Test suite configuration

A Testio suite is a JSON file. For completion and validation in editors that
support [JSON Schema](../src/testio/schemas/testio-config.schema.json), add
the following `$schema` property to your suite.

```json
{ "$schema": "https://raw.githubusercontent.com/djeada/Testio/main/src/testio/schemas/testio-config.schema.json" }
```

## Create and check a suite

Run `testio generate config.json -t python` and choose **advanced options** to
set the comparison rule and points for each test. Choose `exact`, `unordered`,
`regex`, `ignore-whitespace` and `numeric`. For `numeric`, enter the largest
absolute error you will accept. Press Enter to accept zero. Use `-n` to skip
the prompts and generate a sample suite. Noninteractive generation stops
if the destination already exists. Use `-n --force` to replace that file.

In the teacher workspace, open **Config**, select a language preset and set
**Compare output** for each case. **Check** sends the current JSON to the
server for validation. **Copy** and **Download** use the current preview.

To revise a trusted suite, select **Open JSON**. The server validates the
file without running programs or replacing the current practice suite.
The builder displays the effective run command and comparison rule. It
converts numeric lines to text and fills in default timeouts. If a file
contains extra fields the form cannot preserve, the builder keeps the
current draft intact and reports the unsupported fields. Download an edited
copy before leaving the page.

You can check one or more files on the command line without executing code.

```bash
testio validate config.json
testio validate config.json --strict
testio validate config.json --fix
```

Validation errors produce exit status 1. `--strict` adds warnings about
settings such as very short timeouts. Warnings alone leave the exit status
at 0. `--fix` normalises **valid files in place**. It converts string inputs
and outputs to lists of lines, preserves spaces and blank lines, and fills in
missing timeouts. Invalid files stay unchanged.

## Top-level fields

| Field | Required | Meaning |
|---|---|---|
| `path` | yes | Program to test, relative to the config file. In a directory, Testio skips the suite, its checker and hidden files whose names start with a dot. |
| `tests` | yes | List of test cases (see below). |
| `checker` | no | Teacher's command for judging every test in a local suite (see [custom checkers](#custom-checkers)). |
| `command` | one of the three | Interpreter to run the program. Testio appends the program path, so `"python3"` runs `python3 <path>`. |
| `run_command` | one of the three | Same as `command` and takes precedence over it. |
| `compile_command` | one of the three | Build step run before testing. `{source}` is the source file name and `{output}` is the binary path. Omit both `command` and `run_command` to execute the compiled binary directly. |

Testio splits arguments using shell quoting rules and runs the command
directly. Pipes, redirections and `$VARS` have no effect. The executable must be
one of `python`, `python2`, `python3`, `node`, `nodejs`, `ruby`, `perl`, `java`, `javac`, `go`,
`gcc`, `g++`, `clang`, `rustc` (by name or absolute path), or a local
`./program`. Add more with `TESTIO_ALLOWED_EXECUTABLES=bash,php`.

## Test cases

| Field | Default | Meaning |
|---|---|---|
| `input` | required | Standard input as a list of lines (`["5", "3"]`) or a string (`"5\n3"`). Use `[]` for no input. Numbers in lists are converted to strings. |
| `output` | required | Expected standard output, same format as `input`. |
| `weight` | `1` | Points for a passing test. Use a whole number from 1 to 10,000. |
| `timeout` | `5` | Positive wall-clock limit in seconds. Fractions are allowed. The maximum is `TESTIO_MAX_TEST_TIMEOUT` (default 300). |
| `ignore_whitespace` | `false` | Compare whitespace-separated tokens in order. |
| `float_tolerance` | `null` | Allow a finite, non-negative absolute error for each numeric token. This also ignores whitespace differences. |
| `use_regex` | `false` | `output` is a regular expression that must match the **entire** output. |
| `unordered` | `false` | Ignore line order and blank lines. [Duplicate lines count](../examples/unordered_output). |
| `interleaved` | `false` | For programs that prompt and read repeatedly. Input lines are supplied in order. |

### Empty input and blank lines

Use `[]` or `""` for immediate end of input. Each array entry supplies one
line, even an empty entry at the end. Use `[""]` for one blank line and
`["5", ""]` for a number followed by a blank line. In a string, the final
newline terminates the current line. For example, `"5\n"` supplies one line
and `"5\n\n"` supplies two. Standard and interleaved runs follow the same rule.

## Award partial credit

Give important cases more points by setting `weight` in JSON or **Points**
in the teacher workspace. If you leave it out, each passing test earns one
point. Use whole numbers, for example 1 and 2 for a one-to-two ratio.

```json
{
  "command": "python3",
  "path": "solutions/complete.py",
  "tests": [
    { "input": "testio", "output": "3", "weight": 3 },
    { "input": "Ada", "output": "2" }
  ]
}
```

A program that counts only lowercase vowels passes the first case. It earns
3 of 4 points (75%) and passes 1 of 2 tests (50%). Try the
[complete and partial solutions](../examples/weighted_grading).

Only a `MATCH` earns the full points for a case. Mismatches, timeouts and
execution errors earn zero, and their points stay in the total. If the
program fails to compile, the score is zero for the entire suite.
A failed case still makes `testio run` exit with status 1.

### Read the grade

- `testio run -f json` reports `earned_points`, `total_points` and `score` per
  file and in the summary. The score is the percentage of available points
  earned, rounded to two decimal places. The `pass_rate` field counts
  passing tests. JUnit XML and TAP continue to report each test as pass or fail.
- Multi-file runs and `/api/batch/execute` pool all earned and available
  points before calculating the overall score. The CLI's `batch` command
  reports a class average across student scores. Both CLI class reports
  and exam statistics apply the 60% threshold to the rounded score.
  To check for a perfect submission, compare the exact point totals or
  test counts. For example, 20,000 of 20,001 points rounds to 100%.
- Weighted homework and exam CSV reports include earned and available
  points. An export spanning several exams includes the point columns
  when any of those exams uses weights. Older results count as one point
  per test.
- Students see their point totals in a weighted exam. Per-test feedback
  stays limited to the case number and outcome. Teachers can inspect the
  full results.

## Choose a comparison rule

Each test defaults to **exact text**. Trailing newlines are ignored and
other whitespace matters. The runner removes carriage returns from program
output and literal expectations. A regex pattern is used as written.

Use the [square-root suite](../examples/flexible_matching) to try these
rules with the same program.

| Test option | Expected output | Passing output | Failing output |
|---|---|---|---|
| `"ignore_whitespace": true` | `"sqrt 4.0000"` | `"sqrt\t4.0000"` | `"sqrt 4"` |
| `"float_tolerance": 0.0002` | `"sqrt 1.414"` | `"sqrt 1.4142"` | `"sqrt 1.4143"` |
| `"float_tolerance": 0` | `"sqrt 5e0"` | `"sqrt 5.0000"` | `"root 5"` |

Both options split the output on whitespace, including tabs and newlines.
The number and order of tokens must match. Numeric mode compares signed
decimal numbers, including scientific notation, with an inclusive absolute
limit. Other tokens must match exactly. For example, separate a unit with a
space in `"12 kg"` so the tolerance applies to `12`. The token `"12kg"` is
plain text.

Omitting `float_tolerance` or setting it to `null` disables numeric matching.
Zero still enables it. Setting `ignore_whitespace` alongside a numeric
tolerance is redundant and allowed. Validation rejects either active option
in combination with `use_regex` or `unordered`. For existing suites that
enable both `unordered` and `use_regex`, unordered line matching takes precedence.

## Custom checkers

Use built-in matching for text, patterns or numeric tolerances. When several
answers can satisfy a rule, set `"checker": "python3 check.py"` at suite level.
Local `testio run` and `testio batch` use it after a submission succeeds.
Omit it or set it to `null` for built-in matching. `testio validate` checks
the file without running it.

Use an allowed interpreter and a suite-relative file or a local executable
such as `./check`. Keep it self-contained, outside student uploads. Quote paths
with spaces. Symlinks and `..` are rejected. The submission's timeout, output
cap and [resource limits](../SECURITY.md) also apply to the checker.

Testio passes the paths of three UTF-8 files, `input` (stdin), `expected`
(reference output) and `actual` (submission stdout), in that order.
Exit with status 0 and write exactly one UTF-8 JSON object to stdout, such as
`{"credit": 0, "message": "Wrong sum"}`. Send diagnostics to stderr.
`credit` must be a finite number from 0 to 1. Only 1 passes. Zero fails.
Fractions earn `credit × weight`. Per-test JSON preserves `credit` and
the optional string `message`.

If the checker cannot start, exits non-zero, times out, exceeds an output
limit or returns an invalid verdict, both commands exit 3 and explain why
on stderr. Testio withholds all grades and leaves existing reports intact.

## How a result is decided

Each graded test ends in one of these states.

| Result | When |
|---|---|
| `MATCH` | The output matched or the checker gave full credit. |
| `MISMATCH` | The output differed or the checker gave zero credit. |
| `PARTIAL` | The checker gave credit strictly between 0 and 1. |
| `EXECUTION_ERROR` | Compilation failed, the program exited non-zero or was killed by a signal (e.g. a segfault), it printed more than the output limit, or it could not be started. |
| `TIMEOUT` | The program ran longer than `timeout`. |

The report includes standard error. Warnings alone do not fail a test.
The runner decodes invalid UTF-8 with replacement characters.

## Exit status of `testio run`

| Status | Meaning |
|---|---|
| `0` | Every test passed. |
| `1` | At least one test failed, or the config/program could not be loaded. |
| `2` | Invalid command-line usage. |
| `3` | The suite's checker failed. No grades were issued. |

This makes `testio run` usable directly as a CI step.

## Compile a C program

```json
{
  "compile_command": "gcc {source} -o {output}",
  "path": "calculator.c",
  "tests": [
    { "input": ["2", "3"], "output": ["5"] },
    { "input": ["10", "-4"], "output": ["6"], "timeout": 2 }
  ]
}
```

Each [example](../examples) includes a README with its expected result.
Testio's own test suite checks those results.
