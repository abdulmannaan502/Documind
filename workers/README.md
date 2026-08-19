# workers

Celery worker scaffold for asynchronous document processing.

Currently just wires up a Celery app (`celery_app.py`) pointed at Redis as
both broker and result backend. No tasks are defined yet, and this
service is **not** included in `docker-compose.yml` yet — there's nothing
for a worker to run until the ingestion pipeline (Phase 2+) defines
tasks such as "parse document", "chunk document", and "generate
embeddings".

When those tasks land, this directory will also get its own Dockerfile
and a `worker` service will be added to docker-compose.
