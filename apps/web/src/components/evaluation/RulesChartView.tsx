/**
 * 规则有效性排行组件。
 */

"use client";

import { useRuleEffectiveness } from "./useEvaluation";
import { DataTable } from "@/components/common/DataTable";
import { ResourcePage } from "@/components/common/ResourcePage";
import { AppShell } from "@/components/common/AppShell";
import Link from "next/link";
import type { DataTableColumn } from "@/components/common/DataTable";
import type { RuleEffectivenessItem } from "./useEvaluation";

export function RulesChartView() {
  const query = useRuleEffectiveness({
    limit: 50,
    windowDays: 7,
  });

  const columns: Array<DataTableColumn<RuleEffectivenessItem>> = [
    {
      key: "rule_name",
      header: "规则名称",
      sticky: true,
      render: (row) => <span className="font-medium text-slate-900">{row.rule_name}</span>,
    },
    {
      key: "accuracy",
      header: "有效率",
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
      key: "total_signals",
      header: "总信号数",
      align: "right",
      render: (row) => row.total_signals.toLocaleString(),
    },
    {
      key: "correct_signals",
      header: "正确信号数",
      align: "right",
      render: (row) => <span className="font-mono text-green-600">+{row.correct_signals}</span>,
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
          <h1 className="text-xl font-semibold tracking-tight">规则有效性</h1>
          <p className="mt-1 text-sm text-slate-500">异动检测规则的信号准确率排行（最近 7 天）。</p>
        </section>

        {/* 表格 */}
        <section className="rounded border border-slate-200 bg-white p-4">
          <ResourcePage
            query={query}
            emptyReason="暂无规则排行数据"
            className="rounded border border-slate-200 bg-white p-4"
          >
            {() => (
              <DataTable<RuleEffectivenessItem>
                columns={columns}
                rows={query.data ?? []}
                getRowKey={(row) => row.rule_id}
                caption="规则有效率排行"
              />
            )}
          </ResourcePage>
        </section>
      </div>
    </AppShell>
  );
}
