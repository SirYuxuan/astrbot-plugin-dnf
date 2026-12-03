"""保存用户为当前平台账号填写的 QQ；平台标识始终来自事件。"""

import re

from ...core.storage import JsonFileStore


class QqIdentityFeature:
    FILENAME = "qq_identity_bindings.json"
    USAGE = "用法：/bind QQ号，例如 /bind 1718018032（也支持 #bind）"

    def __init__(self, store: JsonFileStore):
        self.store = store
        saved = store.load(self.FILENAME, {})
        self.entries = {
            key: value
            for key, value in (saved.items() if isinstance(saved, dict) else ())
            if isinstance(key, str)
            and isinstance(value, str)
            and re.fullmatch(r"[1-9][0-9]{4,11}", value)
        }

    def bindings(self, configured):
        configured = configured if isinstance(configured, (list, tuple)) else []
        # 管理员配置优先，避免与已有的用户填写记录产生冲突。
        fixed_keys = {str(item).partition("=")[0].strip() for item in configured}
        return list(configured) + [
            f"{key}={qq}" for key, qq in self.entries.items() if key not in fixed_keys
        ]

    async def bind(self, message, identity_key, actor, configured=(), direct_qq=None):
        parts = message.strip().split()
        if len(parts) != 2 or parts[0] not in {"/bind", "#bind", "bind"}:
            return self.USAGE
        qq = parts[1]
        if not re.fullmatch(r"[1-9][0-9]{4,11}", qq):
            return "QQ 号格式不正确，请输入 5–12 位、不以 0 开头的数字。\n" + self.USAGE
        if not actor or not identity_key or identity_key.endswith(":"):
            return "无法识别当前平台账号，请稍后重试。"
        if direct_qq:
            return (
                "当前平台已直接提供你的 QQ，无需绑定。"
                if direct_qq == qq
                else "当前平台已提供真实 QQ，不能绑定为其他 QQ。"
            )
        configured = configured if isinstance(configured, (list, tuple)) else []
        fixed = [str(item).partition("=") for item in configured]
        if any(key.strip() == identity_key and sep for key, sep, value in fixed):
            return "当前账号已有管理员配置的 QQ 映射，请联系管理员修改。"
        if self.entries.get(identity_key) == qq:
            return f"当前账号已绑定 QQ：{qq}，无需重复绑定。"
        entries = {**self.entries, identity_key: qq}
        self.store.save(self.FILENAME, entries)
        self.entries = entries
        return f"已绑定 QQ：{qq}\n现在可以使用 /pap、/rat、/info 等指令。\n角色仍需在 https://dijiuren.top 绑定。"
