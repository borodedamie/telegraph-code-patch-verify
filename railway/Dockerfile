# CODE_PATCH_VERIFY evaluator executor on Railway: the kit's cmd/adapterexec on the shared foundation.
# Same glibc as the image that builds the executor (golang:1.25 = Debian trixie).
FROM debian:trixie-slim
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY space/config.json /app/config.json
COPY railway/start.sh /app/start.sh
CMD ["sh", "/app/start.sh"]
