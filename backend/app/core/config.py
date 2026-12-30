import os
from dataclasses import dataclass, field
from urllib.parse import quote

def _price(name):
    raw=os.getenv(name, "").strip()
    if not raw: return None
    value=float(raw)
    if not 0 <= value <= 10000: raise ValueError("Invalid LLM price setting")
    return value

def _bool(name: str, default=False) -> bool:
    return os.getenv(name, str(default)).lower() in {"1", "true", "yes"}

@dataclass(frozen=True)
class Settings:
    pg_host: str = os.getenv("PGHOST", "localhost")
    pg_port: int = int(os.getenv("PGPORT", "5432"))
    pg_database: str = os.getenv("PGDATABASE", "agentflow")
    pg_user: str = os.getenv("PGUSER", "agentflow")
    pg_password: str = os.getenv("PGPASSWORD", "agentflow_dev_change_me")
    redis_host: str = os.getenv("REDIS_HOST", "localhost")
    redis_port: int = int(os.getenv("REDIS_PORT", "6379"))
    redis_password: str = os.getenv("REDIS_PASSWORD", "redis_dev_change_me")
    crash_enabled: bool = _bool("DEMO_CRASH_ENABLED")
    fixture_delay: float = float(os.getenv("FIXTURE_DELAY_SECONDS", "1"))
    lease_seconds: int = int(os.getenv("NODE_LEASE_SECONDS", "15"))
    dispatcher_interval: float = float(os.getenv("DISPATCH_INTERVAL_SECONDS", "1"))
    cors_origins: tuple[str, ...] = tuple(x.strip() for x in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if x.strip())
    gemini_api_key: str = field(default=os.getenv("GEMINI_API_KEY", ""), repr=False)
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    live_job_boards: str = os.getenv("LIVE_JOB_BOARDS", "")
    llm_input_usd_per_million: float | None = _price("LLM_INPUT_USD_PER_MILLION")
    llm_output_usd_per_million: float | None = _price("LLM_OUTPUT_USD_PER_MILLION")
    @property
    def broker_url(self):
        auth = ":" + quote(self.redis_password, safe="") + "@" if self.redis_password else ""
        return f"redis://{auth}{self.redis_host}:{self.redis_port}/0"

settings = Settings()
if not (6 <= settings.lease_seconds <= 300 and 0 <= settings.fixture_delay <= 30 and 0.2 <= settings.dispatcher_interval <= 30):
    raise ValueError("Invalid lease, fixture delay or dispatcher interval")
