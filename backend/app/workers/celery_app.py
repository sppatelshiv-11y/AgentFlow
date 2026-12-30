from celery import Celery
from app.core.config import settings

celery_app=Celery("agentflow",broker=settings.broker_url,include=["app.workers.tasks"])
celery_app.conf.update(
    task_serializer="json",accept_content=["json"],result_serializer="json",
    task_ignore_result=True,task_acks_late=True,task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,broker_connection_retry_on_startup=True,
    task_soft_time_limit=540,task_time_limit=600,
    broker_transport_options={"visibility_timeout":900,"socket_timeout":5,"socket_connect_timeout":5},
    task_routes={"agentflow.coordinate":{"queue":"coordinator"},"agentflow.search_shard":{"queue":"agents"}},
)
