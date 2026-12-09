"""Read the public personal DKP report."""

import os

import requests


class DkpClient:
    DEFAULT_URL = "https://go.cs-eve.com/dkp/rankings/monthly"

    def __init__(self, url=DEFAULT_URL, timeout=15, token="", scope_id=""):
        self.url = url.strip()
        self.timeout = max(1, timeout)
        self.token = token.strip() or os.environ.get("DKP_API_TOKEN", "").strip()
        self.scope_id = scope_id.strip()

    def query(self, year, month):
        if not self.token or not self.scope_id:
            raise ValueError("DKP 鉴权未配置")
        response = requests.get(
            self.url, params={"year": year, "month": month},
            headers={"Authorization": f"Bearer {self.token}",
                     "X-Management-Scope": self.scope_id,
                     "Referer": "https://www.cs-eve.com/", "Accept-Language": "zh"},
            timeout=self.timeout, allow_redirects=False,
        )
        response.raise_for_status()
        if response.status_code != 200:
            raise ValueError("DKP 接口状态异常")
        payload = response.json()
        if not isinstance(payload, list):
            raise ValueError("DKP 接口数据无效")
        return payload
