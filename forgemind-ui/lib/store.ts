/**
 * Zustand 全局状态管理
 * 对标 OpenBB Workspace / TradingAgents Dashboard
 */
import { create } from "zustand";
import { persist, createJSONStorage } from "zustand/middleware";

interface KlineData {
  time: number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

export interface Signal {
  signal_id: string;
  symbol: string;
  side: "BUY" | "SELL" | "HOLD";
  confidence: number;
  rationale: string;
  /** 信号从哪儿来的:模型分析、命令行示例… 界面上要标出来,否则
      分不出"系统给的结论"与"人手动记的一条"。 */
  source?: string;
  timestamp: string;
  /** 真落盘时间,DuckDB emitted_at,可显示"5 分钟前"之类 */
  emitted_at?: string;
}

export interface FactorMeta {
  name: string;
  feature_id?: string;
  category: string;
  /** IC 由 check_ic_decay 现算,目录里没有 —— 缺失时面板显示 "—" 而不是 0 */
  ic?: number;
  /**
   * 这次**算过**没有。
   *
   * 缺 IC 有两种完全不同的原因:后端一次只算一部分因子(限流),剩下的那些
   * 是"**没算**";算过了但这批样本上算不出来,是"**算不出**"。
   * 两者都显示成"无数据"的话,用户会以为那些因子真没有 IC。
   */
  icComputed?: boolean;
}

export interface PortfolioPosition {
  symbol: string;
  quantity: number;
  avg_price: number;
  current_price: number;
}

/** 单个 Agent 的投票 — 由 forgemind agent 落 portfolio_decision 表派生 */
export interface AgentDecision {
  agent: string;
  vote: "buy" | "sell" | "hold" | string | null;
  score: number | null;
  confidence: number | null;
  thesis: string | null;
  evidence: string | null;
  /** 论点是谁写的:rule(规则)或 model(模型写的措辞)。
   * 界面上要标出来 —— 分不出模型结论与规则结论,读的人就只能信。 */
  source?: string | null;
}

/** 最近一次 backtest_run 的真实指标 — 由 forgemind backtest 落盘 */
export interface LatestBacktest {
  run_id: string;
  ran_at: string;
  symbol: string;
  strategy: string;
  // 数据来源:real=库里真行情;synthetic=随机合成(非真实市场)。
  // 没有这一列的老记录读不到,显示成"来源不明",不猜。
  data_source?: string | null;
  total_return: number | null;
  sharpe: number | null;
  sortino: number | null;
  max_drawdown: number | null;
  win_rate: number | null;
  n_trades: number | null;
}

interface AppState {
  // 当前
  currentSymbol: string;
  setCurrentSymbol: (symbol: string) => void;

  // 数据
  klineData: KlineData[];
  setKlineData: (data: KlineData[]) => void;

  // 信号
  signals: Signal[];
  addSignal: (signal: Signal) => void;
  setSignals: (signals: Signal[]) => void;
  clearSignals: () => void;

  // 组合
  portfolio: PortfolioPosition[];
  setPortfolio: (p: PortfolioPosition[]) => void;
  // null = 还没有组合快照(不知道),与"现金真的是 0"是两回事
  cash: number | null;
  /** 总权益 —— 由**后端**按统一口径算好后给(现金加持仓市值)。
   * 界面自己再算一遍就会与决策用的那个数不是一个数:持仓有浮盈浮亏时
   * 两边差整段浮盈浮亏,而用户看到的与 AI 算的必须是同一个。
   * null = 还没有组合快照。 */
  totalEquity: number | null;
  /** 权益口径:market = 按现价,cost = 按成本(库里没有该标的的行情时)。 */
  equityBasis: string | null;
  setCash: (c: number | null) => void;
  setTotalEquity: (v: number | null) => void;
  setEquityBasis: (v: string | null) => void;

  // 6 Agent 决策明细 — 来自 query_portfolio.decisions
  agentDecisions: AgentDecision[];
  setAgentDecisions: (d: AgentDecision[]) => void;

  // 持仓现价缓存 — KLineChart 拉成功后写入,portfolio-panel 用它算未实现 PnL
  currentPrices: Record<string, number>;
  setCurrentPrice: (symbol: string, price: number) => void;

  // 最近一次**单标的回测**的真实指标 — 来自 query_portfolio.latest_backtest。
  // 这不是组合的风险指标:系统不做组合级回测,名实要相符。
  latestBacktest: LatestBacktest | null;
  setLatestBacktest: (m: LatestBacktest | null) => void;

  // 待人工审批的决策 —— 决策准备跑完停在审批前,拍板后才有 pm_decision。
  // thread_id 是拍板的凭据:没有它就批准不了,PM 节点也不会跑。
  pendingAgentDecision: {
    threadId: string;
    symbol: string;
    bullThesis: string;
    bearThesis: string;
  } | null;
  setPendingAgentDecision: (d: {
    threadId: string;
    symbol: string;
    bullThesis: string;
    bearThesis: string;
  } | null) => void;

  // UI
  commandPaletteOpen: boolean;
  setCommandPaletteOpen: (open: boolean) => void;
  activeLayout: "default" | "research" | "trading";
  setActiveLayout: (layout: "default" | "research" | "trading") => void;

