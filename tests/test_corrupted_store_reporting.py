# Copyright (c) 2026 灵感引擎工坊 (bin1732)
# SPDX-License-Identifier: Apache-2.0

"""库本身坏了(WAL 回放失败)时,要说的是怎么修,不是"原因见服务日志"。

真实发生过:桌面端在写库时被杀掉,留下一个回放不了的写入日志,之后本地
库一直打不开。界面只说"原因见服务日志",用户既不知道怎么修,也不知道
把那个 .wal 挪走就能把大部分数据救回来 —— 而这两件事一个说清了,一个
没说,用户就只能删掉整个库(连数据一起丢)。

判据用合成输入验:DuckDB 那个"回放失败"的内部错误不好在测试里造出来
(造出来的是一段垃圾文件,DuckDB 会直接忽略它),所以认的是**消息里
那一句**,与异常类型无关。
"""

from __future__ import annotations

import pytest

# DuckDB 真的报的那句话(实测:桌面端被杀后留下的 WAL 就是这样打不开的)
DUCKDB_WAL_ERROR = (
    "INTERNAL Error: Failure while replaying WAL file "
    "'/tmp/x/duckdb/main.db.wal': Calling DatabaseManager::GetDefaultDatabase "
    "with no default database set"
)


class TestCorruptedStoreIsRecognized:
    def test_the_duckdb_message_is_recognized(self):
        from forgemind.core.data.storage import is_corrupted_store_error

        assert is_corrupted_store_error(Exception(DUCKDB_WAL_ERROR))

    def test_other_failures_are_not_corrupted(self):
        from forgemind.core.data.storage import (
            LocalStoreLockedError,
            is_corrupted_store_error,
        )

        assert not is_corrupted_store_error(Exception("Could not set lock on file"))
        assert not is_corrupted_store_error(LocalStoreLockedError())
        assert not is_corrupted_store_error(Exception("Table with name kline_daily does not exist"))

    def test_connecting_to_a_broken_store_says_how_to_fix_it(self, tmp_path, monkeypatch):
        """连接阶段就要认出来,并且说清动哪个文件、怎么动。"""
        import forgemind.core.data.storage as storage

        def _boom(*_args, **_kwargs):
            raise RuntimeError(DUCKDB_WAL_ERROR)

        monkeypatch.setattr(storage.duckdb, "connect", _boom)
        with pytest.raises(storage.LocalStoreCorruptedError) as exc:
            storage.DuckDBStorage(str(tmp_path / "main.db")).__enter__()

        message = str(exc.value)
        assert "main.db.wal" in message, f"要说清动哪个文件:{message}"
        assert "改名" in message, f"要说清怎么修:{message}"
        # 归资源类(退出码 4),但给的下一步与"被占着"不同
        assert storage.is_resource_error(exc.value)
        assert storage.resource_unavailable_reason(exc.value) == message
