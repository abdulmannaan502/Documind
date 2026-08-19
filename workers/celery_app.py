"""
Celery application scaffold.

No tasks are registered yet — document ingestion (parsing, chunking,
embedding) will be implemented as Celery tasks in a later phase, once the
backend ingestion API exists. This module only wires up the broker/backend
so the pattern is established now.

Not yet wired into docker-compose: there is nothing for a worker to do
until ingestion tasks exist. See README "Future Phases".
"""
import os

from celery import Celery

REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")

celery_app = Celery(
    "documind",
    broker=REDIS_URL,
    backend=REDIS_URL,
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
)