  // 因子目录 —— 由 MCP resource forgemind://features 派生,不是本地常量
  factors: FactorMeta[];
  setFactors: (factors: FactorMeta[]) => void;
  factorsLoaded: boolean;

  // 因子 IC 的计算状态
  //
  // IC 是现算的(169 个因子要跑 5-10 秒),算完才写进 factors。
  // 算之前 factors 里的 ic 全是 undefined —— 那不是"这些因子没有 IC",
  // 是"还没算出来"。没有这个状态,整个因子库会在计算期间显示成一片
  // "无数据",用户会以为真没有。
  factorIcState: "idle" | "loading" | "ready" | "failed";
  setFactorIcState: (state: "idle" | "loading" | "ready" | "failed") => void;

  // 本次 IC 计算的覆盖度 —— 后端一次只算一部分因子(限流),
  // 没算到的那部分要说清是"没算",不是"没有"。
  factorIcCoverage: { total: number; computed: number } | null;
  setFactorIcCoverage: (c: { total: number; computed: number } | null) => void;

  // 策略清单 —— 由 forgemind://strategies 派生
  //
  // cli_runnable 与 unusable_reason 来自后端:命令行喂不了某些策略
  // (多标的、需要模型、需要行情表里没有的列),面板要能说清为什么,
  // 而不是只列个名字让用户挑一个跑不了的。
  strategies: {
    name: string;
    kind: string;
    cli_runnable?: boolean;
    unusable_reason?: string;
  }[];
  setStrategies: (
    strategies: {
      name: string;
      kind: string;
      cli_runnable?: boolean;
      unusable_reason?: string;
    }[],
  ) => void;

  // 已 ETL 过的标的清单 —— 由 forgemind://symbols 派生(DuckDB kline_daily 真 distinct)
  symbols: string[];
  setSymbols: (symbols: string[]) => void;
  strategiesLoaded: boolean;

  // 后端连接状态
  backendState: "unsupported" | "starting" | "ready" | "failed";
  setBackendState: (s: AppState["backendState"]) => void;

  // 取数失败的原因。空界面有两种:"确实没有数据"与"取不到数据"——
  // 不区分开,用户会以为自己没数据,其实是后端连不上或者工具报错了。
  // 这里记下原因,让界面能如实说出来,而不是一律显示"暂无数据"。
  dataError: string | null;
  setDataError: (message: string | null) => void;

  // Pipeline 状态
  pipelineRunning: boolean;
  setPipelineRunning: (running: boolean) => void;
  pipelineResult: any;
  setPipelineResult: (result: any) => void;
}

export const useAppStore = create<AppState>()(
  persist(
    (set) => ({
      currentSymbol: "600519.SH",
      setCurrentSymbol: (symbol) => set({ currentSymbol: symbol }),

      klineData: [],
      setKlineData: (data) => set({ klineData: data }),

      signals: [],
      addSignal: (signal) => set((state) => ({ signals: [signal, ...state.signals].slice(0, 100) })),
      setSignals: (signals) => set({ signals }),
      clearSignals: () => set({ signals: [] }),

      portfolio: [],
      setPortfolio: (portfolio) => set({ portfolio }),
      cash: null,
      setCash: (cash) => set({ cash }),
      totalEquity: null,
      setTotalEquity: (v) => set({ totalEquity: v }),
      equityBasis: null,
      setEquityBasis: (v) => set({ equityBasis: v }),

      agentDecisions: [],
      setAgentDecisions: (agentDecisions) => set({ agentDecisions }),

      currentPrices: {},
      setCurrentPrice: (symbol, price) =>
        set((state) => ({ currentPrices: { ...state.currentPrices, [symbol]: price } })),

      latestBacktest: null,
      setLatestBacktest: (latestBacktest) => set({ latestBacktest }),

      pendingAgentDecision: null,
      setPendingAgentDecision: (pendingAgentDecision) => set({ pendingAgentDecision }),

      commandPaletteOpen: false,
      setCommandPaletteOpen: (open) => set({ commandPaletteOpen: open }),
      activeLayout: "default",
      setActiveLayout: (activeLayout) => set({ activeLayout }),

      factors: [],
      setFactors: (factors) => set({ factors, factorsLoaded: true }),
      factorsLoaded: false,

      factorIcState: "idle",
      setFactorIcState: (factorIcState) => set({ factorIcState }),
      factorIcCoverage: null,
      setFactorIcCoverage: (factorIcCoverage) => set({ factorIcCoverage }),

      strategies: [],
      setStrategies: (strategies) => set({ strategies, strategiesLoaded: true }),
      strategiesLoaded: false,

      symbols: [],
      setSymbols: (symbols) => set({ symbols }),

      backendState: "unsupported",
      setBackendState: (backendState) => set({ backendState }),
      dataError: null,
      setDataError: (dataError) => set({ dataError }),

      pipelineRunning: false,
      setPipelineRunning: (pipelineRunning) => set({ pipelineRunning }),
      pipelineResult: null,
      setPipelineResult: (pipelineResult) => set({ pipelineResult }),
    }),
    {
      name: "forgemind-store",
      storage: createJSONStorage(() => (typeof window !== "undefined" ? localStorage : (undefined as any))),
    }
  )
);