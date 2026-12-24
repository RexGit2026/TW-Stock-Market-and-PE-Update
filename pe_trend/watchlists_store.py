# -*- coding: utf-8 -*-
"""
台美股 PE 趨勢模組 — watchlists.json 持久化存取
"""

import os
from typing import Optional

from .cache_store import atomic_write_json, read_json_file
from .config import WATCHLISTS_PATH


def has_watchlists_file() -> bool:
    return os.path.isfile(WATCHLISTS_PATH)


def load_watchlists() -> Optional[dict]:
    return read_json_file(WATCHLISTS_PATH)


def save_watchlists(payload: dict) -> dict:
    if not isinstance(payload, dict) or not isinstance(payload.get("groups"), list):
        raise ValueError("格式錯誤：缺少 groups 陣列")
    atomic_write_json(WATCHLISTS_PATH, payload)
    return {
        "group_count": len(payload["groups"]),
        "updated_at": payload.get("updatedAt"),
    }
