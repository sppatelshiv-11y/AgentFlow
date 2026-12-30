"""Native LangGraph durable control-flow plus committed application ledger."""
import logging
from typing import TypedDict
from langgraph.graph import StateGraph, START, END
from langgraph.types import interrupt, Command
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
import psycopg
from app.db.connection import connect
from app.db import repository as repo
from app.services.execution import run_node

log=logging.getLogger(__name__)

class WorkflowState(TypedDict, total=False):
    workflow_id: str
    stage: str
    completed: bool

def build_graph(checkpointer, wid, epoch, worker_id, allow_crash):
    def stage(key):
        def run(state):
            if key=="search" and not repo.shard_state(wid):
                interrupt({"reason":"waiting_for_search_shards","workflow_id":str(wid)})
                # The resume payload is a wakeup, not authoritative child output.
                if not repo.shard_state(wid): raise repo.Deferred("Search shards incomplete")
            run_node(wid,key,epoch,worker_id,allow_crash=allow_crash)
            return {"stage":key,"completed":key=="evaluation"}
        return run
    builder=StateGraph(WorkflowState)
    for key in repo.LOGICAL:
        builder.add_node(key,stage(key))
    builder.add_edge(START,"planner")
    for prev,nxt in zip(repo.LOGICAL,repo.LOGICAL[1:]):
        builder.add_edge(prev,nxt)
    builder.add_edge("evaluation",END)
    return builder.compile(checkpointer=checkpointer)

def coordinate(wid, worker_id, allow_crash=False):
    with connect(graph=True) as conn:
        # Native saver uses exactly this connection. A dead process releases the lock.
        if not conn.execute("SELECT pg_try_advisory_lock(hashtextextended(%s,0)) AS locked",(str(wid),)).fetchone()["locked"]:
            return
        epoch=None
        try:
            epoch=repo.coordinator_ready(wid)
            if epoch is None: return
            saver=PostgresSaver(conn,serde=JsonPlusSerializer())
            graph=build_graph(saver,wid,epoch,worker_id,allow_crash)
            config={"configurable":{"thread_id":str(wid)}}
            snapshot=graph.get_state(config)
            if not snapshot.values.get("workflow_id"):
                graph.invoke({"workflow_id":str(wid)},config,durability="sync")
            elif any(task.interrupts for task in snapshot.tasks):
                if repo.shard_state(wid):
                    graph.invoke(Command(resume=True),config,durability="sync")
            elif snapshot.next:
                graph.invoke(None,config,durability="sync")
            else:
                # Native snapshot can end only after evaluation commits. If the ledger
                # is still active this is inconsistent; do not silently start over.
                raise repo.PermanentFailure("Graph ended with an incomplete ledger")
        except (repo.Deferred, repo.StaleOwner):
            return
        except repo.PermanentFailure:
            if epoch is not None: repo.mark_unexpected_failure(wid,epoch,"permanent_graph_failure")
        except psycopg.Error:
            log.exception("Database/checkpointer interrupted; reconciliation will retry: %s",wid)
            raise
        except Exception:
            log.exception("Unexpected graph failure: %s",wid)
            if epoch is not None: repo.mark_unexpected_failure(wid,epoch,"unexpected_graph_failure")
            raise
        finally:
            if not conn.closed:
                try: conn.execute("SELECT pg_advisory_unlock(hashtextextended(%s,0))",(str(wid),))
                except psycopg.Error: pass
