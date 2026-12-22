# Stage 1: build the web page (React + TypeScript -> static files).
FROM node:24-alpine AS frontend
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: the Python API, which also serves the files built above.
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 \
    RECALLS_DATA_DIR=/data
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY recalls/ recalls/
COPY --from=frontend /app/frontend/dist frontend/dist

# Run as an ordinary user; the database and the API cache live in the /data volume.
RUN useradd --create-home app && mkdir /data && chown app /data
USER app
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')"
CMD ["uvicorn", "recalls.api:app", "--host", "0.0.0.0", "--port", "8000"]
