# Copyright (c) 2026 灵感引擎工坊 (bin1732)
# SPDX-License-Identifier: Apache-2.0

"""数据接入层。"""

from pathlib import Path


def bundled_sample_path() -> Path:
    """包内置的真实历史行情文件路径。

    文件里是历史事实,不是模拟数据 —— 详见 forgemind/data/README.md。
    """
    return Path(__file__).resolve().parent.parent.parent / "data" / "sample_600519_2024.csv"


#: 包内置的真实历史行情覆盖的标的。只有它有内置行情,别的标的照样要自己拉。
BUNDLED_SAMPLE_SYMBOL = "600519"


def load_bundled_prices(start: str | None = None, end: str | None = None):
    """读包内置的真实历史行情(历史事实,不是模拟数据)。

    内置的是历史事实,不是模拟数据。区间里没有数据就返回空的表 —— 调用
    方自己决定怎么说话(命令行会给一句解释,接口会标明这不是用户的数据)。

    放在这里而不是命令行里:命令行与接口都要用同一份,两处各读一次,
    迟早有一处先漂掉。
    """
    import pandas as pd

    path = bundled_sample_path()
    df = pd.read_csv(path, parse_dates=["date"]).set_index("date").sort_index()
    if not start and not end:
        return df
    lo = pd.Timestamp(start) if start else df.index[0]
    hi = pd.Timestamp(end) if end else df.index[-1]
    return df[(df.index >= lo) & (df.index <= hi)]
