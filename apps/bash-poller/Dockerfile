FROM python:3.14-slim

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        apt-transport-https \
        ca-certificates \
        curl \
        ffmpeg \
        gnupg \
        libx264-dev \
        zip && \
    rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir b2sdk boto3 paho-mqtt requests

COPY apps/bash-poller/src/poller /app
RUN chmod +x /app/job_ffmpeg.sh
RUN chmod +x /app/job_monthly.sh

WORKDIR /app
