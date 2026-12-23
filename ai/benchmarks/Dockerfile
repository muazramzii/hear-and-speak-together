FROM python:3.12-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2
ENV HOME=/tmp PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HF_HOME=/cache HF_HUB_DISABLE_TELEMETRY=1
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 espeak-ng && rm -rf /var/lib/apt/lists/*
WORKDIR /app/ai/benchmarks
COPY ai/benchmarks/requirements.lock .
RUN pip install --no-cache-dir -r requirements.lock && mkdir /cache /fixtures /results && chown 10001:10001 /cache /fixtures /results
COPY docs/models/registry.json /app/docs/models/registry.json
COPY ai/benchmarks/*.py ai/benchmarks/public.json ./
USER 10001:10001
CMD ["python", "-m", "unittest", "discover", "-v"]
