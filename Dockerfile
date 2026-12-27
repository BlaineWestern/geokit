# geokit with the dashboard. Data (configs, runs, history) lives in /data.
#   docker build -t geokit .
#   docker run -p 8000:8000 -v "$PWD/geokit-data:/data" -e ANTHROPIC_API_KEY geokit
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY pyproject.toml README.md ./
COPY geokit ./geokit
RUN pip install --no-cache-dir ".[claude]" \
 && useradd --create-home geokit && mkdir /data && chown geokit /data
USER geokit
VOLUME /data
EXPOSE 8000
# Binds to all interfaces inside the container; publish the port only to localhost
# (-p 127.0.0.1:8000:8000) unless you put auth in front of it: geokit has no login.
CMD ["geokit", "serve", "--host", "0.0.0.0", "--port", "8000", "--data-dir", "/data"]
