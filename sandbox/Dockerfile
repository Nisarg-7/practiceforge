FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

# Security: an unprivileged user with no home folder and no login shell.
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin runner

# The harness is owned by root and read-only, so user code cannot change it.
COPY harness.py /opt/harness.py
RUN chmod 0444 /opt/harness.py

USER 10001:10001
WORKDIR /tmp

# Fixed entrypoint: nobody can pass extra arguments or another command to this image.
# -I isolated mode, -B do not write .pyc files.
ENTRYPOINT ["python", "-I", "-B", "/opt/harness.py"]