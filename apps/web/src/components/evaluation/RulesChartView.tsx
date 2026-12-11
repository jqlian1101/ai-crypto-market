/**
 * 规则有效性排行组件。
 */

"use client";

import Link from "next/link";

import { formatInt, formatPercent } from "@/lib/format";

import { AppShell } from "@/components/common/AppShell";
import { DataTable, type DataTableColumn } from "@/components/common/DataTable";
import { ResourcePage } from "@/components/common/ResourcePage";

import { useRuleEffectiveness, type RuleEffectivenessItem } from "./useEvaluation";

export function RulesChartView() {
  const query = useRuleEffectiveness({
    limit: 50,
    windowDays: 7,
  });

  const columns: Array<DataTableColumn<RuleEffectivenessItem>> = [
    { key: "rank", header: "#", align: "right" },
    {
      key: "rule_id",
      header: "规则",
      sticky: true,
      // 后端只下发 rule_id，暂不提供规则名
      render: (row) => (
        <span className="font-mono text-sm font-medium text-slate-900">{row.rule_id}</span>
      ),
    },
    {
      key: "horizon",
      header: "窗口",
      // 每个 horizon 独立成行：1h 与 4h 的准确率不可比，必须显示窗口
      render: (row) => (
        <span className="font-mono text-sm text-slate-600">{row.horizon ?? "—"}</span>
      ),
    },
    {
      key: "accuracy_pct",
      header: "有效率",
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
      key: "triggered_count",
      header: "信号数",
      align: "right",
      render: (row) => formatInt(row.triggered_count),
    },
    {
      key: "correct_count",
      header: "正确数",
      align: "right",
      render: (row) => (
        <span className="font-mono text-green-600">+{formatInt(row.correct_count)}</span>
      ),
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
                // 规则按 规则 × horizon 聚合，rule_id 会重复
                getRowKey={(row) => `${row.rank}-${row.rule_id}-${row.horizon ?? "none"}`}
                caption="规则有效率排行"
              />
            )}
          </ResourcePage>
        </section>
      </div>
    </AppShell>
  );
}
