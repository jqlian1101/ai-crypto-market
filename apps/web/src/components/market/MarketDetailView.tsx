/**
 * 单资产详情页（PRD 第 35.6 / 35.8 节）。
 *
 * 数据来源：`GET /api/v1/market/detail`（一次请求，各区块独立可缺失）。
 * 缺失区块显示「数据缺失」，不显示 0 或上一次的值（35.5）。
 */

"use client";

import { useState } from "react";

import { usePollingQuery } from "@/api/queries";
import { AppShell } from "@/components/common/AppShell";
import { DataTable, type DataTableColumn } from "@/components/common/DataTable";
import { QualityBanner } from "@/components/common/QualityBanner";
import { ResourcePage } from "@/components/common/ResourcePage";

import { CandlestickChart, type CandlePoint } from "./CandlestickChart";
import { SymbolHeader } from "./SymbolHeader";

type Timeframe = "1m" | "5m" | "15m" | "1h" | "4h";
const TIMEFRAMES: Timeframe[] = ["1m", "5m", "15m", "1h", "4h"];

interface CandlePayload {
  open_time: string;
  close_time: string;
  open: string;
  high: string;
  low: string;
  close: string;
  volume: string;
  quote_volume: string;
  trades_count: number;
  source: string;
}

interface TimeframeOverview {
  timeframe: Timeframe;
  latest: CandlePayload | null;
  candle_count: number;
}

interface CandleSeriesData {
  symbol: string;
  market_type: string;
  timeframe: Timeframe;
  candles: CandlePayload[];
}

interface OrderbookSummary {
  captured_at: string;
  best_bid: string;
  best_ask: string;
  spread_bps: string;
  bid_qty_sum: string;
  ask_qty_sum: string;
}

interface DerivativesSummary {
  open_interest: string | null;
  open_interest_ts: string | null;
  funding_rate: string | null;
  funding_time: string | null;
  mark_price: string | null;
}

export interface MarketDetail {
  symbol: string;
  market_type: "SPOT" | "USDM_FUTURES";
  as_of: string;
  timeframes: TimeframeOverview[];
  candles: CandleSeriesData | null;
  orderbook: OrderbookSummary | null;
  derivatives: DerivativesSummary | null;
}

/** 后端价格为十进制字符串；展示与图表用 number。 */
function toCandlePoint(c: CandlePayload): CandlePoint {
  return {
    time: Math.floor(new Date(c.open_time).getTime() / 1000),
    open: Number(c.open),
    high: Number(c.high),
    low: Number(c.low),
    close: Number(c.close),
    volume: Number(c.volume),
  };
}

/** 稳定引用，避免图表 effect 因每次渲染新建空数组而反复触发。 */
const EMPTY_POINTS: CandlePoint[] = [];

const TF_COLUMNS: Array<DataTableColumn<TimeframeOverview>> = [
  { key: "timeframe", header: "周期", sticky: true, render: (row) => row.timeframe },
  {
    key: "close",
    header: "最新收盘",
    align: "right",
    render: (row) => (row.latest ? row.latest.close : "数据缺失"),
  },
  {
    key: "close_time",
    header: "收盘时间(UTC)",
    render: (row) => (row.latest ? row.latest.close_time : "—"),
  },
  { key: "candle_count", header: "已收盘根数", align: "right" },
];

export interface MarketDetailViewProps {
  symbol: string;
}

