import os
from uuid import UUID
from billiard import current_process
from app.workers.celery_app import celery_app
from app.workflows.graph import coordinate
from app.services.execution import run_node
from app.db import repository as repo

@celery_app.task(name="agentflow.coordinate",bind=True)
def coordinate_task(self,workflow_id):
    coordinate(UUID(workflow_id),f"{self.request.hostname or 'coordinator'}:{os.getpid()}",
               allow_crash=current_process().name.startswith("ForkPoolWorker"))

@celery_app.task(name="agentflow.search_shard",bind=True)
def search_shard_task(self,workflow_id,node_key,epoch):
    if node_key not in repo.SHARDS: raise ValueError("Unknown shard")
    try:
        run_node(UUID(workflow_id),node_key,epoch,f"{self.request.hostname or 'agent'}:{os.getpid()}")
    except (repo.Deferred,repo.StaleOwner,repo.PermanentFailure):
        return
