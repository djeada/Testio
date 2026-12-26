# Contributing to Testio

## Setup
```bash
git clone https://github.com/djeada/Testio.git
cd Testio
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pre-commit install
```

The examples are part of the test suite, so `gcc`, `node` and `ruby` should be
on your `PATH` (tests needing a missing toolchain are skipped).

## Running tests
```bash
make test
```

### Optional browser checks

These checks run the suite builder, homework grading and an exam in
Chromium. They cover reopening JSON, restoring a draft and recovering a lost
submission response. The Bunny Trail checks exercise all 12 puzzles, touch
controls, retries and progress with and without browser storage. Each test
uses a temporary database and starts a local server on an available port.

```bash
pip install playwright
python -m playwright install chromium
pytest tests/test_apps/test_server/browser_grading.py
pytest tests/test_apps/test_server/browser_bunny.py
```

Set `TESTIO_CHROMIUM_PATH` to use an existing compatible Chromium executable.

To check every possible Bunny Trail program within each puzzle's slot limit,
run the following with Node.js 22.7+ (no npm dependencies).

```bash
node --test tests/browser/bunny_puzzles.test.mjs
```

## Code style
This project uses [black](https://black.readthedocs.io/) for formatting and [ruff](https://docs.astral.sh/ruff/) for linting.

```bash
make fmt   # format
make lint  # check
```

## Submitting changes
1. Fork the repository
2. Create a feature branch
3. Add tests for your changes
4. Ensure `make check` passes
5. Open a pull request against `main`
