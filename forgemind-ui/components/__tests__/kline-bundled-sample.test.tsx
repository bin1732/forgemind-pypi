/**
 * 包内置的真实历史样本:要画出来、要标明,而且**不能当成用户自己的行情**
 * 写进 store —— 那是 2024 年的价格,拿它算组合浮盈等于用一年多以前的
 * 价格冒充现价。
 */
import React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import { KlineChart } from "../kline-chart";
import { useAppStore } from "@/lib/store";

const SAMPLE_BARS = [
  { time: 1704067200, open: 100, high: 102, low: 99, close: 101, volume: 1000 },
  { time: 1704153600, open: 101, high: 103, low: 100, close: 102, volume: 1200 },
];

const mockTool = jest.fn();
jest.mock("@/lib/tauri", () => ({
  mcpTool: (...args: unknown[]) => mockTool(...args),
}));

function toolResponse(body: Record<string, unknown>) {
  return {
    result: { content: [{ text: JSON.stringify(body) }] },
  };
}

describe("KlineChart 包内置样本", () => {
  beforeEach(() => {
    mockTool.mockReset();
    useAppStore.setState({ currentPrices: {} });
  });

  it("库里有真数据时:不显示样本提示,现价写进 store", async () => {
    mockTool.mockResolvedValue(
      toolResponse({ status: "ok", bars: SAMPLE_BARS }),
    );
    render(<KlineChart symbol="600519.SH" />);
    await waitFor(() => expect(mockTool).toHaveBeenCalled());
    expect(screen.queryByText(/包内置/)).toBeNull();
    await waitFor(() =>
      expect(useAppStore.getState().currentPrices["600519.SH"]).toBe(102),
    );
  });

  it("用的是包内置样本时:画出来并标明来源", async () => {
    mockTool.mockResolvedValue(
      toolResponse({
        status: "bundled_sample",
        data_source: "bundled_sample",
        bars: SAMPLE_BARS,
        message: "库里没有 600519 的 K 线,这里给的是包内置的真实历史样本(600519,2024 年)",
      }),
    );
    render(<KlineChart symbol="600519.SH" />);
    await waitFor(() =>
      expect(screen.getByText(/包内置的真实历史样本/)).toBeTruthy(),
    );
  });

  it("用的是包内置样本时:样本价不进 store(不能拿它算组合浮盈)", async () => {
    mockTool.mockResolvedValue(
      toolResponse({
        status: "bundled_sample",
        data_source: "bundled_sample",
        bars: SAMPLE_BARS,
        message: "包里内置的真实历史样本",
      }),
    );
    render(<KlineChart symbol="600519.SH" />);
    await waitFor(() => expect(mockTool).toHaveBeenCalled());
    await new Promise((r) => setTimeout(r, 50));
    expect(useAppStore.getState().currentPrices["600519.SH"]).toBeUndefined();
  });
});
