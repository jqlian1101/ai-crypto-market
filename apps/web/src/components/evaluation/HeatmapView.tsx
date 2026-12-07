/**
 * 资产热力图组件。
 */

"use client";

import Link from "next/link";
import { useMemo } from "react";

import { formatRatio } from "@/lib/format";

import { AppShell } from "@/components/common/AppShell";
import { ResourcePage } from "@/components/common/ResourcePage";

import { useAssetHeatmap, type HeatmapData } from "./useEvaluation";

function getHeatmapColor(value: number | null): string {
  if (value === null) return "bg-slate-100";
  if (value >= 0.8) return "bg-green-600";
  if (value >= 0.7) return "bg-green-500";
  if (value >= 0.6) return "bg-green-400";
  if (value >= 0.5) return "bg-yellow-400";
  if (value >= 0.4) return "bg-yellow-500";
  if (value >= 0.3) return "bg-orange-500";
  return "bg-red-600";
}

function formatValue(value: number | null): string {
  return formatRatio(value, 0);
}

/**
 * 把后端的长表 `data[{symbol, agent, accuracy}]` 透视成 `symbols × agents` 矩阵。
 *
 * 后端不返回矩阵，也不保证 `symbols` / `agents` 存在，因此这里做全量容错。
 */
function pivotHeatmap(data: HeatmapData | undefined): {
  symbols: string[];
  agents: string[];
  matrix: Array<Array<number | null>>;
} {
  const cells = data?.data ?? [];
  const symbols =
    data?.symbols && data.symbols.length > 0
      ? data.symbols
      : Array.from(new Set(cells.map((cell) => cell.symbol)));
  const agents =
    data?.agents && data.agents.length > 0
      ? data.agents
      : Array.from(new Set(cells.map((cell) => cell.agent)));

  const lookup = new Map<string, number | null>();
  for (const cell of cells) {
    lookup.set(`${cell.symbol}\u0000${cell.agent}`, cell.accuracy);
  }

  const matrix = symbols.map((symbol) =>
    agents.map((agent) => lookup.get(`${symbol}\u0000${agent}`) ?? null),
  );

  return { symbols, agents, matrix };
}

export function HeatmapView() {
  const query = useAssetHeatmap({
    windowDays: 7,
  });

  const { symbols, agents, matrix } = useMemo(() => pivotHeatmap(query.data), [query.data]);
  const hasData = symbols.length > 0 && agents.length > 0;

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
          <h1 className="text-xl font-semibold tracking-tight">资产表现热力图</h1>
          <p className="mt-1 text-sm text-slate-500">
            资产与 Agent 的预测准确率交叉矩阵（最近 7 天）。
          </p>
        </section>

        {/* 内容 */}
        <ResourcePage
          query={query}
          emptyReason="暂无热力图数据"
          className="rounded border border-slate-200 bg-white p-4"
        >
          {() => {
            return (
              <div className="space-y-6">
                {/* 热力图 */}
                {hasData ? (
                  <div className="overflow-x-auto rounded border border-slate-200">
                    <table className="min-w-full border-collapse text-xs">
                      <thead>
                        <tr className="border-b border-slate-200 bg-slate-50">
                          <th className="sticky left-0 z-10 border-r border-slate-200 bg-slate-50 px-3 py-2 text-left font-medium text-slate-600">
                            资产 \ Agent
                          </th>
                          {agents.map((agent) => (
                            <th
                              key={agent}
                              className="min-w-[80px] border-r border-slate-200 px-3 py-2 text-center font-medium text-slate-600"
                            >
                              <div className="truncate font-mono text-xs">{agent}</div>
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {symbols.map((symbol, symbolIdx) => (
                          <tr key={symbol} className="border-b border-slate-100 hover:bg-slate-50">
                            <td className="sticky left-0 z-10 whitespace-nowrap border-r border-slate-200 bg-slate-50 px-3 py-2 font-mono font-medium text-slate-900">
                              {symbol}
                            </td>
                            {agents.map((agent, agentIdx) => {
                              const value = matrix[symbolIdx]?.[agentIdx] ?? null;
                              return (
                                <td
                                  key={`${symbol}-${agent}`}
                                  className={`border-r border-slate-200 px-3 py-2 text-center font-mono font-semibold ${
                                    value === null ? "text-slate-400" : "text-white"
                                  } ${getHeatmapColor(value)} min-w-[80px]`}
                                  title={formatValue(value)}
                                >
                                  {formatValue(value)}
                                </td>
                              );
                            })}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <p className="py-4 text-sm text-slate-500">
                    后端尚未返回资产 × Agent 的准确率明细，暂无可视化矩阵。
                  </p>
                )}

                {/* 图例 */}
                <section className="rounded border border-slate-200 bg-white p-4">
                  <h3 className="mb-3 text-sm font-semibold text-slate-900">颜色说明</h3>
                  <div className="grid gap-2 sm:grid-cols-4 lg:grid-cols-8">
                    <div className="flex items-center gap-2">
                      <div className="h-6 w-6 rounded bg-green-600" />
                      <span className="text-xs text-slate-600">≥ 80%</span>
                    </div>
                    <div className="flex items-center gap-2">
                      <div className="h-6 w-6 rounded bg-green-500" />
                      <span className="text-xs text-slate-600">70-80%</span>
                    </div>
                    <div className="flex items-center gap-2">
                      <div className="h-6 w-6 rounded bg-green-400" />
                      <span className="text-xs text-slate-600">60-70%</span>
                    </div>
                    <div className="flex items-center gap-2">
                      <div className="h-6 w-6 rounded bg-yellow-400" />
                      <span className="text-xs text-slate-600">50-60%</span>
                    </div>
                    <div className="flex items-center gap-2">
                      <div className="h-6 w-6 rounded bg-yellow-500" />
                      <span className="text-xs text-slate-600">40-50%</span>
                    </div>
                    <div className="flex items-center gap-2">
                      <div className="h-6 w-6 rounded bg-orange-500" />
                      <span className="text-xs text-slate-600">30-40%</span>
                    </div>
                    <div className="flex items-center gap-2">
                      <div className="h-6 w-6 rounded bg-red-600" />
                      <span className="text-xs text-slate-600">&lt; 30%</span>
                    </div>
                    <div className="flex items-center gap-2">
                      <div className="h-6 w-6 rounded border border-slate-300 bg-slate-100" />
                      <span className="text-xs text-slate-600">无数据</span>
                    </div>
                  </div>
                </section>

                {/* 信息提示 */}
                <section className="rounded border border-blue-200 bg-blue-50 p-4">
                  <p className="text-sm text-blue-900">
                    💡 <strong>解读方法：</strong>
                    绿色代表该 Agent 在该资产上表现好（准确率高），红色则表现差（准确率低）。
                    通过热力图可以快速识别最强的资产-Agent 组合。
                  </p>
                </section>
              </div>
            );
          }}
        </ResourcePage>
      </div>
    </AppShell>
  );
}
