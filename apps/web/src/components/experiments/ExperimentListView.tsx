"use client";

import Link from "next/link";

import { AppShell } from "@/components/common/AppShell";
import { DataTable, type DataTableColumn } from "@/components/common/DataTable";
import { ResourcePage } from "@/components/common/ResourcePage";
import { formatInt, formatRatio, MISSING_TEXT } from "@/lib/format";
import { ROUTES } from "@/lib/routes";

import { useExperiments, type ExperimentSummary } from "./useExperiments";

/**
 * 方向一致率。
 *
 * **不是准确率**：只统计两侧方向都明确的有效配对样本；
 * 样本不足时显示 `INSUFFICIENT_SAMPLE` 与计数，**不显示百分比、不排名**。
 */
export function AgreementCell({ agreement }: { agreement: ExperimentSummary["agreement"] }) {
  if (!agreement) {
    return <span className="text-slate-400">{MISSING_TEXT}</span>;
  }
  if (!agreement.can_rank || agreement.agreement_rate === null) {
    return (
      <span
        className="inline-flex items-center rounded bg-slate-100 px-2 py-0.5 text-xs text-slate-500"
        data-testid="agreement-insufficient"
        title={`样本不足（${agreement.comparable_pairs}/${agreement.min_sample_size}），不排名`}
      >
        INSUFFICIENT_SAMPLE（{agreement.comparable_pairs}/{agreement.min_sample_size}）
      </span>
    );
  }
  return (
    <span className="font-mono tabular-nums" data-testid="agreement-rate">
      {formatRatio(Number(agreement.agreement_rate), 1)}
      <span className="ml-1 text-xs text-slate-500">
        （{agreement.agreements}/{agreement.comparable_pairs}）
      </span>
    </span>
  );
}

const COLUMNS: Array<DataTableColumn<ExperimentSummary>> = [
  {
    key: "id",
    header: "实验",
    sticky: true,
    render: (row) => (
      <Link href={ROUTES.experiment(row.id)} className="font-mono text-slate-900 underline">
        {row.id}
      </Link>
    ),
  },
  {
    key: "generated_at",
    header: "生成时间",
    render: (row) => new Date(row.generated_at).toLocaleString("zh-CN"),
  },
  {
    key: "pair_count",
    header: "样本数",
    align: "right",
    render: (row) => formatInt(row.pair_count),
  },
  {
    key: "status",
    header: "状态",
    render: (row) =>
      row.status === "CORRUPT" ? (
        <span className="text-red-700" title={row.error_code ?? undefined}>
          产物损坏
        </span>
      ) : (
        <span className="text-slate-700">可用</span>
      ),
  },
  {
    key: "agreement",
    header: "方向一致率（非准确率）",
    align: "right",
    render: (row) => <AgreementCell agreement={row.agreement} />,
  },
];

export function ExperimentListView() {
  const query = useExperiments();

  return (
    <AppShell>
      <div className="space-y-6">
        <section>
          <h1 className="text-xl font-semibold tracking-tight">实验</h1>
          <p className="mt-1 text-sm text-slate-500">
            离线配对实验（单 Agent vs 多 Agent）的只读结果，来源为
            <code className="mx-1 rounded bg-slate-100 px-1">scripts/compare_agents.py</code>
            生成的产物。不是完整的异步实验管理，也不提供触发分析或交易的按钮。
          </p>
        </section>

        <section className="rounded border border-slate-200 bg-white p-4">
          <p className="mb-3 text-xs text-slate-500">
            方向一致率 ≠ 准确率：只统计两侧方向都明确的有效配对样本，
            <code className="mx-1 rounded bg-slate-100 px-1">unavailable</code>
            方向不计入；样本不足时只显示计数、不排名。
          </p>
          <ResourcePage
            query={query}
            isEmpty={(data) => data.items.length === 0}
            emptyReason="暂无实验产物"
            emptyNextStep="运行 scripts/compare_agents.py 生成 docs/experiments/*.json 后刷新。"
          >
            {(data) => (
              <section>
                <div className="mb-3 flex items-center justify-between gap-3">
                  <h2 className="text-sm font-semibold">实验列表</h2>
                  <span className="text-xs text-slate-500">
                    共 {data.total} 个
                    {data.corrupt_count > 0 ? ` · ${data.corrupt_count} 个产物损坏` : ""}
                  </span>
                </div>
                <DataTable
                  columns={COLUMNS}
                  rows={data.items}
                  getRowKey={(row) => row.id}
                  caption="离线配对实验列表"
                />
              </section>
            )}
          </ResourcePage>
        </section>
      </div>
    </AppShell>
  );
}
