# Unordered output with duplicate lines

The [program](program.py) prints `apple`, `pear`, then `apple` on separate
lines. The [suite](config.json) expects both apples first. With
`"unordered": true`, the test passes because both outputs contain two
`apple` lines and one `pear` line.

Run these commands from the repository root. Both should exit with status 0.

```bash
testio validate examples/unordered_output/config.json
testio run examples/unordered_output/config.json
```

Run the same suite against a temporary copy of the program without the
last `print("apple")`.

```bash
tmp=$(mktemp -d)
cp examples/unordered_output/config.json "$tmp/"
head -n 2 examples/unordered_output/program.py > "$tmp/program.py"
testio run "$tmp/config.json"
```

The test should fail with exit status 1. Both fruits still appear, but
`apple` appears only once.
