"""Node wrapper: claim -> heartbeat -> execute -> fenced transactional commit."""
import logging
import os
import threading
import time
import psycopg
from billiard.exceptions import SoftTimeLimitExceeded
from app.agents.demo import compute
from app.core.config import settings
from app.db import repository as repo

log=logging.getLogger(__name__)

class TemporaryAgentError(Exception): pass

def run_node(wid, node_key, epoch, worker_id, allow_crash=False):
    claim=repo.claim_node(wid,node_key,epoch,worker_id)
    if claim["cached"]:
        return claim["output"]
    stop=threading.Event()
    lost=threading.Event()
    def maintain():
        while not stop.wait(settings.lease_seconds/3):
            try: repo.heartbeat(claim)
            except Exception:
                lost.set()
                log.warning("Lease heartbeat failed for %s/%s",wid,node_key)
                return
    thread=threading.Thread(target=maintain,daemon=True)
    thread.start()
    start=time.monotonic()
    try:
        fault=repo.consume_fault(claim,allow_crash)
        if fault=="transient":
            raise TemporaryAgentError("Injected one-time temporary failure")
        def entered():
            repo.record_execution_marker(claim,"node.compute_started")
        def crash_after_partial(drafts_prepared):
            # Marker proves partial work happened. No partial result is committed.
            # Only consumed by an isolated prefork demo coordinator.
            repo.record_execution_marker(claim,"node.crash_point",drafts_prepared=drafts_prepared)
            time.sleep(0.5)
            os._exit(86)
        output=compute(node_key,claim["inputs"],on_enter=entered,
                       on_first_draft=crash_after_partial if fault=="crash" else None,
                       llm_cache=(lambda digest:repo.llm_cache_get(claim,digest),
                                  lambda digest,response:repo.llm_cache_put(claim,digest,response)))
        if lost.is_set(): raise repo.StaleOwner("Heartbeat failed")
        return repo.commit_node(claim,output,int((time.monotonic()-start)*1000))
    except (repo.StaleOwner, psycopg.Error):
        # No status write by a stale owner. Reconcile the persisted lease later.
        raise
    except (TemporaryAgentError, TimeoutError, ConnectionError, SoftTimeLimitExceeded) as exc:
        repo.fail_node(claim,type(exc).__name__,True,int((time.monotonic()-start)*1000))
        raise repo.Deferred("Temporary failure; retry persisted") from exc
    except Exception as exc:
        log.exception("Agent execution failed: %s/%s",wid,node_key)
        repo.fail_node(claim,type(exc).__name__,False,int((time.monotonic()-start)*1000))
        raise repo.PermanentFailure("Agent failed") from exc
    finally:
        stop.set()
        thread.join(timeout=2)
