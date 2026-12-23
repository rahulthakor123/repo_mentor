FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8501 \
    REPOS_DIR=/app/data/repos \
    INDEXES_DIR=/app/data/indexes

RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src
COPY ui ./ui
COPY .streamlit ./.streamlit

RUN pip install --no-cache-dir . \
    && mkdir -p /app/data/repos /app/data/indexes

EXPOSE 8501

CMD ["sh", "-c", "exec streamlit run ui/app.py --server.port=${PORT:-8501} --server.address=0.0.0.0 --server.headless=true --browser.gatherUsageStats=false"]
