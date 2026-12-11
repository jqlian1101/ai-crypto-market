"use client";

import Link from "next/link";

import { AppShell } from "@/components/common/AppShell";
import { DataTable, type DataTableColumn } from "@/components/common/DataTable";
import { ResourcePage } from "@/components/common/ResourcePage";
import { formatInt, MISSING_TEXT } from "@/lib/format";
import { ROUTES } from "@/lib/routes";

import {
  useExperiment,
  type AgreementVerdict,
  type Direction,
  type ExperimentDetail,
  type PairDetail,
  type PairPath,
} from "./useExperiments";

const DIRECTION_LABEL: Record<Direction, string> = {
  BULLISH: "偏多",
  BEARISH: "偏空",
  NEUTRAL: "中性",
  UNKNOWN: "不可用/未知",
};

const VERDICT_LABEL: Record<AgreementVerdict, string> = {
  AGREE: "方向一致",
  DISAGREE: "方向不一致",
  NOT_COMPARABLE: "不可比较（含 UNKNOWN 或失败）",
};

/** decimal 字符串 → 展示文本；非法值显示 `—`，不显示 0。 */
export function formatDecimalString(value: string | null | undefined, decimals = 6): string {
  if (value === null || value === undefined || value === "") {
    return MISSING_TEXT;
  }
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed.toFixed(decimals) : MISSING_TEXT;
}

function DirectionCell({ path }: { path: PairPath }) {
  if (!path.ok) {
    return <span className="text-red-700">失败</span>;
  }
  return (
    <span
      className={path.direction === "UNKNOWN" ? "text-slate-400" : "text-slate-900"}
      title={path.direction === "UNKNOWN" ? "方向不可用，不计入有效一致样本" : path.direction}
    >
      {DIRECTION_LABEL[path.direction]}
    </span>
  );
}

const PAIR_COLUMNS: Array<DataTableColumn<PairDetail>> = [
  { key: "snapshot_id", header: "快照", sticky: true },
  {
    key: "as_of",
    header: "时点",
    render: (row) => (row.as_of ? new Date(row.as_of).toLocaleString("zh-CN") : MISSING_TEXT),
  },
  {
    key: "single",
    header: "单 Agent 方向",
    render: (row) => <DirectionCell path={row.single} />,
  },
  {
    key: "multi",
    header: "多 Agent 方向",
    render: (row) => <DirectionCell path={row.multi} />,
  },
  {
    key: "agreement",
    header: "一致判定",
    render: (row) => (
      <span className="text-xs text-slate-600" title={VERDICT_LABEL[row.agreement]}>
        {row.agreement}
      </span>
    ),
  },
  {
    key: "latency",
    header: "耗时（单 / 多）",
    align: "right",
    render: (row) =>
      `${formatInt(row.single.latency_ms, { suffix: "ms" })} / ${formatInt(row.multi.latency_ms, {
        suffix: "ms",
      })}`,
  },
  {
    key: "cost",
    header: "成本（单 / 多）",
    align: "right",
    render: (row) =>
      `${formatDecimalString(row.single.cost_usd)} / ${formatDecimalString(row.multi.cost_usd)}`,
  },
  {
    key: "missing_agents",
    header: "缺失 Agent",
    render: (row) =>
      row.multi.missing_agents.length > 0 ? row.multi.missing_agents.join(", ") : MISSING_TEXT,
  },
  {
    key: "error",
    header: "错误（已脱敏）",
    render: (row) => {
      const error = row.single.error ?? row.multi.error;
      return error ? (
        <span className="text-xs text-red-700" title={error}>
          {error}
        </span>
      ) : (
        MISSING_TEXT
      );
    },
  },
];

