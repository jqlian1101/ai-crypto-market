/**
 * 准确率排行图表组件。
 */

"use client";

import { useAccuracyRanking } from "./useEvaluation";
import { DataTable } from "@/components/common/DataTable";
import { ResourcePage } from "@/components/common/ResourcePage";
import { AppShell } from "@/components/common/AppShell";
import Link from "next/link";
import type { DataTableColumn } from "@/components/common/DataTable";
import type { AccuracyRankingItem } from "./useEvaluation";

export function AccuracyChartView() {
  const query = useAccuracyRanking({
    limit: 50,
    windowDays: 7,
  });

  const columns: Array<DataTableColumn<AccuracyRankingItem>> = [
    {
      key: "agent_name",
      header: "Agent 名称",
      sticky: true,
      render: (row) => (
        <Link
          href={`/agents/${row.agent_id}`}
          className="font-medium text-blue-600 hover:underline"
        >
          {row.agent_name}
        </Link>
      ),
    },
    {
      key: "accuracy",
      header: "准确率",
      align: "right",
      render: (row) => (
        <div className="flex items-center gap-2">
          <span className="font-semibold">{(row.accuracy * 100).toFixed(1)}%</span>
          <div className="h-2 w-20 overflow-hidden rounded-full bg-slate-200">
            <div
              className={`h-full transition-all ${
                row.accuracy >= 0.7
                  ? "bg-green-500"
                  : row.accuracy >= 0.5
                    ? "bg-yellow-500"
                    : "bg-red-500"
              }`}
              style={{ width: `${Math.min(100, row.accuracy * 100)}%` }}
            />
          </div>
        </div>
      ),
    },
    {
      key: "total_predictions",
      header: "总预测数",
      align: "right",
      render: (row) => row.total_predictions.toLocaleString(),
    },
    {
      key: "correct_predictions",
      header: "正确预测数",
      align: "right",
      render: (row) => <span className="font-mono text-green-600">+{row.correct_predictions}</span>,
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
                getRowKey={(row) => row.agent_id}
                caption="Agent 准确率排行"
              />
            )}
          </ResourcePage>
        </section>
      </div>
    </AppShell>
  );
}
