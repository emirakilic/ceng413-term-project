# Two stages: install dependencies in a builder, copy only the result into a small runtime image.
# Base image pinned to a version (never :latest). The app runs as a non-root user.

FROM python:3.12-slim AS builder
WORKDIR /build
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

FROM python:3.12-slim AS runtime
WORKDIR /app
# Apply OS security updates so the VibeHub image scan stays clean, then add a non-root user.
COPY scripts/debian-apt-upgrade.sh /tmp/debian-apt-upgrade.sh
RUN sh /tmp/debian-apt-upgrade.sh && rm /tmp/debian-apt-upgrade.sh \
 && python -m pip uninstall --yes pip \
 && useradd --system --uid 10001 --no-create-home appuser
COPY --from=builder /install /usr/local
COPY app ./app
USER 10001
ENV PORT=8080 \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s CMD python -c \
  "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8080\")}/healthz', timeout=2)"
# exec: uvicorn becomes PID 1 and receives SIGTERM directly (graceful shutdown, up to 20 s).
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080} --timeout-graceful-shutdown 20"]
