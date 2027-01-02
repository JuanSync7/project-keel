# The REST service as one OCI image. From the project root:
#   docker build -f containers/Dockerfile -t my-service .
# Dockerfile.dockerignore decides what this file can copy; README.md says how to run it.
# tests/integration/test_container_image.py starts what this file copies and asks the
# HEALTHCHECK; the release and the port are config/project.json's.
FROM python:3.14-slim

# Without it Python holds back the request log until a buffer is full.
ENV PYTHONUNBUFFERED=1
WORKDIR /srv

# The packages first: they change less often than the code, so a rebuild reuses this layer.
# Editable, as `make setup` installs it: `python -m app` then finds src/ as well.
COPY pyproject.toml ./
# The index: --build-arg PIP_INDEX_URL, or --secret id=pip for one with a password.
ARG PIP_INDEX_URL
RUN --mount=type=secret,id=pip,target=/etc/pip.conf \
    mkdir src && pip install --no-cache-dir --root-user-action=ignore -e ".[transport]"

COPY --chmod=755 config config
COPY --chmod=755 scripts scripts
COPY --chmod=755 api api
COPY --chmod=755 src src

# By number, so an orchestrator can see that it is not root. It owns no file here.
USER 10001:10001
EXPOSE 8000

# /health, not /ready: a platform may restart what is unhealthy, and a restart does not
# mend a database that is down. Point a load balancer's check at /ready.
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s CMD ["python", "-c", "from http.client import HTTPConnection as C; c = C('127.0.0.1', 8000, timeout=4); c.request('GET', '/health'); raise SystemExit(c.getresponse().status != 200)"]

CMD ["python", "api/rest_fastapi/serve.py", "--host", "0.0.0.0", "--port", "8000"]
