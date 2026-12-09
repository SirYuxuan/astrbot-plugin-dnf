"""WeKnora Agent HTTP client; only public answer events reach the bot."""

import json
import time
from urllib.parse import quote, urlsplit

import requests


class WeknoraError(Exception):
    """A public, credential-free error suitable for a chat reply."""


class WeknoraSessionMissing(WeknoraError):
    """The server explicitly rejected a deleted/expired conversation."""


def read_answer(lines, deadline):
    parts = []
    frame = []
    size = 0
    for line in lines:
        if time.monotonic() > deadline:
            raise WeknoraError("Agent 回复超时，请稍后再试。")
        if isinstance(line, bytes):
            line = line.decode("utf-8")
        size += len(line)
        if size > 2_000_000:
            raise WeknoraError("Agent 返回内容过多，请缩小问题范围。")
        if line.startswith("data:"):
            frame.append(line[5:].lstrip())
        elif not line and frame:
            try:
                payload = json.loads("\n".join(frame))
            except ValueError:
                raise WeknoraError("Agent 返回了无效的流式数据。") from None
            frame = []
            if not isinstance(payload, dict):
                raise WeknoraError("Agent 返回了无效的流式数据。")
            kind = payload.get("response_type")
            if kind == "answer":
                content = payload.get("content", "")
                if isinstance(content, str):
                    parts.append(content)
            elif kind == "error":
                raise WeknoraError("Agent 暂时无法回答，请稍后再试。")
            elif kind in {"tool_approval_required", "mcp_oauth_required"}:
                raise WeknoraError("Agent 需要授权，请前往 WeKnora 网页完成操作。")
            elif kind == "complete":
                answer = "".join(parts).strip()
                if not answer:
                    raise WeknoraError("Agent 没有返回回答，请换个问法再试。")
                return answer
    raise WeknoraError("Agent 连接提前中断，请稍后再试。")


class WeknoraClient:
    def __init__(self, base_url, api_key, agent_id, timeout=120):
        base_url = base_url.strip().rstrip("/")
        parsed = urlsplit(base_url)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.netloc
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("WeKnora 服务地址无效")
        self.base_url = base_url if base_url.endswith("/api/v1") else base_url + "/api/v1"
        self.api_key = api_key.strip()
        self.agent_id = agent_id.strip()
        self.timeout = max(1, int(timeout))

    def create_session(self, title="机器人问答"):
        headers = {"X-API-Key": self.api_key, "Accept": "application/json"}
        try:
            with requests.post(
                self.base_url + "/sessions",
                headers=headers,
                json={"title": title},
                timeout=(10, self.timeout),
                allow_redirects=False,
            ) as response:
                self._check_status(response.status_code)
                payload = response.json()
            data = payload.get("data") if isinstance(payload, dict) else None
            session_id = data.get("id") if isinstance(data, dict) else None
            if not isinstance(session_id, str) or not session_id:
                raise WeknoraError("Agent 创建会话失败，请稍后再试。")
            return session_id
        except (requests.RequestException, ValueError):
            raise WeknoraError("Agent 创建会话失败，请稍后再试。") from None

    def rename_session(self, session_id, title):
        try:
            with requests.put(
                self.base_url + "/sessions/" + quote(session_id, safe=""),
                headers={"X-API-Key": self.api_key, "Accept": "application/json"},
                json={"title": title},
                timeout=(10, self.timeout),
                allow_redirects=False,
            ) as response:
                if response.status_code in {404, 410}:
                    raise WeknoraSessionMissing("Agent 会话已失效。")
                self._check_status(response.status_code)
        except requests.RequestException:
            raise WeknoraError("Agent 更新会话标题失败，请稍后再试。") from None

    def ask(self, query, session_id=None):
        deadline = time.monotonic() + self.timeout
        headers = {"X-API-Key": self.api_key, "Accept": "application/json"}
        try:
            session_id = session_id or self.create_session()
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise WeknoraError("Agent 回复超时，请稍后再试。")
            with requests.post(
                self.base_url + "/agent-chat/" + quote(session_id, safe=""),
                headers={**headers, "Accept": "text/event-stream"},
                # QQ cannot resolve authenticated resource:// handles. Let WeKnora
                # sign image/file links rather than exposing the API key to clients.
                params={"resource_urls": "public"},
                json={
                    "query": query,
                    "agent_id": self.agent_id,
                    "agent_enabled": True,
                    "disable_title": True,
                },
                stream=True,
                timeout=(10, remaining),
                allow_redirects=False,
            ) as response:
                if response.status_code in {404, 410}:
                    raise WeknoraSessionMissing("Agent 会话已失效。")
                self._check_status(response.status_code)
                if "text/event-stream" not in response.headers.get("Content-Type", ""):
                    raise WeknoraError("Agent 返回格式异常，请检查服务地址和版本。")
                return read_answer(response.iter_lines(), deadline)
        except (requests.RequestException, ValueError, UnicodeError):
            # Never expose upstream bodies, request headers or URLs containing secrets.
            raise WeknoraError("Agent 连接失败或超时，请稍后再试。") from None

    @staticmethod
    def _check_status(status):
        if status in {401, 403}:
            raise WeknoraError("Agent 鉴权失败，请管理员检查 API Key 和聊天权限。")
        if status == 429:
            raise WeknoraError("Agent 请求过于频繁，请稍后再试。")
        if not 200 <= status < 300:
            raise WeknoraError(f"Agent 服务暂时不可用（HTTP {status}），请稍后再试。")
