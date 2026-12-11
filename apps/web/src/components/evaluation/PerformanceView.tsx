/**
 * AI 表现页（PRD 25.5）。
 *
 * 聚合现有评估接口：总览、准确率排行、规则有效性排行。
 * 「净盈亏」与「四象限交叉表」依赖的数据尚未落地，在页面内显式标为缺失，
 * 不伪造数值（PRD 35.5：禁止把缺失渲染成 0）。
 */

"use client";

import { formatNumber, formatPercent } from "@/lib/format";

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

const ACCURACY_COLUMNS: Array<DataTableColumn<AccuracyRankingItem>> = [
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
    header: "方向准确率",
    align: "right",
    // 样本不足时后端给 null（PRD 35.7），必须显示 `—` 而不是 0
    render: (row) => formatPercent(row.accuracy_pct, 1),
  },
  { key: "sample_size", header: "样本数", align: "right" },
  {
    key: "can_rank",
    header: "可排名",
    align: "right",
    render: (row) => (row.can_rank ? "是" : "样本不足"),
  },
];

const RULE_COLUMNS: Array<DataTableColumn<RuleEffectivenessItem>> = [
  { key: "rank", header: "#", align: "right" },
  { key: "rule_id", header: "规则", sticky: true },
  // horizon 必须展示：1h 与 4h 各行独立，准确率不可跨窗口比较
  { key: "horizon", header: "窗口" },
  {
    key: "accuracy_pct",
    header: "有效率",
    align: "right",
    render: (row) => formatPercent(row.accuracy_pct, 1),
  },
  { key: "triggered_count", header: "信号数", align: "right" },
  {
    key: "can_rank",
    header: "可排名",
    align: "right",
    render: (row) => (row.can_rank ? "是" : "样本不足"),
  },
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
              <Stat label="方向准确率" value={formatPercent(data.accuracy_avg, 1)} />
              <Stat label="平均 Brier（越低越好）" value={formatNumber(data.brier_avg, 3)} />
              <Stat
                label="已评估 / 总预测"
                value={`${data.evaluated} / ${data.total_predictions}`}
              />
              <Stat label="待评估" value={String(data.pending)} />
            </div>
          )}
        </ResourcePage>

        <div className="grid gap-4 lg:grid-cols-2">
          <section className="rounded border border-slate-200 bg-white p-4">
            <h2 className="mb-3 text-sm font-semibold">Agent 方向准确率排行</h2>
            <ResourcePage
              query={accuracy}
              isEmpty={(rows) => rows.length === 0}
              emptyReason="暂无排行数据"
              emptyNextStep="需要至少一条已完成评估的预测。"
            >
              {(rows) => (
                <DataTable<AccuracyRankingItem>
                  columns={ACCURACY_COLUMNS}
                  rows={rows}
                  // 排行按 Agent × 模型分组，agent_id 会重复；rank 才是行唯一键
                  getRowKey={(row) => `${row.rank}-${row.agent_id}`}
                  caption="Agent 准确率排行"
                />
              )}
            </ResourcePage>
          </section>

          <section className="rounded border border-slate-200 bg-white p-4">
            <h2 className="mb-3 text-sm font-semibold">规则有效性排行</h2>
            <ResourcePage
              query={rules}
              isEmpty={(rows) => rows.length === 0}
              emptyReason="暂无规则排行数据"
              emptyNextStep="需要至少一个评估窗口内的异动规则统计。"
            >
              {(rows) => (
                <DataTable<RuleEffectivenessItem>
                  columns={RULE_COLUMNS}
                  rows={rows}
                  // 规则统计按 规则 × horizon 聚合，rule_id 会重复
                  getRowKey={(row) => `${row.rank}-${row.rule_id}-${row.horizon ?? "none"}`}
                  caption="规则有效率排行"
                />
              )}
            </ResourcePage>
          </section>
        </div>

        <section className="space-y-2 rounded border border-dashed border-slate-300 bg-slate-50 p-4">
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
