# MediClaro demo image (Hugging Face Spaces, Docker SDK, or Render).
FROM python:3.12-slim

# Fonts for the schedule PNG on Linux: DejaVu Sans / Sans Mono. fonts-dejavu-core is in
# every Debian release; fonts-ibm-plex is not, and broke the Render build (apt exit 100).
RUN apt-get update \
    && apt-get install -y --no-install-recommends fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

# Spaces run the container as uid 1000; the app writes data/quota.json and data/cache.db.
RUN useradd -m -u 1000 app
WORKDIR /app

COPY --chown=app requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=app . .
USER app

# Build the registry database from the public sources (INVIMA CUM, OTC list,
# DDInter 2.0), then drop the raw downloads to keep the image small.
RUN python -m scripts.load_data && rm -rf data/raw data/ddinter

ENV PYTHONUNBUFFERED=1 \
    MEDICLARO_TRUSTED_PROXIES=1 \
    PORT=7860
EXPOSE 7860
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --no-proxy-headers"]
