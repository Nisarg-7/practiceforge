# Sandbox threat model

User code is hostile by default. It runs only inside a throw-away Docker container.

## What the attacker controls
Python source (up to 50,000 characters) and nothing else. The test input comes from the database.

## Controls

| Threat | Control | Where |
|---|---|---|
| Infinite loop | Hard kill at time limit + 1 s start-up grace; container deleted | runner.py |
| Memory bomb | `--memory` with swap disabled; OOM kill is reported as Memory Limit | runner.py |
| Fork bomb | `--pids-limit 64` | runner.py |
| Output flood | stdout capped at 64 KB, stderr at 16 KB; container killed on overflow | runner.py |
| Network access (exfiltration, scanning) | `--network none` | runner.py |
| Writing files, filling the disk | `--read-only` root; `/tmp` is a 16 MB in-memory disk with `noexec` | runner.py |
| Running as root, privilege escalation | Non-root user 10001, `--cap-drop ALL`, `no-new-privileges` | Dockerfile, runner.py |
| Reading host files | No volumes or bind mounts; code arrives through stdin | runner.py |
| Command injection | Fixed argument list, no shell, generated container name | runner.py |
| Leftover state between runs | Fresh container per run, always removed in `finally` | runner.py |
| Tampering with the harness | `/opt/harness.py` is root-owned and read-only | Dockerfile |

## Known limitations (be honest about these in interviews)
- Containers share the host kernel. A kernel exploit could escape them. gVisor or nsjail would add a layer; optional hardening if time allows.
- Whoever can run `docker` controls the machine. The worker therefore runs on the host, and the API never talks to Docker.
- Run time is measured inside the container (start-up excluded). The wall-clock kill at limit + 1 s is only a safety net for infinite loops.
- A program can fake exit code 97 (shows as Compile Error) by calling `sys.exit(97)`. That only affects its own verdict.
- The base image is pinned by digest, so security updates need a manual bump (about monthly).


## Security test results (Day 15)

`backend/tests/test_sandbox_security.py` attacks the sandbox. All attacks fail.

| Attack | Result |
|---|---|
| Fork bomb (`os.fork`, `subprocess`) | Killed by the PID limit, memory limit or time limit; the sandbox still works afterwards |
| Infinite recursion, huge integer maths | Runtime error, memory limit or time limit |
| Stdout and stderr floods | Capped at 64 KB and 16 KB, container killed |
| Writes to `/`, `/etc`, `/usr`, `/opt/harness.py` | Blocked (read-only root) |
| Filling `/tmp`, running a script from `/tmp` | Blocked (16 MB size limit, `noexec`) |
| `setuid(0)`, `setgid(0)`, `chroot` | Blocked (no capabilities) |
| `/proc/self/status` | `CapEff=0`, `NoNewPrivs=1`, `Seccomp=2` |
| Looking for Docker socket, host home, `/mnt/c` | Not visible |
| Reading environment variables | No secrets present |
| Listing processes and network interfaces | Only its own processes and `lo` |

## Bugs found and fixed by these tests
1. A 5 MB input plus a program that never reads it could block the judge forever, because stdin was written before the clock was checked. Fix: stdin is written in a separate thread under the same deadline.
2. NUL characters (`\x00`) in code, tests or filters crashed the API with a 500 error (PostgreSQL cannot store them). Lone surrogates crashed UTF-8 encoding. Fix: rejected at validation, and `%00` is rejected in query strings.
3. FastAPI's default 422 response echoed the rejected input, including passwords. Fix: a custom handler lists the field names and messages only.
4. Orphaned containers after a crash had no cleanup path. Fix: `python -m app.sandbox.cleanup`.



## Day 16 changes

| Change | Why |
|---|---|
| Harness reports run time and peak memory in one stderr line, stripped by the runner | Exact time limit and real memory numbers for analytics |
| Correct answer slower than the limit is now Time Limit | The old "limit + 1 s grace" let slow programs pass; the grace is only the kill safety net now |
| Semaphore limits concurrent containers (`SANDBOX_MAX_CONCURRENT`, default 2) | Protects an 8 GB machine; a flood of submissions queues instead of exhausting memory |
| Base image pinned by digest (`FROM python:3.12-slim@sha256:...`) | Reproducible builds; update the digest on purpose (about monthly) to pick up security fixes |
| Image tag bumped to `practiceforge-sandbox:2` | A changed harness must never run under the old tag |

Limitations of the self-reported stats: a program can call `os._exit()` (no stats, wall time is used) or print a fake marker only if it also stops the harness from writing the real one. Neither affects enforcement, because the memory limit comes from Docker and the kill comes from the wall clock.


## Regression guards (Day 19)
- `test_sandbox_config.py` fails if a hardening flag is removed or a dangerous one (privileged, volumes, host network, Docker socket) is added. It also checks with `docker inspect` that Docker really applied the settings.
- `GET /admin/sandbox/health` (Admin only) reports Docker, image and container state. `?smoke=true` runs a real container. It never returns Docker's raw error text.
- Mutation check done by hand: removing `--network none` makes two tests fail.
- Phase 4: the worker will own Docker, and this endpoint will report the worker's heartbeat instead.