# AstrBot's schema is the authoritative model for fields, defaults, and UI metadata.
# Loading it also ensures releases cannot silently drift from the dashboard schema.
import json
from copy import deepcopy
from pathlib import Path
from typing import Any

CONFIG_SCHEMA = json.loads((Path(__file__).resolve().parents[2] / "_conf_schema.json").read_text())
DEFAULT_CONFIG = {
    section: {key: deepcopy(field["default"]) for key, field in model["items"].items()}
    for section, model in CONFIG_SCHEMA.items()
}


class ConfigError(Exception):
    """Safe to display; never includes remote content or credentials."""


def validate_config(raw):
    """Reject unknown keys and wrong types before building any live clients."""
    if not isinstance(raw, dict):
        raise ConfigError("配置必须是 YAML 对象。")

    types = {"bool": bool, "int": int, "float": float, "list": list, "string": str}
    for section, values in raw.items():
        if section not in CONFIG_SCHEMA:
            raise ConfigError("配置包含未知字段。")
        if not isinstance(values, dict):
            raise ConfigError(f"配置字段类型错误：{section}")
        fields = CONFIG_SCHEMA[section]["items"]
        for key, value in values.items():
            if key not in fields:
                raise ConfigError("配置包含未知字段。")
            field = fields[key]
            expected = types[field["type"]]
            path = f"{section}.{key}"
            if type(value) is not expected and not (expected is float and type(value) is int):
                raise ConfigError(f"配置字段类型错误：{path}")
            if expected is list:
                sample = field["default"]
                item_type = type(sample[0]) if sample else str
                if any(type(v) is not item_type for v in value):
                    raise ConfigError(f"配置列表类型错误：{path}")
            elif key.endswith(("seconds", "threshold", "limit")) and expected in (int, float):
                if not 0 < value <= 604800:
                    raise ConfigError(f"配置数值超出范围：{path}")
            elif key == "check_hour" and not 0 <= value <= 23:
                raise ConfigError("检查小时必须在 0 到 23 之间。")
            elif key == "notify_umo" and value:
                from .identity import NotificationTarget

                try:
                    NotificationTarget.from_umo(value)
                except ValueError:
                    raise ConfigError("推送 UMO 格式错误。") from None

    return raw


class PluginConfig:
    def __init__(self, raw_config: Any = None):
        self._config = deepcopy(DEFAULT_CONFIG)
        if raw_config:
            self._merge(self._config, self._to_plain_dict(raw_config))

    def snapshot(self) -> dict:
        return deepcopy(self._config)

    def get(self, path: str, default: Any = None) -> Any:
        current = self._config
        for part in path.split("."):
            if not isinstance(current, dict) or part not in current:
                return default
            current = current[part]
        return current

    def _merge(self, target: dict, source: dict) -> None:
        for key, value in source.items():
            if key not in target:
                continue
            if isinstance(target.get(key), dict):
                if isinstance(value, dict):
                    self._merge(target[key], value)
            else:
                target[key] = deepcopy(value)

    def _to_plain_dict(self, value: Any) -> dict:
        if isinstance(value, dict):
            return value
        if hasattr(value, "data") and isinstance(value.data, dict):
            return value.data
        if hasattr(value, "to_dict"):
            data = value.to_dict()
            return data if isinstance(data, dict) else {}
        return {}
