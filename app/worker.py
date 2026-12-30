import asyncio

from celery import Celery

from app.bootstrap import Container
from app.config import Settings

settings = Settings()
celery = Celery("coffee", broker=settings.celery_broker_url)
celery.conf.update(
    task_ignore_result=True,
    worker_prefetch_multiplier=1,
    beat_schedule={
        "pending-users": {"task": "coffee.cleanup", "schedule": 300.0},
        "verification-outbox": {"task": "coffee.deliver", "schedule": 5.0},
    },
)


async def run_job(name: str):
    container = Container(settings)
    try:
        return await getattr(container.jobs, name)()
    finally:
        await container.engine.dispose()


@celery.task(name="coffee.cleanup")
def cleanup():
    return asyncio.run(run_job("cleanup"))


@celery.task(name="coffee.deliver")
def deliver():
    return asyncio.run(run_job("deliver"))