export function MarketDetailView({ symbol }: MarketDetailViewProps) {
  const [timeframe, setTimeframe] = useState<Timeframe>("1h");
  const [marketType, setMarketType] = useState<"SPOT" | "USDM_FUTURES">("SPOT");

  const query = usePollingQuery<MarketDetail>({
    queryKey: ["market-detail", symbol, timeframe, marketType],
    path: `/api/v1/market/detail?symbol=${encodeURIComponent(symbol)}&timeframe=${timeframe}&market_type=${marketType}`,
    intervalMs: 30_000,
  });

  return (
    <AppShell>
      <div className="space-y-6">
        <ResourcePage
          query={query}
          emptyReason="该标的暂无行情数据"
          emptyNextStep="行情采集完成后，此页会显示多周期 K 线与盘口。"
          isEmpty={(d) => d.timeframes.every((t) => t.candle_count === 0)}
          className="rounded border border-slate-200 bg-white p-4"
        >
          {(detail) => {
            const latest5m = detail.timeframes.find((t) => t.timeframe === "5m")?.latest;
            const price = latest5m ? Number(latest5m.close) : null;
            const chartPoints: CandlePoint[] = detail.candles
              ? detail.candles.candles.map(toCandlePoint)
              : EMPTY_POINTS;
            const lastCandleTime = latest5m?.close_time ?? null;

            return (
              <div className="space-y-6">
                <div className="flex flex-wrap items-center justify-between gap-4">
                  <SymbolHeader
                    symbol={detail.symbol}
                    price={price}
                    marketType={detail.market_type}
                    quality="GOOD"
                    lastUpdated={lastCandleTime}
                  />
                  <div className="flex gap-2" role="group" aria-label="市场类型">
                    {(["SPOT", "USDM_FUTURES"] as const).map((mt) => (
                      <button
                        key={mt}
                        type="button"
                        aria-pressed={marketType === mt}
                        onClick={() => setMarketType(mt)}
                        className={`rounded px-3 py-1 text-sm ${
                          marketType === mt
                            ? "bg-slate-800 text-white"
                            : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                        }`}
                      >
                        {mt}
                      </button>
                    ))}
                  </div>
                </div>

                <section className="rounded border border-slate-200 bg-white p-4">
                  <div role="tablist" aria-label="周期切换" className="mb-3 flex gap-1">
                    {TIMEFRAMES.map((tf) => (
                      <button
                        key={tf}
                        role="tab"
                        type="button"
                        aria-selected={timeframe === tf}
                        onClick={() => setTimeframe(tf)}
                        className={`rounded px-3 py-1 text-sm ${
                          timeframe === tf
                            ? "bg-slate-800 text-white"
                            : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                        }`}
                      >
                        {tf}
                      </button>
                    ))}
                  </div>

                  {chartPoints.length === 0 ? (
                    <QualityBanner quality="MISSING" />
                  ) : (
                    <CandlestickChart
                      symbol={detail.symbol}
                      timeframe={timeframe}
                      series={chartPoints}
                      asOf={detail.as_of}
                    />
                  )}
                </section>

                <section className="rounded border border-slate-200 bg-white p-4">
                  <h2 className="mb-3 text-sm font-semibold">多周期概览</h2>
                  <DataTable<TimeframeOverview>
                    columns={TF_COLUMNS}
                    rows={detail.timeframes}
                    getRowKey={(row) => row.timeframe}
                    caption="多周期最新收盘"
                  />
                </section>

                <div className="grid gap-4 md:grid-cols-2">
                  <section className="rounded border border-slate-200 bg-white p-4">
                    <h2 className="mb-3 text-sm font-semibold">盘口（Top 20）</h2>
                    {detail.orderbook ? (
                      <dl className="space-y-1 text-sm">
                        <Row label="最优买价" value={detail.orderbook.best_bid} />
                        <Row label="最优卖价" value={detail.orderbook.best_ask} />
                        <Row label="价差（bps）" value={detail.orderbook.spread_bps} />
                        <Row label="买盘总量" value={detail.orderbook.bid_qty_sum} />
                        <Row label="卖盘总量" value={detail.orderbook.ask_qty_sum} />
                        <Row
                          label="快照时间"
                          value={new Date(detail.orderbook.captured_at).toLocaleString("zh-CN")}
                        />
                      </dl>
                    ) : (
                      <QualityBanner quality="MISSING" />
                    )}
                  </section>

                  <section className="rounded border border-slate-200 bg-white p-4">
                    <h2 className="mb-3 text-sm font-semibold">衍生品</h2>
                    {marketType !== "USDM_FUTURES" ? (
                      <p className="text-sm text-slate-500">现货无衍生品数据。</p>
                    ) : detail.derivatives ? (
                      <dl className="space-y-1 text-sm">
                        <Row label="持仓量" value={detail.derivatives.open_interest} />
                        <Row label="资金费率" value={detail.derivatives.funding_rate} />
                        <Row label="标记价格" value={detail.derivatives.mark_price} />
                      </dl>
                    ) : (
                      <QualityBanner quality="MISSING" />
                    )}
                  </section>
                </div>
              </div>
            );
          }}
        </ResourcePage>
      </div>
    </AppShell>
  );
}

function Row({ label, value }: { label: string; value: string | null }) {
  return (
    <div className="flex justify-between border-t border-slate-100 py-1">
      <dt className="text-slate-500">{label}</dt>
      <dd className="font-mono">{value ?? "数据缺失"}</dd>
    </div>
  );
}
