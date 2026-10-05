FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATA_PATH=/data \
    CONTENT_PATH=/app/content \
    PORT=8775

WORKDIR /app

# Dependencies before source so a code or content change does not bust
# the pip layer on a rebuild.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Only the app and the content snapshot ship. The ingestion package and
# the upstream repositories are build/sync-time tools on the host — the
# running container is self-contained and reads no host markdown.
COPY app ./app
COPY content ./content

RUN mkdir -p /data && chmod 777 /data

EXPOSE 8775

CMD ["python", "-m", "app"]
