import hashlib
import json
import random
from datetime import datetime
from decimal import Decimal
from uuid import UUID

def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()).hexdigest()

def retry_delay(attempt: int, jitter=None) -> float:
    jitter = random.uniform(0, 1) if jitter is None else max(0, min(1, jitter))
    return min(60, 2 ** min(attempt, 6) + jitter)

def json_default(value):
    if isinstance(value, (UUID, Decimal)):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    raise TypeError(type(value).__name__)
