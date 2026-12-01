/**
 * AI 表现页（PRD 25.5）。
 *
 * 聚合现有评估接口：总览、准确率排行、规则有效性排行。
 * 「净盈亏」与「四象限交叉表」依赖的数据尚未落地，在页面内显式标为缺失，
 * 不伪造数值（PRD 35.5：禁止把缺失渲染成 0）。
 */

"use client";

import Link from "next/link";

import { AppShell } from "@/components/common/AppShell";
import { DataTable, type DataTableColumn } from "@/components/common/DataTable";
import { QualityBanner } from "@/components/common/QualityBanner";
import { ResourcePage } from "@/components/common/ResourcePage";

import {
  useAccuracyRanking,
  useEvaluationSummary,
  useRuleEffectiveness,
  type AccuracyRankingItem,
  type RuleEffectivenessItem,
} from "./useEvaluation";

function pct(value: number | null, digits = 1): string {
  return value === null || Number.isNaN(value) ? "—" : `${(value * 100).toFixed(digits)}%`;
}

const ACCURACY_COLUMNS: Array<DataTableColumn<AccuracyRankingItem>> = [
  {
    key: "agent_name",
    header: "Agent",
    sticky: true,
    render: (row) => (
      <Link href={`/agents/${row.agent_id}`} className="font-medium text-blue-600 hover:underline">
        {row.agent_name}
      </Link>
    ),
  },
  { key: "accuracy", header: "方向准确率", align: "right", render: (row) => pct(row.accuracy) },
  { key: "total_predictions", header: "样本数", align: "right" },
];

const RULE_COLUMNS: Array<DataTableColumn<RuleEffectivenessItem>> = [
  { key: "rule_name", header: "规则", sticky: true },
  { key: "accuracy", header: "有效率", align: "right", render: (row) => pct(row.accuracy) },
  { key: "total_signals", header: "信号数", align: "right" },
];

export function PerformanceView() {
  const summary = useEvaluationSummary();
  const accuracy = useAccuracyRanking({ limit: 20, windowDays: 7 });
  const rules = useRuleEffectiveness({ limit: 20, windowDays: 7 });

  return (
    <AppShell>
      <div className="space-y-6">
        <section>
          <h1 className="text-xl font-semibold tracking-tight">AI 表现</h1>
          <p className="mt-1 text-sm text-slate-500">
            预测方向命中率、Brier 分数与规则有效性（最近 7 天排行）。
          </p>
        </section>

        <ResourcePage
          query={summary}
          emptyReason="暂无评估汇总"
          emptyNextStep="预测到期并完成评估后，汇总会显示在这里。"
          className="rounded border border-slate-200 bg-white p-4"
        >
          {(data) => (
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <Stat label="方向准确率" value={pct(data.accuracy_mean)} />
              <Stat
                label="平均 Brier（越低越好）"
                value={data.brier_mean === null ? "—" : data.brier_mean.toFixed(3)}
              />
              <Stat label="已评估 / 总预测" value={`${data.evaluated_predictions} / ${data.total_predictions}`} />
              <Stat label="待评估" value={String(data.pending_predictions)} />
            </div>
          )}
        </ResourcePage>

        <div className="grid gap-4 lg:grid-cols-2">
          <section className="rounded border border-slate-200 bg-white p-4">
            <h2 className="mb-3 text-sm font-semibold">Agent 方向准确率排行</h2>
            <ResourcePage query={accuracy} emptyReason="暂无排行数据">
              {(rows) => (
                <DataTable<AccuracyRankingItem>
                  columns={ACCURACY_COLUMNS}
                  rows={rows}
                  getRowKey={(row) => row.agent_id}
                  caption="Agent 准确率排行"
                />
              )}
            </ResourcePage>
          </section>

          <section className="rounded border border-slate-200 bg-white p-4">
            <h2 className="mb-3 text-sm font-semibold">规则有效性排行</h2>
            <ResourcePage query={rules} emptyReason="暂无规则排行数据">
              {(rows) => (
                <DataTable<RuleEffectivenessItem>
                  columns={RULE_COLUMNS}
                  rows={rows}
                  getRowKey={(row) => row.rule_id}
                  caption="规则有效率排行"
                />
              )}
            </ResourcePage>
          </section>
        </div>

        <section className="rounded border border-dashed border-slate-300 bg-slate-50 p-4 space-y-2">
          <h2 className="text-sm font-semibold text-slate-700">尚未接入的评估维度</h2>
          <QualityBanner quality="MISSING" />
          <ul className="list-disc pl-5 text-sm text-slate-600">
            <li>净盈亏（Economic 维度）：依赖模拟交易结算数据，后端尚未提供。</li>
            <li>四象限交叉表（方向 × 结果）：后端双轨评估聚合接口尚未提供。</li>
          </ul>
        </section>
      </div>
    </AppShell>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded border border-slate-200 bg-white p-4">
      <p className="text-xs text-slate-500">{label}</p>
      <p className="mt-1 font-mono text-xl tabular-nums">{value}</p>
    </div>
  );
}
