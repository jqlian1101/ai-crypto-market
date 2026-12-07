/**
 * 准确率排行图表组件。
 */

"use client";

import Link from "next/link";

import { formatInt, formatPercent } from "@/lib/format";

import { AppShell } from "@/components/common/AppShell";
import { DataTable, type DataTableColumn } from "@/components/common/DataTable";
import { ResourcePage } from "@/components/common/ResourcePage";

import { useAccuracyRanking, type AccuracyRankingItem } from "./useEvaluation";

export function AccuracyChartView() {
  const query = useAccuracyRanking({
    limit: 50,
    windowDays: 7,
  });

  const columns: Array<DataTableColumn<AccuracyRankingItem>> = [
    { key: "rank", header: "#", align: "right" },
    {
      key: "agent_id",
      header: "Agent",
      sticky: true,
      render: (row) =>
        row.model_name ? (
          <span>
            <span className="font-medium text-slate-900">{row.model_name}</span>
            <span className="ml-1 font-mono text-xs text-slate-500">{row.agent_id}</span>
          </span>
        ) : (
          <span className="font-mono text-slate-900">{row.agent_id}</span>
        ),
    },
    {
      key: "accuracy_pct",
      header: "准确率",
      align: "right",
      render: (row) => (
        <div className="flex items-center justify-end gap-2">
          <span className="font-semibold">{formatPercent(row.accuracy_pct, 1)}</span>
          {row.accuracy_pct !== null ? (
            <div className="h-2 w-20 overflow-hidden rounded-full bg-slate-200">
              <div
                className={`h-full transition-all ${
                  row.accuracy_pct >= 70
                    ? "bg-green-500"
                    : row.accuracy_pct >= 50
                      ? "bg-yellow-500"
                      : "bg-red-500"
                }`}
                style={{ width: `${Math.min(100, Math.max(0, row.accuracy_pct))}%` }}
              />
            </div>
          ) : null}
        </div>
      ),
    },
    {
      key: "sample_size",
      header: "样本数",
      align: "right",
      render: (row) => formatInt(row.sample_size),
    },
    {
      key: "can_rank",
      header: "可排名",
      align: "right",
      render: (row) => (row.can_rank ? "是" : <span className="text-slate-400">样本不足</span>),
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
          <h1 className="text-xl font-semibold tracking-tight">准确率排行</h1>
          <p className="mt-1 text-sm text-slate-500">
            按 Agent 分组的预测准确率排行（最近 7 天）。
          </p>
        </section>

        {/* 表格 */}
        <section className="rounded border border-slate-200 bg-white p-4">
          <ResourcePage
            query={query}
            emptyReason="暂无排行数据"
            className="rounded border border-slate-200 bg-white p-4"
          >
            {() => (
              <DataTable<AccuracyRankingItem>
                columns={columns}
                rows={query.data ?? []}
                // 同一 Agent 可能出现在多行（Agent × 模型分组），用 rank 保证唯一
                getRowKey={(row) => `${row.rank}-${row.agent_id}`}
                caption="Agent 准确率排行"
              />
            )}
          </ResourcePage>
        </section>
      </div>
    </AppShell>
  );
}
