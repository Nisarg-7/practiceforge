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
- Time includes container start-up (0.3 to 1 s on Docker Desktop). The 1 s grace compensates, so effective limits are slightly generous.
- A program can fake exit code 97 (shows as Compile Error) by calling `sys.exit(97)`. That only affects its own verdict.
- The image is pinned by tag, not by digest.