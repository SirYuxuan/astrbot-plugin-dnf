"""Persistent alliance identity bindings and live monthly DKP."""

import asyncio
import math
from datetime import datetime
from uuid import UUID
from zoneinfo import ZoneInfo

import requests


class DkpFeature:
    RANKING_CORPORATION = "Infinite Stars Consortium"
    RANKING_PAGE_SIZE = 10
    FILENAME = "dkp_identity_bindings.json"
    BINDING_HINT = (
        "请前往联盟网站 https://www.cs-eve.com/ 获取个人 ID，"
        "使用 /dkp 个人ID 绑定（也支持 #dkp）。"
    )

    def __init__(self, client, store):
        self.client = client
        self.store = store
        saved = store.load(self.FILENAME, {})
        self.bindings = {
            key: str(UUID(value))
            for key, value in (saved.items() if isinstance(saved, dict) else ())
            if isinstance(key, str) and isinstance(value, str) and self.valid_id(value)
        }

    @staticmethod
    def valid_id(value):
        try:
            return str(UUID(value)) == value.lower()
        except (ValueError, AttributeError, TypeError):
            return False

    async def handle(self, message, identity_key, actor):
        parts = message.strip().split()
        if not parts or parts[0].lstrip('/#').casefold() != "dkp" or len(parts) > 2:
            return "用法：/dkp 查询，/dkp 个人ID 绑定。"
        if not actor or not identity_key or identity_key.endswith(":"):
            return "无法识别当前平台账号，请稍后重试。"
        if len(parts) == 2:
            if not self.valid_id(parts[1]):
                return "个人 ID 格式不正确，应为联盟网站提供的 UUID。\n" + self.BINDING_HINT
            entries = {**self.bindings, identity_key: str(UUID(parts[1]))}
            try:
                self.store.save(self.FILENAME, entries)
            except OSError:
                return "联盟个人 ID 保存失败，请稍后重试。"
            self.bindings = entries
            return "已绑定联盟个人 ID，发送 /dkp 查询本月 DKP。"
        user_id = self.bindings.get(identity_key)
        if not user_id:
            return self.BINDING_HINT
        now = datetime.now(ZoneInfo("Asia/Shanghai"))
        try:
            rows = await asyncio.to_thread(self.client.query, now.year, now.month)
            matches = [row for row in rows if isinstance(row, dict)
                       and str(row.get("user_id", "")).lower() == user_id]
            if not matches:
                return (f"{now.year}-{now.month:02d} 月榜中暂无你的 DKP 记录。\n"
                        "请确认绑定的个人 ID 和联盟范围；无记录不代表累计 DKP 为 0。")
            if len(matches) != 1:
                raise ValueError("重复个人 ID")
            return self.format_response(matches[0], now.year, now.month)
        except requests.HTTPError as exc:
            if exc.response is not None and exc.response.status_code in {401, 403}:
                return "DKP 接口鉴权失败，请管理员更新 Token 或检查联盟范围。"
            return "DKP 查询失败，请稍后重试。"
        except (requests.RequestException, ValueError, TypeError):
            return "DKP 查询失败，请稍后重试，或请管理员检查接口配置。"

    @staticmethod
    def format_response(data, year, month):
        amounts = []
        for field in ("total_dkp", "overall_dkp"):
            value = data.get(field)
            if type(value) not in (int, float) or not math.isfinite(value):
                raise ValueError("DKP 数值无效")
            amounts.append(f"{value:,}")
        nickname = " ".join(str(data.get("user_name") or "未设置昵称").split())
        character = " ".join(str(data.get("main_character_name") or "未设置").split())
        return (f"【个人 DKP】\n昵称：{nickname}\n主角色：{character}\n统计月份：{year:04d}-{month:02d}\n"
                f"本月 DKP：{amounts[0]}\n累计 DKP：{amounts[1]}")

    async def ranking(self, message):
        parts = message.strip().split()
        if len(parts) > 2 or (len(parts) == 2 and (
            not parts[1].isascii() or not parts[1].isdigit() or len(parts[1]) > 6
        )):
            return "用法：/dkprank [页码]，例如 /dkprank 2。"
        page = int(parts[1]) if len(parts) == 2 else 1
        if page < 1:
            return "页码必须大于 0。"
        now = datetime.now(ZoneInfo("Asia/Shanghai"))
        try:
            rows = await asyncio.to_thread(self.client.query, now.year, now.month)
            members = [row for row in rows if isinstance(row, dict) and
                       str(row.get("main_character_corporation", "")).strip().casefold()
                       == self.RANKING_CORPORATION.casefold()]
            if not members:
                return f"{now.year}-{now.month:02d} 暂无 {self.RANKING_CORPORATION} 的 DKP 排行数据。"
            for row in members:
                for field in ("total_dkp", "overall_dkp"):
                    value = row.get(field)
                    if type(value) not in (int, float) or not math.isfinite(value):
                        raise ValueError("DKP 数值无效")
            # Equal monthly scores share rank; names keep their display order stable.
            members.sort(key=lambda row: (
                -row["total_dkp"], str(row.get("main_character_name", "")).casefold(),
                str(row.get("user_id", "")),
            ))
            pages = (len(members) + self.RANKING_PAGE_SIZE - 1) // self.RANKING_PAGE_SIZE
            if page > pages:
                return f"页码超出范围，共 {pages} 页。"
            lines = [f"**ISC DKP · {now.year}-{now.month:02d}**",
                     f"{len(members)} 人 · {page}/{pages} 页", "",
                     "| 排名 | 昵称 | 本月 | 累计 |",
                     "| ---: | :--- | ---: | ---: |"]
            rank = 0
            previous = None
            start = (page - 1) * self.RANKING_PAGE_SIZE
            for index, row in enumerate(members):
                if row["total_dkp"] != previous:
                    rank = index + 1
                    previous = row["total_dkp"]
                if start <= index < start + self.RANKING_PAGE_SIZE:
                    name = " ".join(str(row.get("user_name") or "未设置昵称").split())[:40]
                    for char in ("&", "|", "<", ">", "\\", "`", "*", "_", "[", "]", "~"):
                        name = name.replace(char, f"&#{ord(char)};")
                    lines.append(f"| {rank} | {name} | {row['total_dkp']:,} | {row['overall_dkp']:,} |")
            if page < pages:
                lines.extend(["", f"下一页：/dkprank {page + 1}"])
            return "\n".join(lines)
        except requests.HTTPError as exc:
            if exc.response is not None and exc.response.status_code in {401, 403}:
                return "DKP 接口鉴权失败，请管理员更新 Token 或检查联盟范围。"
            return "DKP 排行查询失败，请稍后重试。"
        except (requests.RequestException, ValueError, TypeError):
            return "DKP 排行查询失败，请稍后重试，或请管理员检查接口配置。"
