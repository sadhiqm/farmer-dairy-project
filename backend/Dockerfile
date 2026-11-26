# DairySathi API
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /srv

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY migrations ./migrations
COPY schema ./schema

EXPOSE 8000

# Bring the database up to the current schema (never drops data), then serve.
# --forwarded-allow-ips '*' : nginx sits in front, so trust X-Forwarded-For for the real client IP
# (used by the login throttle).
CMD ["sh", "-c", "python -m app migrate --create-database && python -m app serve --host 0.0.0.0 --port 8000 --forwarded-allow-ips '*'"]
