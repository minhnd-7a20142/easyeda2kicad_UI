FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src:/app/server

RUN apt-get update \
    && apt-get install -y --no-install-recommends git openssh-client \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 appuser

WORKDIR /app
COPY requirements.txt ./requirements.txt
COPY server/requirements.txt ./server/requirements.txt
RUN python -m pip install --no-cache-dir -r server/requirements.txt

COPY src ./src
COPY server ./server
RUN mkdir -p /data/app /data/library /home/appuser/.ssh \
    && chown -R appuser:appuser /app /data /home/appuser

USER appuser
EXPOSE 8080
CMD ["waitress-serve", "--host=0.0.0.0", "--port=8080", "--threads=4", "--call", "easyeda_server:create_app"]
