"""Persistent Agent history with serialized turns and explicit resets."""

import asyncio
import hashlib
import json
import os
import time
from contextlib import asynccontextmanager

from .client import WeknoraClient, WeknoraError, WeknoraSessionMissing


class WeknoraFeature:
    FILENAME = "weknora_sessions.json"

    def __init__(self, config, store=None):
        self.enabled = bool(config.get("weknora.enabled", False))
        self.config = config
        self.store = store
        self._active = 0
        self._queues = {}
        saved = store.load(self.FILENAME, {}) if store else {}
        self.sessions = {
            key: value for key, value in (saved.items() if isinstance(saved, dict) else ())
            if isinstance(key, str) and isinstance(value, dict)
            and isinstance(value.get("id"), str) and value["id"]
            and isinstance(value.get("used_at"), (int, float))
            and isinstance(value.get("scope"), str)
        }

    def _save(self):
        if self.store:
            self.store.save(self.FILENAME, self.sessions)

    @asynccontextmanager
    async def _turn(self, key):
        # No await between looking up the queue and incrementing its user count.
        if key not in self._queues:
            self._queues[key] = [asyncio.Lock(), 0]
        queue = self._queues[key]
        if queue[1] >= 5 or sum(q[1] for q in self._queues.values()) >= 64:
            if not queue[1]:
                del self._queues[key]
            raise WeknoraError("会话中排队的问题较多，请稍后再试。")
        queue[1] += 1
        try:
            async with queue[0]:
                yield
        finally:
            queue[1] -= 1
            if not queue[1]:
                del self._queues[key]

    @staticmethod
    async def _run(function, *args):
        # A cancelled event must not free the conversation while HTTP still runs.
        task = asyncio.create_task(asyncio.to_thread(function, *args))
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            try:
                await task
            except Exception:
                pass
            raise

    def _client(self):
        api_key = str(self.config.get("weknora.api_key", "")).strip() or os.environ.get(
            "WEKNORA_API_KEY", ""
        ).strip()
        base_url = str(self.config.get("weknora.base_url", "")).strip()
        agent_id = str(self.config.get("weknora.agent_id", "")).strip()
        if not all((api_key, base_url, agent_id)):
            raise WeknoraError("请管理员配置 WeKnora 服务地址、API Key 和 Agent ID。")
        client = WeknoraClient(
            base_url, api_key, agent_id,
            self.config.get("weknora.request_timeout_seconds", 120),
        )
        scope = hashlib.sha256(json.dumps(
            [client.base_url, agent_id], ensure_ascii=False,
        ).encode()).hexdigest()
        return client, scope

    async def ask(self, query, conversation_key, title="机器人问答"):
        if not conversation_key:
            return "无法识别当前会话或用户，请稍后再试。"
        if len(query) > 8000:
            return "问题过长，请控制在 8000 字以内。"
        try:
            async with self._turn(conversation_key):
                if self._active >= 4:
                    return "Agent 正忙，请稍后再试。"
                client, scope = self._client()
                self._active += 1
                try:
                    entry = self.sessions.get(conversation_key)
                    if entry and entry["scope"] != scope:
                        legacy_key = str(self.config.get("weknora.api_key", "")).strip() or os.environ.get("WEKNORA_API_KEY", "").strip()
                        legacy_scope = hashlib.sha256(json.dumps(
                            [client.base_url, legacy_key, str(self.config.get("weknora.agent_id", "")).strip()],
                            ensure_ascii=False,
                        ).encode()).hexdigest()
                        if entry["scope"] == legacy_scope:
                            entry["scope"] = scope
                        else:
                            return "Agent 服务地址或助手已变化，请发送 /new 开始新对话。"
                    if not entry:
                        if len(self.sessions) >= 1000 and conversation_key not in self.sessions:
                            return "Agent 会话数量较多，请稍后再试。"
                        entry = await self._new_session(client, conversation_key, scope, title)
                    try:
                        if entry.get("title") != title:
                            await self._run(client.rename_session, entry["id"], title)
                            entry["title"] = title
                        answer = await self._run(client.ask, query, entry["id"])
                    except WeknoraSessionMissing:
                        return "原会话已失效，请发送 /new 开始新对话。"
                    finally:
                        entry["used_at"] = time.time()
                        self._save()
                    if len(answer) > 12000:
                        answer = answer[:12000] + "\n\n（回答过长，已截断）"
                    return answer
                finally:
                    self._active -= 1
        except WeknoraError as exc:
            return str(exc)
        except ValueError:
            return "WeKnora 配置无效，请管理员检查服务地址和超时设置。"
        except OSError:
            return "Agent 会话状态保存失败，请稍后再试。"

    async def _new_session(self, client, key, scope, title):
        entry = {
            "id": await self._run(client.create_session, title),
            "used_at": time.time(), "scope": scope, "title": title,
        }
        self.sessions[key] = entry
        self._save()
        return entry

    async def reset(self, conversation_key):
        if not conversation_key:
            return "无法识别当前会话或用户，请稍后再试。"
        try:
            async with self._turn(conversation_key):
                self.sessions.pop(conversation_key, None)
                self._save()
            return "已开始新的 Agent 对话，下一条 /问题将不再携带之前的上下文。"
        except WeknoraError as exc:
            return str(exc)
        except OSError:
            return "Agent 会话重置保存失败，请稍后再试。"
