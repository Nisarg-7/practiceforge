# Grading worker

Takes `grade_submission` jobs from Redis and runs `process_submission` for each one.
It runs on the host (not in Docker) because it must start the sandbox containers.

    docker compose up -d       # PostgreSQL and Redis
    ./worker/start.sh          # stop with Ctrl+C

It shares the backend virtual environment (`backend/.venv`). Settings come from the root `.env`.