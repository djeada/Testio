# Grading a square root

The [program](program.py) prints `sqrt`, a tab and the square root to four
decimal places. The [suite](config.json) varies the comparison rule by test.

Run these commands from the repository root.

```bash
testio validate examples/flexible_matching/config.json
testio run examples/flexible_matching/config.json
```

All four tests should pass and both commands should exit with status 0.

| Input | Comparison | Why it passes |
|---|---|---|
| `9` | Exact | The expected text includes the tab and all four decimal places in `3.0000`. |
| `16` | Ignore whitespace | The expected space and the actual tab both separate `sqrt` from `4.0000`. |
| `2` | Absolute tolerance of `0.0002` | The difference between `1.4142` and `1.414` is exactly the allowed error. |
| `25` | Absolute tolerance of `0` | `5.0000` and `5e0` have equal numeric values. |

Try reducing the third test's tolerance to `0.0001`. Only that test should
fail, and `testio run` should exit with status 1.
