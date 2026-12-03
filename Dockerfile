# Stage 1 builds the interface; stage 2 is the image that runs: no build tool, no test, no pip.
FROM node:24.22.3-trixie-slim@sha256:4d00acb4bcc42c454c4eb801526f7ad7f772ea3bd4fd168c5cc2e384abcbb9d4 AS interface
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7
# /dev/shm is writable under a read-only root: gunicorn keeps its worker heartbeat files there
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app \
    TMPDIR=/dev/shm \
    CONSOLE_DATA_DIR=/data \
    CONSOLE_FRONTEND_DIST=/app/frontend
RUN groupadd --gid 10001 console \
    && useradd --uid 10001 --gid 10001 --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin console \
    && install -d -o 10001 -g 10001 -m 0700 /data \
    && install -d -o 10001 -g 10001 -m 0755 /certs
WORKDIR /app
COPY backend/requirements.lock /tmp/requirements.lock
# installed and pip removed in one layer: the final image holds no installer
RUN pip install --no-cache-dir --require-hashes -r /tmp/requirements.lock \
    && pip uninstall -y pip \
    && rm -f /tmp/requirements.lock
COPY backend/ucm_console/ /app/ucm_console/
COPY --from=interface /build/frontend/dist/ /app/frontend/
COPY docker/entrypoint.sh /app/docker/entrypoint.sh
RUN chmod 0755 /app/docker/entrypoint.sh
USER 10001:10001
VOLUME ["/data"]
EXPOSE 9443
STOPSIGNAL SIGTERM
HEALTHCHECK --interval=10s --timeout=5s --start-period=30s --retries=3 \
    CMD ["python", "-I", "-c", "import os,ssl,sys,urllib.request as u; c=ssl.create_default_context(); c.check_hostname=False; c.verify_mode=ssl.CERT_NONE; p=os.environ.get('CONSOLE_BIND','0.0.0.0:9443').rsplit(':',1)[1]; sys.exit(0 if u.urlopen('https://127.0.0.1:'+p+'/health',context=c,timeout=4).status==200 else 1)"]
ENTRYPOINT ["/app/docker/entrypoint.sh"]
CMD ["serve"]
