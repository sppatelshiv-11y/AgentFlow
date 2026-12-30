"""Transactional outbox relay + database reconciliation; safe to restart."""
import logging
import signal
import time
from uuid import uuid5,NAMESPACE_URL
from app.core.config import settings
from app.db.connection import connect
from app.db import repository as repo
from app.workers.celery_app import celery_app

log=logging.getLogger(__name__)
STOP=False

def publish_one():
    with connect() as conn:
        row=conn.execute("""SELECT id,task_name,payload FROM public.task_outbox
                WHERE published_at IS NULL AND available_at<=now() ORDER BY id
                FOR UPDATE SKIP LOCKED LIMIT 1""").fetchone()
        if not row: return False
        try:
            # Task IDs are stable for relay redelivery; they are NOT a deduplication guarantee.
            celery_app.send_task(row["task_name"],kwargs=row["payload"],
                                 task_id=str(uuid5(NAMESPACE_URL,f"agentflow-outbox:{row['id']}")),
                                 retry=False)
            conn.execute("""UPDATE public.task_outbox SET published_at=now(),delivery_attempts=delivery_attempts+1,last_error=NULL WHERE id=%s""",(row["id"],))
        except Exception as exc:
            conn.execute("""UPDATE public.task_outbox SET delivery_attempts=delivery_attempts+1,
                         available_at=now()+interval '5 seconds',last_error=%s WHERE id=%s""",(type(exc).__name__,row["id"]))
            log.warning("Outbox publication failed; will retry: %s",type(exc).__name__)
        return True

def stop(*_):
    global STOP
    STOP=True

def main():
    logging.basicConfig(level=logging.INFO)
    signal.signal(signal.SIGTERM,stop)
    signal.signal(signal.SIGINT,stop)
    log.info("AgentFlow dispatcher ready")
    while not STOP:
        try:
            for wid in repo.active_workflow_ids():
                try: repo.reconcile_one(wid)
                except Exception: log.exception("Reconcile failed for %s",wid)
            for _ in range(100):
                if STOP or not publish_one(): break
        except Exception:
            log.exception("Dispatcher tick failed")
        time.sleep(settings.dispatcher_interval)

if __name__=="__main__": main()
