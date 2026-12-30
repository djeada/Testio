# Deploying the web UI

## Quick start with Docker (recommended)

```bash
export TESTIO_TEACHER_API_KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
docker compose up -d --build     # http://localhost:8000
```

The image runs as an unprivileged user and includes gcc/g++, Node.js and
Ruby (`docker compose build --build-arg INSTALL_JAVA=true` adds a JDK). The
compose file runs the container with a read-only filesystem and no Linux
capabilities, and caps its memory (2 GB), CPUs (2) and process count (256).
**These container limits are the real isolation boundary for student code.**
Size them for your class.

Data (SQLite databases) lives in the `testio_data` volume mounted at `/data`.

## Running directly

```bash
pip install .
export TESTIO_TEACHER_API_KEY=...
testio-server --mode teacher --host 127.0.0.1 --port 5000
testio-server --mode student --host 0.0.0.0 --port 5001
```

Only do this on a machine you are happy for student code to run on, as the
same OS user that runs the server.

## Authentication

Teacher-only features (homework grading, exam management, config upload,
submission lists, statistics, metrics) require the teacher key:

* **Browser**: open any teacher page and you are redirected to `/login`.
  Entering the key sets a signed, `HttpOnly`, `SameSite=Strict` session cookie
  valid for `TESTIO_SESSION_TTL_HOURS`. Set `TESTIO_SECURE_COOKIES=true` when
  serving over HTTPS.
* **API / scripts**: send the key as the `X-API-Key` header.

If no key is set, teacher endpoints **refuse requests**. The exceptions are a
server bound to loopback (`--host 127.0.0.1`), where direct local requests are
allowed, and `TESTIO_INSECURE_NO_AUTH=1`, which disables auth entirely (local
development only; a warning is logged).

### Exams

On the teacher site, open **Config** to create, check and download a JSON
suite. Checking a draft leaves the active practice suite unchanged. In
**Exams**, choose a trusted suite and start a session. Copy its student link.
You can reopen the monitor from **Recent exams**, export scores as CSV, or
end the session to stop submissions. Closing the teacher tab leaves the exam
active. Ending the exam prevents any further submissions from being saved,
including ones still being graded. Wait for final scores before ending it.

By default the link uses the teacher page's origin. If you run separate
teacher and student processes, set `TESTIO_APP_DB_PATH` to the same absolute
SQLite path in both. On the teacher process, set `TESTIO_STUDENT_BASE_URL` to
the address students can reach, such as `https://exams.example.edu`. Both
processes need the toolchains and execution settings used by the suite.

Students open `/student/<session id>`. On first use they claim a student ID
and receive a token (stored in the browser) that is required for their final
submission, so nobody else can submit under that ID. Exam responses contain
only pass/fail per test, never expected outputs, inputs or program output.

When browser storage is available, a draft survives refreshes in the same
tab. Keep the tab open until the server confirms the submission. Testio
clears the tab's draft after confirmation. During an active exam, reloading
the page retrieves the recorded grade using the browser's participant token.
If the connection drops during submission, **Check submission** looks up
the result without submitting the code again.

A teacher can release a lost ID with
`DELETE /api/exam/session/{id}/participants/{student_id}`. This revokes the
previous token. The student can claim the ID again only if there is no
final submission. A reset during grading blocks the pending write.

## Reverse proxy

Put Testio behind a TLS-terminating proxy (nginx, Caddy, Traefik) for any
deployment reachable beyond localhost. Set `TESTIO_TRUSTED_PROXIES` to the
proxy's address so rate limiting sees real client IPs, and
`TESTIO_SECURE_COOKIES=true`.

## Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `TESTIO_TEACHER_API_KEY` | unset | Teacher key (see above). Required for non-loopback deployments. |
| `TESTIO_INSECURE_NO_AUTH` | unset | `1` disables teacher auth. Development only. |
| `TESTIO_SESSION_TTL_HOURS` | `12` | Lifetime of the teacher login cookie. |
| `TESTIO_SECURE_COOKIES` | unset | `true` marks the login cookie `Secure` (HTTPS only). |
| `TESTIO_ALLOW_ORIGINS` | none | Comma-separated CORS origins. |
| `TESTIO_TRUSTED_PROXIES` | none | Comma-separated proxy IPs/CIDRs whose `X-Forwarded-For` is trusted. |
| `TESTIO_RATE_LIMIT_PER_MINUTE` | `120` | Requests per client per minute (`0` disables). Static files and health checks are exempt. |
| `TESTIO_MAX_REQUEST_SIZE_MB` | `50` | Maximum request body. |
| `TESTIO_MAX_UPLOAD_SIZE_MB` | `10` | Maximum size of one uploaded file. |
| `TESTIO_MAX_UPLOAD_FILES` | `200` | Maximum files per upload. |
| `TESTIO_MAX_CONCURRENT_EXECUTIONS` | `4` | Test runs executing at once. |
| `TESTIO_EXECUTION_QUEUE_SIZE` | `100` | Queued runs before the server answers `503` + `Retry-After`. |
| `TESTIO_MAX_TEST_TIMEOUT` | `300` | Largest `timeout` a config may request (seconds). |
| `TESTIO_MAX_OUTPUT_KB` | `1024` | Captured stdout/stderr per stream; larger output fails the test and kills the program. |
| `TESTIO_SANDBOX_CPU_SECS` | `30` | CPU-time rlimit for programs under test (`0` disables). |
| `TESTIO_SANDBOX_MEM_MB` | `512` | Address-space rlimit (`0` disables). Not applied to Node/Java, which reserve large address ranges; bound those with container memory limits. |
| `TESTIO_ALLOWED_EXECUTABLES` | none | Extra executables configs may use, e.g. `bash,php`. |
| `TESTIO_PASSTHROUGH_ENV` | none | Extra environment variables passed to programs under test (the environment is otherwise reduced to `PATH`, locale and toolchain variables). |
| `TESTIO_STUDENT_BASE_URL` | same origin | Public student site origin for shared exam links. |
| `TESTIO_APP_DB_PATH` | `testio.db` | Exams/submissions database. |
| `TESTIO_CONFIG_DB_PATH` | `test.db` | Loaded test-suite database. |
| `TESTIO_LOG_LEVEL` | `INFO` | Log level. |
| `TESTIO_LOG_FORMAT` | `text` | `json` for structured logs. |

## Health and monitoring

* `GET /livez`: process is up (used by the Docker health check).
* `GET /readyz`: dependencies (database) are usable.
* `GET /api/metrics…`: execution metrics (teacher auth).

## Backups

Both databases are SQLite files in `/data`. Back them up with
`sqlite3 /data/testio.db ".backup '/backup/testio.db'"` (safe while the
server runs) rather than copying the file.

### Optional Linux isolation (experimental)

Leave `TESTIO_ISOLATION=none` for the existing runner. To test isolation use
`TESTIO_ISOLATION=bubblewrap` with a non-root account, bubblewrap, unprivileged
user namespaces, and system compilers under /usr. Use a dedicated host with
no private files under /usr. Scripts run with the system Python 3, not the
server virtual environment. Each launch gets a new network and PID namespace,
a private temporary working area, a minimal environment and read-only tools.
Only use trusted suite definitions. Compiler output directories and Java
classpath directories must be private to one submission. Do not share them.
For large-address-space tools (Java, Node and Go), systemd-run needs a user
manager, an available session bus and delegated cgroup v2 memory control.
MemoryMax uses TESTIO_SANDBOX_MEM_MB (default 512); swap is disabled in
the scope. Verify that the memory controller actually enforces the limit on
the deployment host. A missing launcher or denied namespace returns an
execution or compilation error. No retry runs the program unsandboxed.

This backend is not supported in the stock Docker image. Do not grant a
container broad privileges to make it work. Retain the outer sandbox and
host limits on processes, disk, CPU and memory. The backend is not a VM.

Run the suite once in each mode. On the development Linux host, median
wall time for 30 serial run_process calls after one warmup per mode with
`/usr/bin/python3 -c 'print(1)'` was 37.3 ms without and 46.8 ms with
bubblewrap (9.5 ms added). This excludes systemd scope creation.

**Hosts without a systemd user manager.** Explicitly set
`TESTIO_RUNTIME_AS_MB=2048` to use util-linux prlimit for Java, Node and Go
instead of a systemd scope. This sets hard and soft per-process virtual
address limits (including JVM reservations), not an aggregate memory budget.
The JVM receives smaller heap and code cache settings. Choose a value that
fits the toolchain and retain an outer cgroup memory and process limit for
the whole workload. This option does not change ordinary Python limits.
A failed systemd launch never switches modes automatically.
