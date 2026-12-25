# Build from the repository root: docker build -f apps/api/Dockerfile -t tradeflow-api .
# The api and the worker run the same image with a different command (see docker-compose.yml).
FROM python:3.13-slim-bookworm

WORKDIR /app/apps/api
RUN pip install --no-cache-dir uv

COPY apps/api/pyproject.toml apps/api/uv.lock ./
RUN uv sync --frozen --no-cache --no-install-project
ENV PATH="/app/apps/api/.venv/bin:$PATH" PYTHONUNBUFFERED=1

COPY apps/api/src ./src
COPY packages/db /app/packages/db

# the uploads volume takes its owner from this folder
RUN useradd --create-home app && install -d -o app /app/storage
USER app
CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8888"]
