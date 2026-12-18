from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler

from .config import LOG_PATH, STATE_DIR

_configured = False


def get_logger(cfg: dict) -> logging.Logger:
    global _configured
    log = logging.getLogger("linktamer")
    if _configured:
        return log
    log.setLevel(logging.INFO)
    if cfg["settings"].get("log_enabled", True):
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        h = RotatingFileHandler(LOG_PATH, maxBytes=256_000, backupCount=3, encoding="utf-8")
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        log.addHandler(h)
    else:
        log.addHandler(logging.NullHandler())
    _configured = True
    return log
