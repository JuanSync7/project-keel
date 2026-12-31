---
schema: keel-doc/1
title: Containers
kind: container
layer: n/a
status: template
owner: TBD
public_api: none
tags: []
summary: Dockerfiles, compose files, and image build context.
id: containers-readme
created: 2026-06-17
updated: 2026-12-31
visibility: internal
canonical: true
---

# Containers

Dockerfiles, compose files, and image build context.

`Dockerfile` builds one image: the REST service, started by `api/rest_fastapi/serve.py`.
From the project root:

```bash
docker build -f containers/Dockerfile -t my-service .
docker run --init --rm --name my-service -p 8000:8000 --env-file .env my-service
docker stop my-service
```

- **Secrets come at the start**, as variables or a file you mount. With one missing that
  `required_settings` needs, the container exits 14 and `docker logs` names it. Leave out
  `--env-file` when the service needs none.
- **Stopping** drains open requests for config/project.json
  `transports.serve.shutdown_grace_seconds` (8), then exits 0. `docker stop` kills after
  10 seconds: give it a longer `-t` when you raise the grace, or when what your
  `lifespan` does at the end takes longer than the two seconds left. Code that blocks a
  thread cannot be cut off: a plain `def` route, `asyncio.to_thread`, or a blocking call in
  an `async def`. When it outlasts the grace the container is killed, and the exit is 137.
  `--init` lets a stop in the first moment, before `serve.py` listens for it, end the
  container.
- **Health:** the image asks `/health`, so a platform that restarts what is unhealthy
  does not restart it for a database that is down. Point a load balancer at `/ready`.
- **Memory:** set `transports.serve.memory_cap_mb` below the container's own limit. The
  cap (4096) turns an allocation past it into a `MemoryError`; in a container of 512 MB
  the kernel kills the process first.
- **Network:** the server listens on `0.0.0.0`, which is IPv4 only.
- **Port and Python** are config/project.json `transports.rest.port` and
  `toolchain.python`: change the Dockerfile with them, or
  `tests/integration/test_container_image.py` fails.

## The build

- **A package index of your own:** `--build-arg PIP_INDEX_URL=https://...`. The image's
  history keeps that text, so for an index with a password write a `pip.conf` and pass
  `--secret id=pip,src=pip.conf`, which leaves nothing behind. The build does not read
  config/project.json `install_sources.python_index`.
- **What may enter it** is in `Dockerfile.dockerignore`: four folders and
  `pyproject.toml`, without what git ignores and without keys and credentials under their
  usual names. A secret under another name goes in: keep secrets out of those folders.
- **The builder must read that file.** Docker's BuildKit does, for this Dockerfile alone,
  and Docker's older builder stops at the first `--mount`. Buildah and Podman are not
  tested: pass them `--ignorefile containers/Dockerfile.dockerignore`, because without it
  the four folders go in whole.
- **Two builds can differ:** no file pins the Python packages, and the base tag moves
  with Python's patch releases. Pin the base with `@sha256:` after the tag.

## What is not in it

- **The showcase's `/api/*`.** Where the project has it, it answers with the repository's
  documents to anyone, without a token, so the ignore file leaves `showcase_api.py` out
  and those routes answer 404. To serve them, delete that line, and send and copy the
  files they read.
- **The frontend.** `npm run build` in its folder writes static files for any web server.
  One that serves them from the service's own address needs no
  `transports.rest.cors_origins`.
- **gRPC, the MCP servers and the agents.** Give each an image of its own, in a folder
  here. An import of one of them in `project_api.py` needs its folder in both files.
