# ATLAS — Phase 1 container image.
# Runs the existing application unchanged: python -m Backend.app, which
# serves through waitress (the app's own production server) unless
# ATLAS_DEBUG=true is set — so debug mode stays off by default.
FROM python:3.12-slim

# DejaVu Sans supplies the Hebrew-capable TrueType font the PDF export
# already probes at /usr/share/fonts/truetype/dejavu/DejaVuSans.ttf on Linux.
RUN apt-get update \
    && apt-get install -y --no-install-recommends fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

ENV PYTHONUNBUFFERED=1 \
    ATLAS_HOST=0.0.0.0 \
    ATLAS_PORT=5000

WORKDIR /app

# Install dependencies first so source edits don't invalidate this layer.
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Application source (dev artifacts are excluded via .dockerignore).
COPY . .

EXPOSE 5000

CMD ["python", "-m", "Backend.app"]
