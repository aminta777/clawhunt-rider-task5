FROM python:3.12-slim

# Build context is the repo root (see docker-compose.yml), so the image also
# carries scripts/ for the one-off `seed` service.
WORKDIR /code

COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/app ./app
COPY scripts ./scripts

ENV DATABASE_URL=""
ENV STAFF_TOKEN=""
ENV REDIS_URL=""

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
