import os

from celery import Celery


def get_celery() -> Celery:
    broker_url = os.environ.get("CELERY_BROKER_URL", os.environ.get("REDIS_URL", "redis://redis:6379/1"))
    backend = os.environ.get("CELERY_RESULT_BACKEND", os.environ.get("REDIS_URL", "redis://redis:6379/2"))
    return Celery("mailflow_fastapi", broker=broker_url, backend=backend)

