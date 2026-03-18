import os

from celery import Celery
from celery.schedules import crontab
from kombu import Exchange, Queue

broker_url = os.environ.get("CELERY_BROKER_URL", os.environ.get("REDIS_URL", "redis://redis:6379/1"))
result_backend = os.environ.get("CELERY_RESULT_BACKEND", "redis://redis:6379/2")

celery_app = Celery("mailflow_worker", broker=broker_url, backend=result_backend)
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="Asia/Seoul",
    enable_utc=True,
)

celery_app.conf.task_default_queue = "default"
celery_app.conf.task_queues = (
    Queue("urgent", Exchange("urgent"), routing_key="urgent"),
    Queue("default", Exchange("default"), routing_key="default"),
    Queue("bulk", Exchange("bulk"), routing_key="bulk"),
)
celery_app.conf.task_routes = {
    "mailflow.analyze_urgent": {"queue": "urgent", "routing_key": "urgent"},
    "mailflow.analyze_default": {"queue": "default", "routing_key": "default"},
    "mailflow.backfill": {"queue": "bulk", "routing_key": "bulk"},
}

celery_app.conf.beat_schedule = {
    "renew-gmail-watches-daily": {
        "task": "mailflow.renew_all_watches",
        "schedule": crontab(hour=3, minute=10),
    },
}

celery_app.autodiscover_tasks(["worker.tasks"])

