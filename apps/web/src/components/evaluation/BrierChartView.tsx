/**
 * Brier Score 时间序列组件。
 */

"use client";

import Link from "next/link";
import { useState } from "react";

import { formatInt, formatNumber } from "@/lib/format";

import { AppShell } from "@/components/common/AppShell";
import { DataTable, type DataTableColumn } from "@/components/common/DataTable";
import { ResourcePage } from "@/components/common/ResourcePage";

import { useBrierTimeseries, type BrierTimeseriesPoint } from "./useEvaluation";

export function BrierChartView() {
  // 这里应该从路由参数获取 agentId，但为了演示，我们使用默认值
  const [agentId] = useState("default-agent");

  const query = useBrierTimeseries({
    agentId,
    intervalHours: 1,
    lookbackDays: 7,
  });

  const points = query.data ?? [];
  const validBrierScores = points
    .map((point) => point.brier_score)
    .filter((score): score is number => typeof score === "number" && Number.isFinite(score));

  const columns: Array<DataTableColumn<BrierTimeseriesPoint>> = [
    {
      key: "timestamp",
      header: "时间",
      sticky: true,
      render: (row) => new Date(row.timestamp).toLocaleString("zh-CN"),
    },
    {
      key: "brier_score",
      header: "Brier 分数",
      align: "right",
      render: (row) => (
        <div className="flex items-center justify-end gap-3">
          <span className="font-mono font-semibold">{formatNumber(row.brier_score, 4)}</span>
          {row.brier_score !== null ? (
            <div className="h-2 w-24 overflow-hidden rounded-full bg-slate-200">
              <div
                className={`h-full transition-all ${
                  row.brier_score <= 0.3
                    ? "bg-green-500"
                    : row.brier_score <= 0.5
                      ? "bg-yellow-500"
                      : "bg-red-500"
                }`}
                style={{
                  width: `${Math.min(100, Math.max(0, (1 - row.brier_score) * 100))}%`,
                }}
              />
            </div>
          ) : null}
        </div>
      ),
    },
    {
      key: "sample_count",
      header: "样本数",
      align: "right",
      render: (row) => formatInt(row.sample_count),
    },
  ];

  return (
    <AppShell>
      <div className="space-y-6">
        {/* 返回链接 */}
        <div>
          <Link href="/evaluation" className="text-sm text-blue-600 hover:underline">
            ← 返回评估仪表板
          </Link>
        </div>

        {/* 标题 */}
        <section>
          <h1 className="text-xl font-semibold tracking-tight">Brier 分数时间序列</h1>
          <p className="mt-1 text-sm text-slate-500">
            Agent 的 Brier 分数随时间的变化趋势（最近 7 天，1 小时间隔）。
          </p>
        </section>

        {/* 信息提示 */}
        <section className="rounded border border-blue-200 bg-blue-50 p-4">
          <p className="text-sm text-blue-900">
            💡 <strong>提示：</strong>
            Brier 分数衡量概率预测的准确性，三分类口径范围为 0–2。0 表示完全准确，2 表示完全错误。
          </p>
        </section>

        {/* 表格 */}
        <section className="rounded border border-slate-200 bg-white p-4">
          <ResourcePage
            query={query}
            emptyReason="暂无时间序列数据"
            className="rounded border border-slate-200 bg-white p-4"
          >
            {() => (
              <DataTable<BrierTimeseriesPoint>
                columns={columns}
                // 复制后再排序：不能就地修改 Query 缓存里的数组
                rows={[...points].sort(
                  (a, b) => new Date(a.timestamp).getTime() - new Date(b.timestamp).getTime(),
                )}
                getRowKey={(row) => `${row.agent_id}-${row.timestamp}`}
                caption="Brier 分数时间序列"
              />
            )}
          </ResourcePage>
        </section>

        {/* 统计信息：只统计有效点，缺失值不得计入均值（PRD 35.5） */}
        {validBrierScores.length > 0 && (
          <section className="grid gap-4 sm:grid-cols-3">
            <div className="rounded border border-slate-200 bg-white p-4">
              <p className="text-sm text-slate-600">平均 Brier 分数</p>
              <p className="mt-1 font-mono text-lg font-semibold text-slate-900">
                {formatNumber(
                  validBrierScores.reduce((sum, v) => sum + v, 0) / validBrierScores.length,
                  4,
                )}
              </p>
            </div>
            <div className="rounded border border-slate-200 bg-white p-4">
              <p className="text-sm text-slate-600">最低 Brier 分数</p>
              <p className="mt-1 font-mono text-lg font-semibold text-green-600">
                {formatNumber(Math.min(...validBrierScores), 4)}
              </p>
            </div>
            <div className="rounded border border-slate-200 bg-white p-4">
              <p className="text-sm text-slate-600">最高 Brier 分数</p>
              <p className="mt-1 font-mono text-lg font-semibold text-red-600">
                {formatNumber(Math.max(...validBrierScores), 4)}
              </p>
            </div>
          </section>
        )}
      </div>
    </AppShell>
  );
}
