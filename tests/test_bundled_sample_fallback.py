# Copyright (c) 2026 灵感引擎工坊 (bin1732)
# SPDX-License-Identifier: Apache-2.0

"""库里没有这个标的的行情时,接口给包内置的真实历史样本 —— 并标明它。

真出现过:刚装上、还没跑过 etl 的用户,桌面端 K 线是一片空白("本地没有
任何行情数据"),而包里明明带着一份真实历史样本 —— 命令行的 demo 用的就是
它。同一份包,两个界面给两种答案,新用户只能以为自己装坏了。

但样本是**样本**:status 与 data_source 都要写明,别的标的一根都不给
(不能拿不相干的行情充数)。
"""

from __future__ import annotations

import asyncio
import json


def _call(args: dict) -> dict:
    from forgemind.mcp.server import ForgeMindMCPServer

    async def _run() -> dict:
        server = ForgeMindMCPServer()
        req = {
            "jsonrpc": "2.0",
            "id": "t1",
            "method": "tools/call",
            "params": {"name": "get_kline", "arguments": args},
        }
        resp = await server.handle_request(req)
        return json.loads(resp["result"]["content"][0]["text"])

    return asyncio.run(_run())


class TestBundledSampleFallback:
    def test_sample_symbol_gets_the_bundled_sample(self):
        body = _call({"symbol": "600519", "limit": 10})
        assert body.get("status") == "bundled_sample", body
        assert body.get("data_source") == "bundled_sample", body
        assert len(body.get("bars") or []) > 0, "样本要给的是真行情,不是空数组"
        first = body["bars"][0]
        assert first.get("date") and first.get("close") is not None, first

    def test_other_symbols_get_nothing(self):
        """样本只覆盖那一个标的 —— 别的标的一根都不给。"""
        body = _call({"symbol": "000001", "limit": 10})
        assert body.get("status") in ("no_data", "empty"), body
        assert not body.get("bars"), body

    def test_sample_is_labelled_as_not_the_users_data(self):
        body = _call({"symbol": "600519", "limit": 10})
        message = body.get("message") or ""
        assert "样本" in message, f"要说清给的是样本:{message}"
        assert "forgemind etl" in (body.get("hint") or ""), body
