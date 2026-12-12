# SC DataLink relay - runs on any Docker host (x86-64, ARM64 / Raspberry Pi 4-5, ARMv7).
FROM python:3.12-alpine
WORKDIR /app
COPY datalink_relay.py .
# Settings + group codes live in the /data volume so they survive updates of the container.
ENV DATALINK_RELAY_CONFIG=/data/relay.json PYTHONUNBUFFERED=1
VOLUME /data
EXPOSE 8787
# Runs as user 10001, not root. A bind-mounted ./data folder must be writable by it: sudo chown 10001 data
RUN adduser -D -H -u 10001 relay && mkdir -p /data && chown relay /data
USER relay
HEALTHCHECK --interval=60s --timeout=5s CMD wget -qO- http://127.0.0.1:8787/health || exit 1
ENTRYPOINT ["python", "datalink_relay.py"]
CMD ["run"]
