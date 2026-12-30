import psycopg
from psycopg.rows import dict_row
from app.core.config import settings

def connect(*, graph=False):
    # Dedicated saver connection, no automatic reconnect while advisory lock is held.
    return psycopg.connect(
        host=settings.pg_host, port=settings.pg_port, dbname=settings.pg_database,
        user=settings.pg_user, password=settings.pg_password, connect_timeout=5,
        autocommit=graph, row_factory=dict_row, prepare_threshold=0,
        options="-c search_path=langgraph" if graph else "-c search_path=public",
    )
