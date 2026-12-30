FROM ghcr.io/astral-sh/uv:0.14-python3.13-trixie-slim

RUN apt-get update && \
    apt-get install -y --no-install-recommends curl ca-certificates git ffmpeg && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen

COPY . .

CMD ["uv", "run", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]