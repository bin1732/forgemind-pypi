/**
 * 面板上那组回测指标,得说清它跑在什么数据上。
 *
 * 合成行情(库里没那个标的时命令行降级用的随机游走)跑出来的 Sharpe 与
 * 真回测的数字没有区别 —— 界面上不标出来,读的人就把随机游走当成了
 * 回测结论。
 */
import React from "react";
import { render, screen } from "@testing-library/react";
import { PortfolioPanel } from "../portfolio-panel";
import { useAppStore } from "@/lib/store";

const BACKTEST = {
  run_id: "bt_1",
  ran_at: "2026-12-04",
  symbol: "DEMO",
  strategy: "ma_cross",
  total_return: 0.2,
  sharpe: 0.7,
  sortino: 0.9,
  max_drawdown: -0.22,
  win_rate: 1,
  n_trades: 11,
};

describe("PortfolioPanel 回测指标的数据来源", () => {
  beforeEach(() => {
    useAppStore.setState({
      portfolio: [],
      cash: null,
      totalEquity: null,
      equityBasis: null,
      latestBacktest: null,
      dataError: null,
      currentPrices: {},
    });
  });

  it("合成行情跑出来的那次,要标出来不是真实回测", () => {
    useAppStore.setState({ latestBacktest: { ...BACKTEST, data_source: "synthetic" } });
    render(<PortfolioPanel />);
    const text = document.body.textContent ?? "";
    expect(text).toContain("随机合成的行情");
    expect(text).toContain("不是真实回测结果");
  });

  it("真行情跑出来的那次,不加这个提示", () => {
    useAppStore.setState({ latestBacktest: { ...BACKTEST, data_source: "real" } });
    render(<PortfolioPanel />);
    const text = document.body.textContent ?? "";
    expect(text).not.toContain("随机合成的行情");
  });

  it("来源不明(老库补出来的那几行)也不当成真回测", () => {
    useAppStore.setState({ latestBacktest: { ...BACKTEST, data_source: null } });
    render(<PortfolioPanel />);
    const text = document.body.textContent ?? "";
    expect(text).not.toContain("随机合成的行情");
  });
});
