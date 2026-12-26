# Weighted grading

Write a program that counts the vowels in one line of text. Count each
occurrence of a, e, i, o or u, in either case.

| Input | Expected count | Points | What it checks |
|---|---|---|---|
| `testio` | 3 | 3 | Count lowercase vowels |
| `Ada` | 2 | 1 | Include uppercase vowels |

The first case sets `"weight": 3`. The second uses the default of one point.

## Try it

Run these commands from the repository root with Testio installed.

```bash
cd examples/weighted_grading
testio run config.json
testio batch config.json solutions/ -q -f csv
```

The configured solution passes both tests and exits successfully. The batch
report shows both programs side by side.

| Program | Tests passed | Points earned | Score |
|---|---|---|---|
| `complete.py` | 2 of 2 | 4 of 4 | 100% |
| `lowercase_only.py` | 1 of 2 | 3 of 4 | 75% |

Try the partial solution as a student.

```bash
testio student test solutions/lowercase_only.py config.json --show-expected
```

This command exits with status 1 because the second case fails. The program
prints 1 for `Ada`. It counts the lowercase `a` and misses the uppercase `A`.
To see the effect of changing the rubric, give the second test a weight of
3 and run the same command again. The partial solution now earns 3 of 6
points (50%) with the same one passing test.
