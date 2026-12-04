# RepoPilot test-execution sandbox image.
# Contains only Python, a pinned pytest and the stdlib-only harness. Repository
# code is streamed in per job over stdin; nothing from the host is mounted.
FROM python:3.11-slim

RUN pip install --no-cache-dir "pytest==8.3.4" \
    && useradd --uid 10001 --create-home --shell /usr/sbin/nologin sandbox

COPY src/repopilot/sandbox/harness/harness.py /opt/harness/harness.py
COPY src/repopilot/patches/unidiff.py /opt/harness/unidiff.py

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER 10001:10001
WORKDIR /tmp
ENTRYPOINT ["python", "/opt/harness/harness.py"]
