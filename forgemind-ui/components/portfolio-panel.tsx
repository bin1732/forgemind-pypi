/**
 * PortfolioPanel — 实时组合面板
 * 显示持仓 / 现金 / PnL / 净值曲线 / 风险指标
 *
 * "最近一次回测"的指标(Sharpe / Sortino / Max DD / 胜率)从
 * useAppStore().latestBacktest 拿 —— 那是**单标的回测**的结果,不是这个
 * 组合的风险指标(系统不做组合级回测)。没有真实回测数据时显示 "—",
 * 不填假数字。
 * 组合 PnL / 风险指标从 query_portfolio 真拉
 */
"use client";
import { useAppStore } from "@/lib/store";
import { cn, formatCurrency, formatPercent } from "@/lib/utils";

/** 真值为数字时 format 2 位小数;null / undefined 时显示 "—"(空态) */
function formatRisk(v: number | null | undefined): string {
  return v == null ? "—" : v.toFixed(2);
}

/** 真值为数字时 format 成百分号;null / undefined 时显示 "—" */
function formatPct(v: number | null | undefined): string {
  return v == null ? "—" : `${(v * 100).toFixed(1)}%`;
}

export function PortfolioPanel() {
  const portfolio = useAppStore((s) => s.portfolio);
  const dataError = useAppStore((s) => s.dataError);
  const cash = useAppStore((s) => s.cash);
  const latestBacktest = useAppStore((s) => s.latestBacktest);
  const currentPrices = useAppStore((s) => s.currentPrices);

  // 当前价优先取 KLineChart 写进来的 last close;没拉到时回落 avg_price
  // —— 但**用回落价算出来的浮盈不算数**:那种情况下要显示"未计算",
  // 不能显示 ¥0(¥0 看着像"没赚没亏",实际是"还不知道现价")。
  const livePrices = (p: { symbol: string; avg_price: number; quantity: number }) =>
    currentPrices[p.symbol] ?? p.avg_price;

  // 没有组合快照时(cash 为 null)整套金额都算不出来 —— 显示 "—",
  // 不显示 ¥0:"¥0" 看着像"这个组合一分钱没有",实际是"还没有快照"。
  const hasSnapshot = cash != null;
  // 总权益用**后端算好的那个**:后端与决策用的是同一套口径(现金加持仓
  // 市值),界面自己再算一遍用的就是另一套(现价 vs 成本),持仓有浮盈浮亏
  // 时两个数不是一个 —— 而用户看到的与 AI 算的必须是同一个。后端没给
  // 才回落到本地算。
  const backendEquity = useAppStore((s) => s.totalEquity);
  const backendBasis = useAppStore((s) => s.equityBasis);
  // 有持仓却拿不到现价 → 只能按成本算权益(而且要标出来是成本口径)。
  const missingPrice = portfolio.some((p) => !(p.symbol in currentPrices));
  const localEquity = hasSnapshot
    ? cash + portfolio.reduce((sum, p) => sum + p.quantity * livePrices(p), 0)
    : null;
  const localBasis = missingPrice ? "cost" : "market";
  const totalEquity = hasSnapshot ? backendEquity ?? localEquity : null;
  // 口径以**后端给的为准**(界面显示的与决策用的必须是同一个);后端没给
  // 权益时,才用本地算的,并带上本地的口径。
  const equityBasis = backendEquity != null ? backendBasis : localBasis;
  const totalCost = hasSnapshot
    ? cash + portfolio.reduce((sum, p) => sum + p.quantity * p.avg_price, 0)
    : null;
  // **浮盈算不出来的时候不写 0**。只有按现价算的权益才有浮盈;按成本口径
  // 给的权益,减掉成本永远是 0 —— 那不是"没赚没亏",是"没算"。
  const pnlKnown =
    hasSnapshot && equityBasis === "market" && totalEquity != null && totalCost != null;
  const pnl = pnlKnown ? (totalEquity as number) - (totalCost as number) : null;
  const pnlPct = pnl != null && (totalCost as number) > 0 ? pnl / (totalCost as number) : null;

  return (
    <div className="space-y-3 p-3">
      <div>
        <h3 className="text-sm font-semibold mb-2">组合概览</h3>
        <div className="space-y-2 rounded-lg border bg-card p-3">
          <div className="flex justify-between text-sm">
            <span className="text-muted-foreground">现金</span>
            <span className="font-mono">{formatCurrency(cash)}</span>
          </div>
          <div className="flex justify-between text-sm">
            <span className="text-muted-foreground">
              总权益
              {equityBasis === "market" ? "(按现价)" : equityBasis === "cost" ? "(按成本)" : ""}
            </span>
            <span className="font-mono font-semibold">{formatCurrency(totalEquity)}</span>
          </div>
          <div className="border-t pt-2">
            <div className="flex justify-between text-sm">
              <span className="text-muted-foreground">PnL</span>
              <span className={cn(
                "font-mono font-bold",
                pnl == null ? "" : pnl >= 0 ? "text-green-600" : "text-red-600"
              )}>
                {pnl == null ? "" : pnl >= 0 ? "+" : ""}{formatCurrency(pnl)}
              </span>
            </div>
            <div className="flex justify-between text-xs mt-1">
              <span></span>
              <span className={cn(
                "font-mono",
                pnl == null ? "" : pnl >= 0 ? "text-green-600" : "text-red-600"
              )}>
                {pnl == null ? "" : pnl >= 0 ? "+" : ""}{formatPercent(pnlPct)}
              </span>
            </div>
          </div>
        </div>
      </div>

      <div>
        <h3 className="text-sm font-semibold mb-2">持仓 ({portfolio.length})</h3>
        <div className="space-y-2">
          {portfolio.map((p) => {
            const livePrice = livePrices(p);
            // K 线还没拉到时,现价是占位,浮盈**算不出来** —— 显示"未计算",
            // 不显示 ¥0:¥0 看着像"这个持仓没赚没亏",实际是"还不知道现价"。
            const isPlaceholder = !(p.symbol in currentPrices);
            const unrealized = isPlaceholder
              ? null
              : (livePrice - p.avg_price) * p.quantity;
            const unrealizedPct = isPlaceholder || p.avg_price <= 0
              ? null
              : (livePrice - p.avg_price) / p.avg_price;
            return (
              <div key={p.symbol} className="rounded-lg border bg-card p-2">
                <div className="flex justify-between text-sm font-medium">
                  <span>{p.symbol}</span>
                  <span className="font-mono">{p.quantity} 股</span>
                </div>
                <div className="mt-1 flex justify-between text-xs text-muted-foreground">
                  <span>均价 {formatCurrency(p.avg_price)}</span>
                  <span>
                    现价 {isPlaceholder
                      ? <span className="italic">—(等 K 线)</span>
                      : formatCurrency(livePrice)}
                  </span>
                </div>
                <div className={cn(
                  "mt-1 flex justify-between text-xs font-semibold",
                  unrealized == null ? "" : unrealized >= 0 ? "text-green-600" : "text-red-600"
                )}>
                  <span>
                    {unrealized == null
                      ? <span className="italic">未计算</span>
                      : <>{unrealized >= 0 ? "+" : ""}{formatCurrency(unrealized)}</>}
                  </span>
                  <span>{unrealizedPct == null ? "" : formatPercent(unrealizedPct)}</span>
                </div>
              </div>
            );
          })}
        </div>
      </div>

      <div>
        <h3 className="text-sm font-semibold mb-2">最近一次回测</h3>
        <div className="rounded-lg border bg-card p-3 space-y-1 text-xs">
          <div className="pb-1 text-[10px] text-muted-foreground">
            下面是最近一次单标的回测的指标,不是当前组合的风险 ——
            系统不做组合级回测,组合自己的风险指标现在还没有。
          </div>
          {/* 合成行情跑出来的指标不是回测结论,写出来 */}
          {latestBacktest?.data_source === "synthetic" && (
            <div className="pb-1 text-[10px] text-destructive">
              这组指标跑在随机合成的行情上(非真实市场),不是真实回测结果。
            </div>
          )}
          <div className="flex justify-between">
            <span className="text-muted-foreground">Sharpe</span>
            <span className="font-mono">{formatRisk(latestBacktest?.sharpe)}</span>
          </div>
          <div className="flex justify-between">
            <span className="text-muted-foreground">Sortino</span>
            <span className="font-mono">{formatRisk(latestBacktest?.sortino)}</span>
          </div>
          <div className="flex justify-between">
            <span className="text-muted-foreground">Max DD</span>
            <span
              className={cn(
                "font-mono",
                latestBacktest?.max_drawdown != null && latestBacktest.max_drawdown < 0
                  ? "text-red-600"
                  : ""
              )}
            >
              {formatPct(latestBacktest?.max_drawdown)}
            </span>
          </div>
          <div className="flex justify-between">
            <span className="text-muted-foreground">胜率</span>
            <span className="font-mono">{formatPct(latestBacktest?.win_rate)}</span>
          </div>
          {latestBacktest?.strategy && (
            <div className="border-t pt-1 mt-1 text-[10px] text-muted-foreground">
              来自最近一次 forgemind backtest · {latestBacktest.strategy}
              {latestBacktest.symbol ? ` · ${latestBacktest.symbol}` : ""}
            </div>
          )}
          {!latestBacktest && (
            <div className="border-t pt-1 mt-1 text-[10px] text-muted-foreground">
              {dataError ? (
                <span className="text-destructive">
                  取数失败:{dataError} —— 这是取不到数据,不是没有回测结果
                </span>
              ) : (
                <>
                  还没有回测记录:运行{" "}
                  <code className="font-mono">forgemind backtest --symbol &lt;code&gt;</code>{" "}
                  后此处显示那次回测的 Sharpe / Max DD
                </>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}