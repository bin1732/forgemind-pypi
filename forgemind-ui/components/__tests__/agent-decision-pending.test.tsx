/**
 * 停在人工审批前的那份决策,面板上要单独标出来。
 *
 * 它还没落库 —— 与库里已落库的那一份不是一回事。面板只显示已落库的
 * 决策时,读的人分不出"这份还没批"与"这份已经落库",拍板之后界面上也
 * 看不出变化。
 */
import React from "react";
import { render, screen } from "@testing-library/react";
import { AgentDecisionPanel } from "../agent-decision-panel";
import { useAppStore } from "@/lib/store";

const DECISION = {
  agent: "PM",
  vote: "hold",
  score: 0.4,
  confidence: 0.5,
  thesis: "无技术面数据,无法给出论据",
  evidence: "无技术面数据",
  source: "rule",
};

describe("AgentDecisionPanel 待审批的决策", () => {
  beforeEach(() => {
    useAppStore.setState({
      agentDecisions: [DECISION],
      dataError: null,
      currentSymbol: "600519.SH",
      pendingAgentDecision: null,
    });
  });

  it("没有待审批的决策时,不出现那个提示", () => {
    render(<AgentDecisionPanel />);
    expect(screen.queryByText(/停在人工审批前/)).toBeNull();
  });

  it("有待审批的决策时:标出来它还没落库", () => {
    useAppStore.setState({
      pendingAgentDecision: {
        threadId: "thread-1",
        symbol: "600519.SH",
        bullThesis: "看多论点",
        bearThesis: "看空论点",
      },
    });
    render(<AgentDecisionPanel />);
    const text = document.body.textContent ?? "";
    expect(text).toContain("停在人工审批前");
    expect(text).toContain("还没落库");
  });
});
