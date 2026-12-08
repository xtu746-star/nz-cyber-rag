"""Privacy-safe logs for the web app.

Each event is one JSON line on standard output. Azure Container Apps sends
standard output to Log Analytics. The question text is never logged, so the logs
hold nothing personal that a user might type.
"""
import json
import logging
import sys
from datetime import datetime, timezone

logger = logging.getLogger("nzrag")
if not logger.handlers:
    _handler = logging.StreamHandler(sys.stdout)
    _handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(_handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False


def log_event(event: str, **fields) -> dict:
    record = {"time": datetime.now(timezone.utc).isoformat(timespec="seconds"), "event": event, **fields}
    logger.info(json.dumps(record, ensure_ascii=False))
    return record
