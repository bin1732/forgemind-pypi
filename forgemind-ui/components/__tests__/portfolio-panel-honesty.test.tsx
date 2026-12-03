/**
 * PortfolioPanel:名实要对得上
 *
 * 两处:
 *
 * 1) 那组 Sharpe / Max DD / 胜率是**最近一次单标的回测**的结果,不是这个
 *    组合的风险指标 —— 系统不做组合级回测。标题写"风险指标"时,读的人
 *    会把它当成组合的风险,而它其实是另一个标的的账。
 *
 * 2) 现价还没拿到时,浮盈是**算不出来**,不是 0。显示 ¥0 看着像"这个持仓
 *    没赚没亏",实际是"还不知道现价"。
 */
import React from "react";
import { render, screen } from "@testing-library/react";
import { PortfolioPanel } from "../portfolio-panel";
import { useAppStore } from "@/lib/store";

describe("PortfolioPanel 名实相符", () => {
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

  it("回测指标那一块说清它是什么,不是组合的风险", () => {
    useAppStore.setState({
      latestBacktest: {
        run_id: "r1",
        ran_at: "2026-11-28",
        symbol: "600519.SH",
        strategy: "ma_cross",
        total_return: 0.12,
        sharpe: 1.4,
        sortino: 1.9,
        max_drawdown: -0.08,
        win_rate: 0.55,
        n_trades: 20,
      },
    });
    render(<PortfolioPanel />);
    const text = document.body.textContent ?? "";
    expect(screen.getByText("最近一次回测")).toBeTruthy();
    expect(text).toContain("不是当前组合的风险");
    expect(screen.queryByText("风险指标")).toBeNull();
    // 指标本身照旧显示,只是不再冒充组合的风险
    expect(text).toContain("Sharpe");
    expect(text).toContain("1.40");
  });

  it("没有回测记录时说的是没有回测,不是没有风险", () => {
    render(<PortfolioPanel />);
    const text = document.body.textContent ?? "";
    expect(text).toContain("还没有回测记录");
    expect(text).not.toContain("暂无真实回测");
  });

  it("现价没拿到时浮盈写未计算,不写 ¥0", () => {
    useAppStore.setState({
      portfolio: [{ symbol: "600519.SH", quantity: 100, avg_price: 1500, current_price: 1500 }],
      cash: 100000,
    });
    render(<PortfolioPanel />);
    const text = document.body.textContent ?? "";
    expect(text).toContain("未计算");
    expect(text).not.toContain("¥0");
  });

  it("现价拿到了浮盈照旧算出来", () => {
    useAppStore.setState({
      portfolio: [{ symbol: "600519.SH", quantity: 100, avg_price: 1500, current_price: 1500 }],
      cash: 100000,
      currentPrices: { "600519.SH": 1600 },
    });
    render(<PortfolioPanel />);
    const text = document.body.textContent ?? "";
    expect(text).not.toContain("未计算");
    expect(text).toContain("+¥10,000");
  });
});
