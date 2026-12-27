# Homework Mode Demo

This example demonstrates the homework assignment mode features of Testio.

## Files

- `config.json` - Test configuration file with 3 test cases
- `alice_perfect.py` - Perfect solution that passes all tests
- `bob_bug.py` - Solution with a bug (wrong multiplication)
- `charlie_incomplete.py` - Incomplete solution (only prints greeting)

## How to Use

### Start the local teacher server

After [installing Testio from the checkout](../../README.md#install), open
Bash at the repository root. Run `read` on its own and enter a private key
just for this demo. Run the remaining commands and leave the server running.

```bash
read -rs -p "Teacher key: " TESTIO_TEACHER_API_KEY
export TESTIO_TEACHER_API_KEY
testio-server --mode teacher --host 127.0.0.1 --port 5050
```

### Via Web Interface

1. Open [Grade homework](http://127.0.0.1:5050/homework). On the **Teacher login**
   page, enter the same key in **API key** and click **Log in**.
2. From `examples/homework_mode_demo/`, choose `config.json` under **Test suite**
   and all three `.py` files under **Student programs**.
3. Click **Grade submissions**. Expand a result to see each test outcome.

### Via API

Open a second Bash terminal at the repository root. Run `read` on its own
and enter the same key. Then run the remaining commands to send the files
from the demo directory.

```bash
read -rs -p "Teacher key: " TESTIO_TEACHER_API_KEY
export TESTIO_TEACHER_API_KEY
cd examples/homework_mode_demo
curl http://127.0.0.1:5050/homework_submission \
  -H "X-API-Key: $TESTIO_TEACHER_API_KEY" \
  -F "config_file=@config.json;type=application/json" \
  -F "student_files=@alice_perfect.py" \
  -F "student_files=@bob_bug.py" \
  -F "student_files=@charlie_incomplete.py"
```

## Expected Results

- **Alice (alice_perfect.py)**: 100% - All 3 tests pass
- **Bob (bob_bug.py)**: 33.33% - Only 1 test passes (the third test with 0+0 and 0*0)
- **Charlie (charlie_incomplete.py)**: 0% - Fails all tests (missing functionality)

## Test Cases

1. **Test 1**: Input "5" and "3", expects "Hello World", "8" (sum) and "15" (product)
2. **Test 2**: Input "10" and "20", expects "Hello World", "30" (sum) and "200" (product)
3. **Test 3**: Input "0" and "0", expects "Hello World", "0" (sum) and "0" (product)