function PathStatCard({
  title,
  stats,
}: {
  title: string;
  stats: ExperimentDetail["paths"]["single"];
}) {
  const rows: Array<[string, string]> = [
    ["成功 / 失败", `${stats.ok_count} / ${stats.failed_count}`],
    ["p50 延迟", formatInt(stats.latency_p50_ms, { suffix: "ms" })],
    ["平均延迟", formatInt(stats.latency_mean_ms, { suffix: "ms" })],
    ["延迟样本", formatInt(stats.latency_sample_size)],
    ["输入 token", formatInt(stats.input_tokens)],
    ["输出 token", formatInt(stats.output_tokens)],
    ["总 token", formatInt(stats.total_tokens)],
    ["总成本（USD）", formatDecimalString(stats.cost_usd)],
  ];
  return (
    <section className="rounded border border-slate-200 bg-white p-4" data-testid="path-stats">
      <h2 className="mb-3 text-sm font-semibold">{title}</h2>
      <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
        {rows.map(([label, value]) => (
          <div key={label} className="flex items-baseline justify-between gap-2">
            <dt className="text-xs text-slate-500">{label}</dt>
            <dd className="font-mono tabular-nums">{value}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

export function ExperimentDetailView({ experimentId }: { experimentId: string }) {
  const query = useExperiment(experimentId);

  return (
    <AppShell>
      <div className="space-y-6">
        <section>
          <p className="text-xs text-slate-500">
            <Link href={ROUTES.experiments} className="underline">
              实验
            </Link>
            {" / "}
            <span className="font-mono">{experimentId}</span>
          </p>
          <h1 className="mt-1 text-xl font-semibold tracking-tight">实验详情</h1>
          <p className="mt-1 text-sm text-slate-500">
            离线配对实验（单 Agent vs 多 Agent）的只读结果：样本数、成功/失败、延迟、 token
            与成本，以及逐快照的配对明细。
          </p>
        </section>

        <ResourcePage
          query={query}
          emptyReason="该实验没有配对记录"
          emptyNextStep="确认产物文件是否完整，或重新运行 scripts/compare_agents.py。"
          className="space-y-4"
        >
          {(data) => (
            <>
              <section className="rounded border border-slate-200 bg-white p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <p className="text-sm font-medium">
                      {data.pair_count ?? MISSING_TEXT} 个配对样本 · 生成于{" "}
                      {new Date(data.generated_at).toLocaleString("zh-CN")}
                    </p>
                    <p className="mt-1 text-xs text-slate-500">
                      来源：{data.origin} · {data.source_script} · 只读
                    </p>
                  </div>
                  <span className="rounded bg-slate-100 px-2 py-0.5 text-xs text-slate-600">
                    {data.read_only ? "只读" : "可写"}
                  </span>
                </div>
                <p className="mt-2 text-xs text-slate-500">{data.note}</p>
                <div className="mt-3 rounded border border-slate-200 bg-slate-50 p-3 text-sm">
                  <p className="font-medium text-slate-700">方向一致率（非准确率）</p>
                  {data.agreement ? (
                    <p className="mt-1 text-xs text-slate-600" data-testid="agreement-summary">
                      {data.agreement.can_rank
                        ? `一致 ${data.agreement.agreements}/${data.agreement.comparable_pairs}（有效样本）`
                        : `INSUFFICIENT_SAMPLE：有效样本 ${data.agreement.comparable_pairs} 个，少于最小可排名样本量 ${data.agreement.min_sample_size}，不排名、不显示比率。`}
                    </p>
                  ) : (
                    <p className="mt-1 text-xs text-slate-500">{MISSING_TEXT}</p>
                  )}
                  <p className="mt-1 text-xs text-slate-500">
                    仅统计两侧方向都明确的有效配对；unavailable/unknown 方向不计入。
                  </p>
                  {data.missing_agents.length > 0 ? (
                    <p className="mt-2 text-xs text-slate-600">
                      缺失 Agent（多 Agent 路径）：{data.missing_agents.join(", ")}
                    </p>
                  ) : null}
                </div>
              </section>

              <div className="grid gap-4 md:grid-cols-2">
                <PathStatCard title="单 Agent" stats={data.paths.single} />
                <PathStatCard title="多 Agent" stats={data.paths.multi} />
              </div>

              <section className="rounded border border-slate-200 bg-white p-4">
                <h2 className="mb-3 text-sm font-semibold">逐快照配对明细</h2>
                <DataTable
                  columns={PAIR_COLUMNS}
                  rows={data.pairs}
                  getRowKey={(row) => row.snapshot_id}
                  caption="单 Agent 与多 Agent 的配对明细"
                  emptyMessage="没有配对记录"
                />
                <p className="mt-2 text-xs text-slate-500">
                  错误信息已由后端脱敏并截断；额外字段仅透出白名单键（tier / 降级原因 / 缺失 Agent /
                  冲突数）。
                </p>
              </section>
            </>
          )}
        </ResourcePage>
      </div>
    </AppShell>
  );
}
