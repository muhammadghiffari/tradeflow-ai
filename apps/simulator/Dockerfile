FROM python:3.13-slim-bookworm

WORKDIR /app
RUN pip install --no-cache-dir fastapi uvicorn
COPY main.py .

RUN useradd --create-home app
USER app
EXPOSE 8006
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8006"]
