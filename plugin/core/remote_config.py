"""Nacos configuration snapshots, validation, and serialized application reloads."""

import asyncio
import hashlib
import json
import logging
import time
from contextlib import asynccontextmanager
from copy import deepcopy
from urllib.parse import urlsplit

import requests
import yaml

from .config import ConfigError, PluginConfig, validate_config

logger = logging.getLogger(__name__)
SECRET_FIELDS = {("weknora", "api_key"), ("dkp", "token")}


def effective_config(local, remote):
    if not isinstance(remote, dict) or "nacos" in remote:
        raise ConfigError("远程配置不能修改 Nacos 连接设置。")
    for section, key in SECRET_FIELDS:
        if isinstance(remote.get(section), dict) and key in remote[section]:
            raise ConfigError("API Key 和 Token 请保留在 AstrBot 本地配置。")
    validate_config(remote)
    merged = deepcopy(local)
    for section, values in remote.items():
        if isinstance(values, dict):
            merged.setdefault(section, {}).update(values)
        else:
            merged[section] = values
    validate_config(merged)
    return PluginConfig(merged)


class NacosClient:
    """HTTP API used by the deployed Nacos 3 console (no SDK/gRPC dependency)."""

    def __init__(self, options):
        self.options = options
        self.base = options["server_url"].strip().rstrip("/")
        url = urlsplit(self.base)
        if (
            url.scheme != "https"
            or not url.hostname
            or url.username
            or url.password
            or url.query
            or url.fragment
        ):
            raise ConfigError("Nacos 地址必须是有效的 HTTPS 地址。")
        self.token = ""
        self.expires_at = 0

    def _login(self):
        try:
            r = requests.post(
                self.base + "/v3/auth/user/login",
                data={"username": self.options["username"], "password": self.options["password"]},
                timeout=(5, 15),
                allow_redirects=False,
            )
            if r.status_code != 200:
                raise ConfigError("Nacos 登录失败，请检查连接与凭据。")
            body = r.json()
            data = body.get("data", body)
            token = data.get("accessToken")
            if not isinstance(token, str) or not token:
                raise ConfigError("Nacos 登录失败，请检查连接与凭据。")
            self.token = token
            self.expires_at = time.monotonic() + max(1, int(data.get("tokenTtl", 18000)) - 60)
        except (requests.RequestException, ValueError, TypeError):
            raise ConfigError("Nacos 登录连接失败。") from None

    def fetch(self):
        try:
            for attempt in range(2):
                if not self.token or time.monotonic() >= self.expires_at:
                    self._login()
                with requests.get(
                    self.base + "/v3/console/cs/config",
                    headers={"accessToken": self.token},
                    params={
                        "namespaceId": self.options["namespace_id"],
                        "groupName": self.options["group"],
                        "dataId": self.options["data_id"],
                    },
                    timeout=(5, 15),
                    allow_redirects=False,
                    stream=True,
                ) as r:
                    if r.status_code in {401, 403} and not attempt:
                        self.token = ""
                        continue
                    if r.status_code != 200:
                        raise ConfigError("Nacos 配置读取失败，请检查权限和配置是否存在。")
                    chunks, size = [], 0
                    for chunk in r.iter_content(65536):
                        size += len(chunk)
                        if size > 1_000_000:
                            raise ConfigError("Nacos 配置过大。")
                        chunks.append(chunk)
                    body = json.loads(b"".join(chunks))
                    if body.get("code") != 0 or not isinstance(body.get("data"), dict):
                        raise ConfigError("Nacos 配置读取失败。")
                    raw = yaml.safe_load(body["data"]["content"])
                    if not isinstance(raw, dict):
                        raise ConfigError("Nacos 配置必须是 YAML 对象。")
                    return raw
            raise ConfigError("Nacos 鉴权失败。")
        except (requests.RequestException, ValueError, KeyError, TypeError, yaml.YAMLError):
            raise ConfigError("Nacos 配置连接失败或 YAML 格式无效。") from None


class ConfigurationManager:
    CACHE = "nacos_config_cache.json"

    def __init__(self, local, store, apply):
        self.local = local.snapshot()
        self.current = local
        self.store = store
        self.apply = apply
        self.options = self.local["nacos"]
        self.enabled = self.options["enabled"]
        self.version = ""
        self.last_error = ""
        self.client = None
        if self.enabled:
            try:
                validate_config({"nacos": self.options})
                self.client = NacosClient(self.options)
            except ConfigError as exc:
                self.last_error = str(exc)
        self._reload_lock = asyncio.Lock()
        self._condition = asyncio.Condition()
        self._active = 0
        self._changing = False
        self._watcher = None
        self._stopping = False
        self.scope = hashlib.sha256(
            json.dumps(
                [
                    self.options["server_url"],
                    self.options["namespace_id"],
                    self.options["group"],
                    self.options["data_id"],
                    self.options["username"],
                ]
            ).encode()
        ).hexdigest()

    @asynccontextmanager
    async def operation(self):
        async with self._condition:
            await self._condition.wait_for(lambda: not self._changing)
            self._active += 1
        try:
            yield
        finally:
            async with self._condition:
                self._active -= 1
                self._condition.notify_all()

    async def _install(self, remote):
        candidate = effective_config(self.local, remote)
        version = hashlib.sha256(json.dumps(remote, sort_keys=True).encode()).hexdigest()[:12]
        if version == self.version:
            return False
        async with self._condition:
            self._changing = True
            try:
                await self._condition.wait_for(lambda: self._active == 0)
                await self.apply(candidate)
                self.current = candidate
                self.version = version
            finally:
                self._changing = False
                self._condition.notify_all()
        return True

    async def reload(self):
        if not self.enabled:
            return "Nacos 未启用，请先配置连接信息并重载插件。"
        if self.client is None:
            return self.last_error
        async with self._reload_lock:
            try:
                remote = await asyncio.to_thread(self.client.fetch)
                changed = await self._install(remote)
                self.last_error = ""
                if changed:
                    logger.info("Nacos 配置已加载，版本：%s", self.version)
                try:
                    self.store.save(self.CACHE, {"scope": self.scope, "config": remote})
                except OSError:
                    logger.warning("Nacos 配置已生效，但本地缓存保存失败")
                return (
                    f"配置已加载（{self.version}）。"
                    if changed
                    else f"配置无变化（{self.version}）。"
                )
            except Exception as exc:
                self.last_error = (
                    str(exc) if isinstance(exc, ConfigError) else "配置应用失败，已保留原配置。"
                )
                logger.warning("Nacos 配置更新失败：%s", self.last_error)
                return self.last_error

    async def start(self):
        if not self.enabled or self.client is None or self._watcher:
            return
        await self.reload()
        if not self.version:
            cached = self.store.load(self.CACHE, {})
            if isinstance(cached, dict) and cached.get("scope") == self.scope:
                try:
                    await self._install(cached["config"])
                except Exception:
                    logger.warning("Nacos 本地缓存无法应用，继续使用本地配置")
        if self.options["auto_reload"]:
            self._watcher = asyncio.create_task(self._watch(), name="plugin:nacos")

    async def _watch(self):
        while not self._stopping:
            await asyncio.sleep(max(30, self.options["poll_interval_seconds"]))
            await self.reload()

    async def stop(self):
        self._stopping = True
        if self._watcher:
            self._watcher.cancel()
            await asyncio.gather(self._watcher, return_exceptions=True)
            self._watcher = None
