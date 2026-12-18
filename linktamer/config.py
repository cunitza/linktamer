"""Конфигурация: ~/.config/linktamer/config.json (атомарная запись)."""
from __future__ import annotations

import json
import os
import uuid
from pathlib import Path

from . import __version__ as VERSION

APP_ID = "dev.linktamer"

CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "linktamer"
CONFIG_PATH = CONFIG_DIR / "config.json"
STATE_DIR = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state")) / "linktamer"
LOG_PATH = STATE_DIR / "linktamer.log"


def new_id() -> str:
    return uuid.uuid4().hex[:8]


def defaults() -> dict:
    return {
        "version": 1,
        "settings": {
            "theme": "system",              # system | dark | light
            "fallback_browser": "",         # id браузера
            "ask_when_no_match": True,      # показывать окно выбора
            "picker_timeout": 0,            # сек; 0 = ждать вечно
            "picker_remember": True,        # флажок «запомнить для домена»
            "source_detection": True,       # определять приложение-источник
            "log_enabled": True,
            "extra_schemes": [],            # доп. разрешённые схемы, напр. ["mailto"]
        },
        "rules": [],
        "browsers": {"custom": [], "hidden": []},
        "previous_default": "",
    }


def normalize(data: dict) -> dict:
    base = defaults()
    if not isinstance(data, dict):
        return base
    base["settings"].update(data.get("settings") or {})
    base["rules"] = [r for r in (data.get("rules") or []) if isinstance(r, dict)]
    br = data.get("browsers") or {}
    base["browsers"]["custom"] = br.get("custom") or []
    base["browsers"]["hidden"] = br.get("hidden") or []
    base["previous_default"] = data.get("previous_default", "")
    return base


def load_config() -> dict:
    if CONFIG_PATH.is_file():
        try:
            return normalize(json.loads(CONFIG_PATH.read_text(encoding="utf-8")))
        except (json.JSONDecodeError, OSError):
            # битый конфиг не должен ломать открытие ссылок
            try:
                CONFIG_PATH.rename(CONFIG_PATH.with_suffix(".json.bad"))
            except OSError:
                pass
    return defaults()


def save_config(cfg: dict) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, CONFIG_PATH)
