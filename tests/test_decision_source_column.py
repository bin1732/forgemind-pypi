# Copyright (c) 2026 灵感引擎工坊 (bin1732)
# SPDX-License-Identifier: Apache-2.0
"""论点的来源要一路落到库里。

多空论点可能是模型写的措辞,也可能是规则的。落库之后还分不出来的话,
从库里读这份决策的人(界面、二次分析、复盘)就没法判断它是模型说的
还是规则说的 —— 而这两种的可信度并不一样。

这些用例盯住:写进去带 source、读出来还在、老行(补列之前落的)读成
rule。
"""

from __future__ import annotations

import pytest


@pytest.fixture
def store(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    monkeypatch.setenv("FORGEMIND_DATA_DIR", str(data_dir))
    monkeypatch.setenv("FORGEMIND_DUCKDB_PATH", str(data_dir / "duckdb" / "main.db"))
    from forgemind.core.config.settings import get_settings

    get_settings.cache_clear()
    yield data_dir
    get_settings.cache_clear()


class TestSourceSurvivesTheRoundTrip:
    def test_it_is_written_and_read_back(self, store):
        from forgemind.core.data.storage import (
            load_latest_decisions,
            save_portfolio_decisions,
            save_portfolio_snapshot,
        )

        snap = save_portfolio_snapshot(_ctx())
        written = save_portfolio_decisions(
            snap,
            [
                {
                    "agent": "Bull",
                    "vote": "buy",
                    "score": 3.0,
                    "confidence": 0.6,
                    "thesis": "均线金叉且量能配合",
                    "evidence": None,
                    "source": "model",
                },
                {
                    "agent": "Bear",
                    "vote": "hold",
                    "score": 1.0,
                    "confidence": 0.3,
                    "thesis": "RSI 偏高",
                    "evidence": None,
                    "source": "rule",
                },
            ],
        )
        assert written == 2, written
        rows = {r["agent"]: r for r in load_latest_decisions()}
        assert rows["Bull"]["source"] == "model", rows["Bull"]
        assert rows["Bear"]["source"] == "rule", rows["Bear"]

    def test_an_old_row_without_the_column_reads_as_rule(self, store):
        """补列之前落的行读出来是 rule —— 那时的论点确实都是规则写的。"""
        from forgemind.core.data.storage import (
            DuckDBStorage,
            load_latest_decisions,
            save_portfolio_snapshot,
        )

        snap = save_portfolio_snapshot(_ctx())
        with DuckDBStorage() as db:
            db.execute(
                "INSERT INTO portfolio_decision "
                "(snapshot_id, agent, vote, score, confidence, thesis, evidence) "
                "VALUES (?, 'Bull', 'buy', 3.0, 0.6, '旧的一行', NULL)",
                [snap],
            )
        rows = {r["agent"]: r for r in load_latest_decisions()}
        assert rows["Bull"]["source"] == "rule", rows["Bull"]

    def test_a_table_without_the_column_still_reads(self, store):
        """这张表可能不是我们建的 —— 缺列时读不能炸。

        直接 SELECT 一个不存在的列会整条查询失败,于是连累同一张表里
        的其它数据都读不出来。缺了就当 rule。
        """
        from forgemind.core.data.storage import (
            DuckDBStorage,
            load_latest_decisions,
            save_portfolio_snapshot,
        )

        snap = save_portfolio_snapshot(_ctx())
        with DuckDBStorage() as db:
            db.execute("DROP TABLE portfolio_decision")
            db.execute(
                "CREATE TABLE portfolio_decision ("
                "snapshot_id VARCHAR, agent VARCHAR, vote VARCHAR, score DOUBLE, "
                "confidence DOUBLE, thesis VARCHAR, evidence VARCHAR)"
            )
            db.execute(
                "INSERT INTO portfolio_decision VALUES "
                f"('{snap}', 'Bull', 'buy', 3.0, 0.6, '老表里的一行', NULL)"
            )
        rows = {r["agent"]: r for r in load_latest_decisions()}
        assert rows["Bull"]["thesis"] == "老表里的一行", rows
        assert rows["Bull"]["source"] == "rule", rows

    def test_the_column_exists_on_an_old_database(self, store):
        """老库补列 —— 补不上要报出来,不能静默。"""
        from forgemind.core.data.storage import DuckDBStorage, init_duckdb

        init_duckdb()
        with DuckDBStorage() as db:
            cols = set(db.query_df("SELECT * FROM portfolio_decision LIMIT 0").columns)
        assert "source" in cols, cols


def _ctx():
    from forgemind.core.agents.portfolio_context import (
        PortfolioContext,
        PortfolioPosition,
    )

    return PortfolioContext(
        cash=100_000.0,
        positions=[PortfolioPosition(symbol="600519", quantity=100, avg_price=1500.0)],
    )
