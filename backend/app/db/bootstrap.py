from langgraph.checkpoint.postgres import PostgresSaver
from app.db.connection import connect

def main():
    with connect() as conn:
        if conn.execute("SELECT to_regclass('public.workflows') AS t").fetchone()["t"] is None:
            raise RuntimeError("Part 1 database schema missing; initialize db/init/001_agentflow.sql")
        conn.execute("CREATE SCHEMA IF NOT EXISTS langgraph")
    with connect(graph=True) as conn:
        conn.execute("SELECT pg_advisory_lock(17239001)")
        try:
            PostgresSaver(conn).setup()
        finally:
            conn.execute("SELECT pg_advisory_unlock(17239001)")
    print("AgentFlow application schema and LangGraph migrations ready.", flush=True)

if __name__ == "__main__":
    main()
