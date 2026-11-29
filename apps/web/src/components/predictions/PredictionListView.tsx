/**
 * 预测列表页面组件。
 *
 * 显示所有预测及其状态，支持按资产和市场类型筛选。
 */

"use client";

import { useState, useMemo } from "react";
import Link from "next/link";
import { usePredictions } from "./usePredictions";
import { DataTable } from "@/components/common/DataTable";
import { ResourcePage } from "@/components/common/ResourcePage";
import { AppShell } from "@/components/common/AppShell";
import type { DataTableColumn } from "@/components/common/DataTable";
import type { Prediction } from "./usePredictions";

export function PredictionListView() {
  const [symbol, setSymbol] = useState<string>("");
  const [marketType, setMarketType] = useState<string>("");
  const [page, setPage] = useState(0);

  const limit = 50;
  const offset = page * limit;

  const query = usePredictions({
    symbol: symbol || undefined,
    marketType: marketType || undefined,
    limit,
    offset,
  });

  // 表格列定义
  const columns = useMemo<Array<DataTableColumn<Prediction>>>(
    () => [
      {
        key: "symbol",
        header: "资产",
        sticky: true,
        render: (row) => (
          <Link
            href={`/predictions/${row.prediction_id}`}
            className="font-mono text-blue-600 hover:underline"
          >
            {row.symbol}
          </Link>
        ),
      },
      {
        key: "direction",
        header: "方向",
        render: (row) => (
          <span
            className={`inline-block rounded px-2 py-1 text-xs font-semibold ${
              row.direction === "LONG"
                ? "bg-green-100 text-green-800"
                : row.direction === "SHORT"
                  ? "bg-red-100 text-red-800"
                  : "bg-slate-100 text-slate-800"
            }`}
          >
            {row.direction}
          </span>
        ),
      },
      {
        key: "confidence",
        header: "置信度",
        align: "right",
        render: (row) => (row.confidence !== null ? `${(row.confidence * 100).toFixed(1)}%` : "—"),
      },
      {
        key: "market_type",
        header: "市场类型",
        render: (row) => <span className="text-slate-600">{row.market_type}</span>,
      },
      {
        key: "published_at",
        header: "发布时间",
        render: (row) => new Date(row.published_at).toLocaleString("zh-CN"),
      },
      {
        key: "expiry_at",
        header: "到期时间",
        render: (row) => new Date(row.expiry_at).toLocaleString("zh-CN"),
      },
      {
        key: "is_expired",
        header: "状态",
        render: (row) => (
          <span
            className={`inline-block rounded px-2 py-1 text-xs font-semibold ${
              row.is_expired ? "bg-blue-100 text-blue-800" : "bg-yellow-100 text-yellow-800"
            }`}
          >
            {row.is_expired ? "已到期" : "进行中"}
          </span>
        ),
      },
      {
        key: "evaluation_status",
        header: "评估状态",
        render: (row) => <span className="text-sm text-slate-600">{row.evaluation_status}</span>,
      },
    ],
    [],
  );

  // 计算总页数
  const totalPages = query.data ? Math.ceil(query.data.total / limit) : 1;

  return (
    <AppShell>
      <div className="space-y-6">
        {/* 标题 */}
        <section>
          <h1 className="text-xl font-semibold tracking-tight">预测追踪</h1>
          <p className="mt-1 text-sm text-slate-500">历史预测及其到期后的评估结果。</p>
        </section>

        {/* 过滤器 */}
        <section className="rounded border border-slate-200 bg-white p-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="symbol" className="block text-sm font-medium text-slate-700">
                资产符号
              </label>
              <input
                id="symbol"
                type="text"
                placeholder="e.g., BTC/USDT"
                value={symbol}
                onChange={(e) => {
                  setSymbol(e.target.value);
                  setPage(0);
                }}
                className="mt-1 block w-full rounded border border-slate-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none focus:ring-blue-500"
              />
            </div>
            <div>
              <label htmlFor="market-type" className="block text-sm font-medium text-slate-700">
                市场类型
              </label>
              <select
                id="market-type"
                value={marketType}
                onChange={(e) => {
                  setMarketType(e.target.value);
                  setPage(0);
                }}
                className="mt-1 block w-full rounded border border-slate-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none focus:ring-blue-500"
              >
                <option value="">全部</option>
                <option value="SPOT">现货</option>
                <option value="FUTURES">期货</option>
                <option value="PERPETUAL">永续合约</option>
              </select>
            </div>
          </div>
        </section>

        {/* 数据表格 */}
        <section className="rounded border border-slate-200 bg-white p-4">
          <ResourcePage
            query={query}
            emptyReason="暂无预测数据"
            emptyNextStep="无已到期预测 —— 预测将在窗口结束后自动评估。"
            className="rounded border border-slate-200 bg-white p-4"
          >
            {() => (
              <div className="space-y-4">
                <DataTable<Prediction>
                  columns={columns}
                  rows={query.data?.items ?? []}
                  getRowKey={(row) => row.prediction_id}
                  caption="预测列表"
                  className="w-full"
                />

                {/* 分页控件 */}
                <div className="flex items-center justify-between border-t border-slate-200 pt-4">
                  <div className="text-sm text-slate-600">
                    第 {page + 1} 页，共 {totalPages} 页 | 总计 {query.data?.total ?? 0} 条
                  </div>
                  <div className="flex gap-2">
                    <button
                      disabled={page === 0 || query.isLoading}
                      onClick={() => setPage(page - 1)}
                      className="rounded border border-slate-300 px-3 py-2 text-sm font-medium hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      上一页
                    </button>
                    <button
                      disabled={page >= totalPages - 1 || query.isLoading}
                      onClick={() => setPage(page + 1)}
                      className="rounded border border-slate-300 px-3 py-2 text-sm font-medium hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      下一页
                    </button>
                  </div>
                </div>
              </div>
            )}
          </ResourcePage>
        </section>
      </div>
    </AppShell>
  );
}
