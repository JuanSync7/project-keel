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
updated: 2026-12-30
visibility: internal
canonical: true
---

# Containers

Dockerfiles, compose files, and image build context.

`Dockerfile` builds one image: the REST service, started by `api/rest_fastapi/serve.py`.
Any builder of Dockerfiles that knows `COPY --chmod` reads it, BuildKit and Buildah
included. From the project root:

```bash
docker build -f containers/Dockerfile -t my-service .
docker run --rm --name my-service -p 8000:8000 --env-file .env my-service
docker stop -t 15 my-service
```

- **Secrets come at the start**, as variables or a file you mount. With one missing that
  `required_settings` needs, the container exits 14 and `docker logs` names it. Leave out
  `--env-file` when the service needs none.
- **Stopping** drains open requests for config/project.json
  `transports.serve.shutdown_grace_seconds` (10), then exits 0. `docker stop` kills after
  10 seconds unless told more, so give it `-t 15`. A route written as a plain `def` that
  still blocks after that is killed with it, and the exit is 137.
- **Health:** the image asks `/health`, so a platform that restarts what is unhealthy
  does not restart it for a database that is down. Point a load balancer at `/ready`.
- **Port and Python** are written in the Dockerfile, and
  `tests/integration/test_container_image.py` fails when config/project.json
  `transports.rest.port` or `toolchain.python` says otherwise.
- **Memory:** `serve.py` caps its address space at `transports.serve.memory_cap_mb`. Set
  the container's own limit as well.

## What is not in it

- **The showcase's `/api/*`.** Where the project has it, it answers with the repository's documents
  to anyone, without a token, so `.dockerignore` leaves `showcase_api.py` out and those routes
  answer 404. To serve them, delete that line, and send and copy the files they read.
- **The frontend.** `npm run build` in its folder writes static files for any web server.
  One that serves them from the service's own address needs no
  `transports.rest.cors_origins`.
- **gRPC, the MCP servers and the agents.** Give each an image of its own, in a folder
  here.
- **What git ignores, and every folder the Dockerfile does not copy.** To add a folder,
  name it in both files.

Two builds can differ: no file pins the Python packages, and the base tag moves with
Python's patch releases.
