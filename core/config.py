"""规则配置加载：把 rules.yaml 读成可热替换的配置对象，所有模块共用一份单例。"""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Any, Dict

import yaml

from utils.paths import safe_join

_DEFAULT_CONFIG_PATH = safe_join(Path(__file__).resolve().parent.parent, "config", "rules.yaml")

_lock = threading.Lock()
_cache: Dict[str, Any] = {}


class Rules:
    """规则配置的只读访问器。"""

    def __init__(self, data: Dict[str, Any]):
        self._data = data or {}

    def get(self, *keys: str, default: Any = None) -> Any:
        cur: Any = self._data
        for k in keys:
            if not isinstance(cur, dict):
                return default
            cur = cur.get(k, default)
            if cur is None:
                return default
        return cur

    @property
    def material_types(self) -> Dict[str, Any]:
        return self._data.get("material_types", {})

    @property
    def raw(self) -> Dict[str, Any]:
        return self._data


def load_rules(config_path: str | Path | None = None, force: bool = False) -> Rules:
    """加载并缓存规则配置。支持 force 重新读取(测试用)。"""
    path = str(config_path or _DEFAULT_CONFIG_PATH)
    with _lock:
        if path in _cache and not force:
            return _cache[path]
        with open(path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        rules = Rules(data)
        _cache[path] = rules
        return rules
