# Copyright (c) 2026 灵感引擎工坊 (bin1732)
# SPDX-License-Identifier: Apache-2.0

"""回测的数据来源要跟着指标一起落盘。

真出现过:库里没有该标的的 K 线时,命令会用随机合成的行情跑一遍(输出里
写着"模拟数据,非真实市场"),并把指标落盘 —— 而落盘的那一行**没有记录
数据来源**。于是桌面那块"最近一次回测"面板读到的是合成行情跑出来的
Sharpe,显示得跟真回测一模一样:随机游走被当成了回测结论。

这一列不落,合成与真实在读的人眼里就没有区别。

库路径由 tests/conftest.py 的隔离夹具给(每个用例一个 tmp_path/test.db),
子进程继承同一个环境变量,两边看的是同一个库。
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

# 子进程的工作目录用它;**不要**把仓根塞进 sys.path —— 同一进程里后面的
# 用例都看得见它,那一档"跑在发布构件上"就会 import 到源码树,等于白跑。
REPO = Path(__file__).resolve().parent.parent


def _run_backtest(*extra: str) -> str:
    """在空库上跑一次回测,返回它的输出。"""
    env = dict(os.environ)
    env["FORGEMIND_LOG_LEVEL"] = "ERROR"
    result = subprocess.run(
        [sys.executable, "-m", "forgemind.cli", "backtest",
         "--start", "2024-01-01", "--end", "2024-12-31", *extra],
        cwd=REPO,
        capture_output=True,
        text=True,
        timeout=900,
        env=env,
    )
    return result.stdout + result.stderr


class TestDataSourceSurvivesPersistence:
    def test_synthetic_run_is_stored_as_synthetic(self):
        """空库跑出来的(合成行情)那一次,读回来必须还带着"合成"这件事。"""
        out = _run_backtest("--symbol", "600519")
        assert "模拟数据" in out, f"输出里该说明用了合成行情:\n{out[-800:]}"

        from forgemind.core.data.storage import load_latest_backtest_run

        # 桌面那块面板读的就是"最近一次"(不带标的),合成那次的落库
        # 标的写的是 DEMO(合成行情没有真标的),所以这里也按"最近一次"读。
        latest = load_latest_backtest_run()
        assert latest is not None, "回测指标没有落盘"
        assert latest.get("data_source") == "synthetic", (
            f"合成行情跑出来的指标被记成了 {latest.get('data_source')!r} —— "
            "读的人会把它当成真实回测结果"
        )

    def test_explicit_real_source_is_stored(self):
        """真行情跑的那一次,来源要写成 real。"""
        from forgemind.core.data.storage import (
            load_latest_backtest_run,
            save_backtest_run,
        )

        save_backtest_run(
            symbol="600519",
            strategy="ma_cross",
            metrics={"total_return": 0.1, "sharpe": 1.0, "sortino": 1.2,
                     "max_drawdown": -0.05, "win_rate": 0.6, "n_trades": 5},
            data_source="real",
        )
        latest = load_latest_backtest_run("600519")
        assert latest is not None
        assert latest.get("data_source") == "real"

    def test_old_database_gets_the_column(self):
        """老库没有这一列 —— 建库流程要把它补上,不能因为读不到就报错。"""
        import duckdb

        from forgemind.core.config.settings import get_settings
        from forgemind.core.data.storage import init_duckdb

        db_path = get_settings().duckdb_path
        conn = duckdb.connect(db_path)
        conn.execute("CREATE TABLE backtest_run (run_id VARCHAR PRIMARY KEY)")
        conn.close()

        init_duckdb()
        conn = duckdb.connect(db_path)
        cols = [row[1] for row in conn.execute("PRAGMA table_info('backtest_run')").fetchall()]
        conn.close()
        assert "data_source" in cols, f"老库没补上这一列: {cols}"
