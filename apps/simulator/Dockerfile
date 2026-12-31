FROM python:3.13-slim-bookworm

WORKDIR /app
RUN pip install --no-cache-dir fastapi uvicorn
COPY main.py .

RUN useradd --create-home app
USER app
RUN mkdir -m 700 /home/app/state
EXPOSE 8006
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8006"]
