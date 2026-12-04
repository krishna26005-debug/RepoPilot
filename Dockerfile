# RepoPilot public demo image: Streamlit dashboard in read-only public mode.
# It serves recorded runs and benchmark results only. It never executes repository
# code, never calls a model API, and needs no secrets. (Test execution happens only
# in local mode, in the separate sandbox image under docker/sandbox/.)
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    REPOPILOT_MODE=public \
    REPOPILOT_PROVIDER=none \
    REPOPILOT_DATA_DIR=/tmp/repopilot-data \
    STREAMLIT_BROWSER_GATHER_USAGE_STATS=false

RUN useradd --create-home --uid 10002 app
WORKDIR /app

COPY pyproject.toml ./
COPY src ./src
RUN pip install --no-cache-dir -e .  # editable: PROJECT_ROOT resolves to /app

COPY app ./app
COPY .streamlit ./.streamlit
COPY benchmarks ./benchmarks
COPY reports ./reports

USER app
EXPOSE 8501
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health', timeout=4)"
CMD ["sh", "-c", "streamlit run app/app.py --server.address=0.0.0.0 --server.port=${PORT:-8501} --server.headless=true"]
